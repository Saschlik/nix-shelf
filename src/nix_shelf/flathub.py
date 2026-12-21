"""Public Flathub REST API v2 client with disk cache and AppStream HTML sanitizer."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Optional

from .config import API_CACHE_DIR
from .models import AppEntry, ReleaseNote, Screenshot

FLATHUB_API_BASE = "https://flathub.org/api/v2"
USER_AGENT = "nix-shelf/0.1 (+https://github.com/Saschlik/nix-shelf)"
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_MAX_JSON_BYTES = 4 * 1024 * 1024


class _AppStreamTextParser(HTMLParser):
    """Safely converts AppStream XHTML fragments into clean readable plain text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._in_li = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t == "li":
            self._parts.append("\n• ")
            self._in_li = True
        elif t in ("br",):
            self._parts.append("\n")
        elif t in ("p", "h1", "h2", "h3", "h4", "ul", "ol") and self._parts:
            if not self._parts[-1].endswith("\n\n"):
                self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "li":
            self._in_li = False
        elif t in ("p", "h1", "h2", "h3", "h4", "ul", "ol"):
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        collapsed = re.sub(r"\s+", " ", data)
        if collapsed:
            self._parts.append(collapsed)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        lines = [line.strip() for line in raw.splitlines()]
        out: list[str] = []
        blank_streak = 0
        for line in lines:
            if not line:
                blank_streak += 1
                if blank_streak == 1 and out:
                    out.append("")
                continue
            blank_streak = 0
            out.append(line)
        return "\n".join(out).strip()


def appstream_html_to_text(raw: str) -> str:
    if not raw:
        return ""
    if "<" not in raw:
        return raw.strip()
    parser = _AppStreamTextParser()
    try:
        parser.feed(raw)
        parser.close()
        return parser.get_text()
    except Exception:
        return re.sub(r"<[^>]+>", " ", raw).strip()


def _cache_path(key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return os.path.join(API_CACHE_DIR, f"{digest}.json")


def _read_cache(key: str, ttl_seconds: int) -> Any | None:
    path = _cache_path(key)
    if not os.path.isfile(path):
        return None
    try:
        age = time.time() - os.path.getmtime(path)
        if age > ttl_seconds:
            return None
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _write_cache(key: str, data: Any) -> None:
    os.makedirs(API_CACHE_DIR, exist_ok=True)
    path = _cache_path(key)
    fd, tmp_path = tempfile.mkstemp(dir=API_CACHE_DIR, prefix=".api-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
            fh.flush()
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _http_json(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 8.0,
) -> Any | None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "flathub.org":
        return None
    data = None
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            raw = resp.read(_MAX_JSON_BYTES)
            return json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def _pick_screenshots(raw_list: Any) -> list[Screenshot]:
    if not isinstance(raw_list, list):
        return []
    out: list[Screenshot] = []
    for item in raw_list[:8]:
        if not isinstance(item, dict):
            continue
        sizes = item.get("sizes") or []
        if not isinstance(sizes, list) or not sizes:
            continue
        valid = [s for s in sizes if isinstance(s, dict) and str(s.get("src", "")).startswith("https://")]
        if not valid:
            continue
        valid.sort(key=lambda s: int(s.get("width") or 0))
        thumb = next((s for s in valid if int(s.get("width") or 0) >= 624), valid[0])
        full = valid[-1]
        out.append(
            Screenshot(
                thumb_url=str(thumb.get("src") or ""),
                full_url=str(full.get("src") or ""),
                caption=str(item.get("caption") or "").strip(),
                width=int(full.get("width") or 0),
                height=int(full.get("height") or 0),
            )
        )
    return out


def _pick_releases(raw_list: Any) -> list[ReleaseNote]:
    if not isinstance(raw_list, list):
        return []
    out: list[ReleaseNote] = []
    for item in raw_list[:5]:
        if not isinstance(item, dict):
            continue
        ver = str(item.get("version") or "").strip()
        if not ver:
            continue
        ts_raw = item.get("timestamp")
        date_iso = ""
        if ts_raw is not None:
            try:
                dt = datetime.fromtimestamp(int(str(ts_raw)), tz=timezone.utc)
                date_iso = dt.strftime("%Y-%m-%d")
            except (ValueError, OSError):
                date_iso = ""
        desc = appstream_html_to_text(str(item.get("description") or ""))
        out.append(ReleaseNote(version=ver, date_iso=date_iso, summary=desc))
    return out


def _pick_branding(raw_list: Any) -> tuple[str, str]:
    light = ""
    dark = ""
    if not isinstance(raw_list, list):
        return light, dark
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "primary":
            continue
        val = str(item.get("value") or "").strip()
        if not _HEX_RE.match(val):
            continue
        pref = str(item.get("scheme_preference") or "").lower()
        if pref == "light" and not light:
            light = val
        elif pref == "dark" and not dark:
            dark = val
        elif not light and not dark:
            light = val
            dark = val
    return light, dark


def parse_hit(hit: dict[str, Any]) -> Optional[AppEntry]:
    app_id = str(hit.get("app_id") or hit.get("id") or "").strip()
    name = str(hit.get("name") or app_id).strip()
    if not app_id or not name:
        return None
    main_cats = hit.get("main_categories") or hit.get("categories") or []
    if isinstance(main_cats, str):
        cats = [main_cats]
    elif isinstance(main_cats, list):
        cats = [str(c) for c in main_cats if c]
    else:
        cats = []
    kws = hit.get("keywords") or []
    if not isinstance(kws, list):
        kws = []
    icon = str(hit.get("icon") or "").strip()
    if icon and not icon.startswith("https://"):
        icon = ""
    return AppEntry(
        id=app_id,
        name=name,
        summary=str(hit.get("summary") or "").strip(),
        description=appstream_html_to_text(str(hit.get("description") or "")),
        developer=str(hit.get("developer_name") or "").strip(),
        icon_url=icon,
        flatpak_id=app_id,
        license=str(hit.get("project_license") or "").strip(),
        is_free_license=bool(hit.get("is_free_license", True)),
        is_verified=bool(hit.get("verification_verified", False)),
        verification_website=str(hit.get("verification_website") or "").strip(),
        categories=cats,
        keywords=[str(k) for k in kws if k][:12],
        installs_last_month=int(hit.get("installs_last_month") or 0),
        trending_score=float(hit.get("trending") or 0.0),
    )


def enrich_entry_from_appstream(entry: AppEntry, data: dict[str, Any]) -> AppEntry:
    if not isinstance(data, dict):
        return entry
    entry.name = str(data.get("name") or entry.name).strip()
    entry.summary = str(data.get("summary") or entry.summary).strip()
    raw_desc = str(data.get("description") or "")
    if raw_desc:
        entry.description = appstream_html_to_text(raw_desc)
    entry.developer = str(data.get("developer_name") or entry.developer).strip()
    icon = str(data.get("icon") or "").strip()
    if icon.startswith("https://"):
        entry.icon_url = icon
    if not entry.license:
        entry.license = str(data.get("project_license") or "").strip()
    if "is_free_license" in data:
        entry.is_free_license = bool(data.get("is_free_license"))
    cats = data.get("categories")
    if isinstance(cats, list) and cats:
        entry.categories = [str(c) for c in cats if c]
    shots = _pick_screenshots(data.get("screenshots"))
    if shots:
        entry.screenshots = shots
    rels = _pick_releases(data.get("releases"))
    if rels:
        entry.releases = rels
        if not entry.version and rels[0].version:
            entry.version = rels[0].version
    light, dark = _pick_branding(data.get("branding"))
    if light:
        entry.brand_light = light
    if dark:
        entry.brand_dark = dark
    urls = data.get("urls")
    if isinstance(urls, dict):
        hp = str(urls.get("homepage") or "").strip()
        if hp.startswith("https://") or hp.startswith("http://"):
            entry.homepage = hp
    return entry


def fetch_collection(kind: str, page: int = 1, per_page: int = 18, ttl: int = 1800) -> list[AppEntry]:
    safe_kind = kind if kind in ("popular", "trending", "recently-updated", "recently-added") else "popular"
    key = f"collection:{safe_kind}:{page}:{per_page}"
    cached = _read_cache(key, ttl)
    raw = cached
    if raw is None:
        url = f"{FLATHUB_API_BASE}/collection/{safe_kind}?page={int(page)}&per_page={int(per_page)}"
        raw = _http_json(url)
        if raw is not None:
            _write_cache(key, raw)
    if not isinstance(raw, dict):
        return []
    hits = raw.get("hits") or []
    return [e for h in hits if isinstance(h, dict) and (e := parse_hit(h)) is not None]


def fetch_category(category: str, page: int = 1, per_page: int = 24, ttl: int = 1800) -> list[AppEntry]:
    safe_cat = re.sub(r"[^A-Za-z0-9]", "", category)
    if not safe_cat:
        return []
    key = f"category:{safe_cat}:{page}:{per_page}"
    cached = _read_cache(key, ttl)
    raw = cached
    if raw is None:
        url = f"{FLATHUB_API_BASE}/collection/category/{safe_cat}?page={int(page)}&per_page={int(per_page)}"
        raw = _http_json(url)
        if raw is not None:
            _write_cache(key, raw)
    if not isinstance(raw, dict):
        return []
    hits = raw.get("hits") or []
    return [e for h in hits if isinstance(h, dict) and (e := parse_hit(h)) is not None]


def search_flathub(query: str, per_page: int = 24, ttl: int = 600) -> list[AppEntry]:
    q = query.strip()
    if not q:
        return []
    key = f"search:{q.lower()}:{per_page}"
    cached = _read_cache(key, ttl)
    raw = cached
    if raw is None:
        raw = _http_json(
            f"{FLATHUB_API_BASE}/search",
            method="POST",
            payload={"query": q, "filters": []},
        )
        if raw is not None:
            _write_cache(key, raw)
    if not isinstance(raw, dict):
        return []
    hits = raw.get("hits") or []
    out: list[AppEntry] = []
    for h in hits[:per_page]:
        if isinstance(h, dict):
            entry = parse_hit(h)
            if entry is not None:
                out.append(entry)
    return out


def fetch_appstream(app_id: str, ttl: int = 3600) -> dict[str, Any] | None:
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_\-]*(?:\.[A-Za-z0-9_][A-Za-z0-9_\-]*)+", app_id):
        return None
    key = f"appstream:{app_id}"
    cached = _read_cache(key, ttl)
    if isinstance(cached, dict):
        return cached
    url = f"{FLATHUB_API_BASE}/appstream/{urllib.parse.quote(app_id, safe='')}"
    raw = _http_json(url)
    if isinstance(raw, dict):
        _write_cache(key, raw)
        return raw
    return None
