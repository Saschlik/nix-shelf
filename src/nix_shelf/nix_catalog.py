"""Fast local nixpkgs catalog cache, fuzzy search, and Flathub-to-nixpkgs matcher."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable, Optional

from .config import NIX_INDEX_FILE
from .models import AppEntry

_PKG_RE = re.compile(r"^[A-Za-z0-9_+][A-Za-z0-9_+.\-]*$")

# Well-known upstream naming differences between Flathub App IDs and nixpkgs attributes.
# Every candidate is still checked against the user's actual nixpkgs catalog before use.
FLATHUB_TO_NIXPKGS: dict[str, tuple[str, ...]] = {
    "org.mozilla.firefox": ("firefox",),
    "org.mozilla.Thunderbird": ("thunderbird",),
    "org.chromium.Chromium": ("chromium",),
    "com.google.Chrome": ("google-chrome",),
    "com.brave.Browser": ("brave",),
    "com.vivaldi.Vivaldi": ("vivaldi",),
    "io.gitlab.librewolf-community": ("librewolf",),
    "app.zen_browser.zen": ("zen-browser",),
    "org.blender.Blender": ("blender",),
    "org.gimp.GIMP": ("gimp-with-plugins", "gimp"),
    "org.inkscape.Inkscape": ("inkscape-with-extensions", "inkscape"),
    "org.kde.krita": ("krita",),
    "org.kde.kdenlive": ("kdePackages.kdenlive", "kdenlive"),
    "org.darktable.Darktable": ("darktable",),
    "org.scribus.Scribus": ("scribus",),
    "org.freecad.FreeCAD": ("freecad",),
    "org.kicad.KiCad": ("kicad",),
    "org.audacityteam.Audacity": ("audacity",),
    "org.tenacityaudio.Tenacity": ("tenacity",),
    "org.ardour.Ardour": ("ardour",),
    "org.mixxx.Mixxx": ("mixxx",),
    "org.musescore.MuseScore": ("musescore",),
    "com.obsproject.Studio": ("obs-studio",),
    "org.videolan.VLC": ("vlc",),
    "io.mpv.Mpv": ("mpv",),
    "io.github.celluloid_player.Celluloid": ("celluloid",),
    "fr.handbrake.ghb": ("handbrake",),
    "com.spotify.Client": ("spotify",),
    "org.strawberrymusicplayer.strawberry": ("strawberry",),
    "io.bassi.Amberol": ("amberol",),
    "de.haeckerfelix.Shortwave": ("shortwave",),
    "dev.zed.Zed": ("zed-editor",),
    "com.visualstudio.code": ("vscode",),
    "com.vscodium.codium": ("vscodium",),
    "md.obsidian.Obsidian": ("obsidian",),
    "org.gnome.Builder": ("gnome-builder",),
    "org.gnome.TextEditor": ("gnome-text-editor",),
    "org.gnome.Boxes": ("gnome-boxes",),
    "org.gnome.Loupe": ("loupe",),
    "org.gnome.Calculator": ("gnome-calculator",),
    "org.gnome.Papers": ("papers",),
    "org.gnome.Fractal": ("fractal",),
    "org.gnome.World.PikaBackup": ("pika-backup",),
    "org.gnome.Decibels": ("decibels",),
    "org.gnome.baobab": ("baobab",),
    "org.kde.okular": ("kdePackages.okular", "okular"),
    "org.kde.kate": ("kdePackages.kate", "kate"),
    "org.kde.digikam": ("kdePackages.digikam", "digikam"),
    "org.kde.gwenview": ("kdePackages.gwenview", "gwenview"),
    "org.kde.ark": ("kdePackages.ark", "ark"),
    "org.kde.dolphin": ("kdePackages.dolphin", "dolphin"),
    "org.kde.konsole": ("kdePackages.konsole", "konsole"),
    "org.libreoffice.LibreOffice": ("libreoffice-fresh", "libreoffice"),
    "org.onlyoffice.desktopeditors": ("onlyoffice-desktopeditors",),
    "com.calibre_ebook.calibre": ("calibre",),
    "com.github.johnfactotum.Foliate": ("foliate",),
    "org.telegram.desktop": ("telegram-desktop",),
    "org.signal.Signal": ("signal-desktop",),
    "com.discordapp.Discord": ("discord",),
    "dev.vencord.Vesktop": ("vesktop",),
    "im.riot.Riot": ("element-desktop",),
    "com.slack.Slack": ("slack",),
    "us.zoom.Zoom": ("zoom-us",),
    "com.nextcloud.desktopclient.nextcloud": ("nextcloud-client",),
    "org.localsend.localsend_app": ("localsend",),
    "com.bitwarden.desktop": ("bitwarden-desktop",),
    "org.keepassxc.KeePassXC": ("keepassxc",),
    "org.qbittorrent.qBittorrent": ("qbittorrent",),
    "org.remmina.Remmina": ("remmina",),
    "org.wireshark.Wireshark": ("wireshark",),
    "org.filezillaproject.Filezilla": ("filezilla",),
    "com.valvesoftware.Steam": ("steam",),
    "com.heroicgameslauncher.hgl": ("heroic",),
    "net.lutris.Lutris": ("lutris",),
    "org.prismlauncher.PrismLauncher": ("prismlauncher",),
    "com.usebottles.bottles": ("bottles",),
    "net.davidotek.pupgui2": ("protonup-qt",),
    "com.github.tchx84.Flatseal": ("flatseal",),
    "io.github.flattool.Warehouse": ("warehouse",),
    "io.missioncenter.MissionCenter": ("mission-center",),
    "com.github.wwmm.easyeffects": ("easyeffects",),
    "com.mattjakeman.ExtensionManager": ("gnome-extension-manager",),
    "org.godotengine.Godot": ("godot_4", "godot"),
    "org.upscayl.Upscayl": ("upscayl",),
    "com.bambulab.BambuStudio": ("bambu-studio",),
    "io.dbeaver.DBeaverCommunity": ("dbeaver-bin",),
    "com.getpostman.Postman": ("postman",),
    "rest.insomnia.Insomnia": ("insomnia",),
    "com.raggesilver.BlackBox": ("blackbox-terminal",),
    "org.nickvision.tubeconverter": ("parabolic",),
    "com.dropbox.Client": ("dropbox",),
    "org.musicbrainz.Picard": ("picard",),
    "org.geogebra.GeoGebra": ("geogebra",),
    "com.rtosta.zapzap": ("zapzap",),
    "com.anydesk.Anydesk": ("anydesk",),
    "org.zotero.Zotero": ("zotero",),
    "org.torproject.torbrowser-launcher": ("tor-browser",),
    "org.openshot.OpenShot": ("openshot-qt",),
    "org.shotcut.Shotcut": ("shotcut",),
    "com.github.PintaProject.Pinta": ("pinta",),
    "org.fontforge.FontForge": ("fontforge",),
    "net.scribus.Scribus": ("scribus",),
}

# Reverse lookup for enriching raw nixpkgs hits
NIXPKGS_TO_FLATHUB: dict[str, str] = {}
for _fid, _attrs in FLATHUB_TO_NIXPKGS.items():
    for _a in _attrs:
        NIXPKGS_TO_FLATHUB.setdefault(_a.lower(), _fid)

# Popular fallback catalog shown immediately when offline or before first network fetch
OFFLINE_SEED_APPS: list[dict[str, str]] = [
    {"attr": "firefox", "name": "Firefox", "summary": "Fast, private and open-source web browser", "category": "Network", "developer": "Mozilla"},
    {"attr": "blender", "name": "Blender", "summary": "Open-source 3D creation, animation and rendering suite", "category": "Graphics", "developer": "Blender Foundation"},
    {"attr": "gimp-with-plugins", "name": "GIMP", "summary": "Advanced open-source image editor", "category": "Graphics", "developer": "GIMP Team"},
    {"attr": "inkscape", "name": "Inkscape", "summary": "Professional vector graphics editor", "category": "Graphics", "developer": "Inkscape Project"},
    {"attr": "krita", "name": "Krita", "summary": "Digital painting and illustration studio", "category": "Graphics", "developer": "KDE"},
    {"attr": "darktable", "name": "Darktable", "summary": "RAW photography workflow and virtual lighttable", "category": "Graphics", "developer": "Darktable"},
    {"attr": "obs-studio", "name": "OBS Studio", "summary": "Live streaming and screen recording studio", "category": "AudioVideo", "developer": "OBS Project"},
    {"attr": "kdePackages.kdenlive", "name": "Kdenlive", "summary": "Multi-track open-source video editor", "category": "AudioVideo", "developer": "KDE"},
    {"attr": "audacity", "name": "Audacity", "summary": "Multi-track audio recorder and editor", "category": "AudioVideo", "developer": "Audacity Team"},
    {"attr": "zed-editor", "name": "Zed", "summary": "High-performance collaborative code editor", "category": "Development", "developer": "Zed Industries"},
    {"attr": "neovim", "name": "Neovim", "summary": "Modern extensible terminal text editor", "category": "Development", "developer": "Neovim"},
    {"attr": "libreoffice-fresh", "name": "LibreOffice", "summary": "Complete open-source office suite", "category": "Office", "developer": "The Document Foundation"},
    {"attr": "obsidian", "name": "Obsidian", "summary": "Knowledge base and Markdown note-taking app", "category": "Office", "developer": "Obsidian"},
    {"attr": "vlc", "name": "VLC", "summary": "Universal open-source media player", "category": "AudioVideo", "developer": "VideoLAN"},
    {"attr": "mission-center", "name": "Mission Center", "summary": "Modern system resource monitor", "category": "System", "developer": "Mission Center"},
    {"attr": "localsend", "name": "LocalSend", "summary": "Cross-platform local file sharing", "category": "Network", "developer": "LocalSend"},
    {"attr": "thunderbird", "name": "Thunderbird", "summary": "Open-source email and calendar client", "category": "Network", "developer": "Mozilla"},
    {"attr": "keepassxc", "name": "KeePassXC", "summary": "Offline open-source password manager", "category": "Utility", "developer": "KeePassXC Team"},
    {"attr": "heroic", "name": "Heroic Games Launcher", "summary": "Open-source launcher for Epic, GOG and Amazon Games", "category": "Game", "developer": "Heroic Team"},
    {"attr": "prismlauncher", "name": "Prism Launcher", "summary": "Open-source custom Minecraft launcher", "category": "Game", "developer": "Prism Launcher"},
]

_index_lock = threading.Lock()
_index_cache: dict[str, list[str]] | None = None
_index_timestamp: float = 0.0
_index_building = False


def is_valid_nix_attr(attr: str) -> bool:
    clean = (attr or "").strip()
    if clean.startswith("pkgs."):
        clean = clean[5:]
    if not clean or clean.startswith("-"):
        return False
    return bool(_PKG_RE.fullmatch(clean))


def _load_index_locked() -> dict[str, list[str]]:
    global _index_cache, _index_timestamp
    if _index_cache is not None:
        return _index_cache
    if not os.path.isfile(NIX_INDEX_FILE):
        return {}
    try:
        with open(NIX_INDEX_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        pkgs = data.get("packages")
        if isinstance(pkgs, dict):
            _index_cache = pkgs
            _index_timestamp = float(data.get("timestamp") or os.path.getmtime(NIX_INDEX_FILE))
            return _index_cache
    except Exception:
        pass
    return {}


def get_index_stats() -> tuple[int, float, bool]:
    """Return (package_count, timestamp, is_building)."""
    with _index_lock:
        idx = _load_index_locked()
        return len(idx), _index_timestamp, _index_building


def has_local_index() -> bool:
    count, _, _ = get_index_stats()
    return count > 0


def build_local_index(
    on_done: Optional[Callable[[bool, int, str], None]] = None,
    force: bool = False,
) -> bool:
    """Build or refresh the cached local nixpkgs JSON index in a background thread."""
    global _index_building
    with _index_lock:
        if _index_building:
            return False
        if not force and _load_index_locked():
            if on_done:
                on_done(True, len(_index_cache or {}), "")
            return False
        _index_building = True

    def _worker() -> None:
        global _index_cache, _index_timestamp, _index_building
        if not shutil.which("nix"):
            with _index_lock:
                _index_building = False
            if on_done:
                on_done(False, 0, "nix command not found")
            return
        try:
            res = subprocess.run(
                ["nix", "search", "--json", "nixpkgs", "."],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if res.returncode != 0:
                err = (res.stderr or "nix search failed").strip()[:300]
                with _index_lock:
                    _index_building = False
                if on_done:
                    on_done(False, 0, err)
                return

            raw = json.loads(res.stdout or "{}")
            compact: dict[str, list[str]] = {}
            for full_key, val in raw.items():
                parts = full_key.split(".", 2)
                attr = parts[2] if len(parts) == 3 else full_key
                if not isinstance(val, dict):
                    continue
                compact[attr] = [
                    str(val.get("pname") or attr),
                    str(val.get("version") or ""),
                    str(val.get("description") or ""),
                ]

            now = time.time()
            os.makedirs(os.path.dirname(NIX_INDEX_FILE), exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(
                dir=os.path.dirname(NIX_INDEX_FILE), prefix=".nix-idx-", suffix=".tmp"
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump({"timestamp": now, "packages": compact}, fh, ensure_ascii=False)
                    fh.flush()
                os.replace(tmp_path, NIX_INDEX_FILE)
            finally:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass

            with _index_lock:
                _index_cache = compact
                _index_timestamp = now
                _index_building = False

            if on_done:
                on_done(True, len(compact), "")
        except Exception as exc:
            with _index_lock:
                _index_building = False
            if on_done:
                on_done(False, 0, str(exc)[:300])

    threading.Thread(target=_worker, daemon=True, name="nix-index-builder").start()
    return True


def _candidate_attrs_for_app(app_id: str, name: str) -> list[str]:
    candidates: list[str] = []
    if app_id in FLATHUB_TO_NIXPKGS:
        candidates.extend(FLATHUB_TO_NIXPKGS[app_id])

    if app_id and "." in app_id:
        last = app_id.rsplit(".", 1)[-1]
        for c in (last.lower(), re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", last).lower()):
            if c and c not in candidates:
                candidates.append(c)

    if name:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        compact = re.sub(r"[^a-z0-9]+", "", name.lower())
        for c in (slug, compact):
            if c and c not in candidates:
                candidates.append(c)

    return [c for c in candidates if is_valid_nix_attr(c)]


def match_flathub_to_nix(entry: AppEntry) -> str:
    """Resolve a Flathub AppEntry to a verified local nixpkgs attribute when index is available."""
    if entry.nix_attr:
        return entry.nix_attr

    candidates = _candidate_attrs_for_app(entry.flatpak_id or entry.id, entry.name)
    with _index_lock:
        idx = _load_index_locked()

    if idx:
        for cand in candidates:
            if cand in idx:
                entry.nix_attr = cand
                if not entry.version and idx[cand][1]:
                    entry.version = idx[cand][1]
                return cand
        return ""

    # Before local index finishes building, use well-known curated mapping as an optimistic hint
    # (still verified via `nix eval` before any install runs).
    if entry.flatpak_id in FLATHUB_TO_NIXPKGS:
        cand = FLATHUB_TO_NIXPKGS[entry.flatpak_id][0]
        entry.nix_attr = cand
        return cand
    return ""


def verify_nix_attr(attr: str, timeout: float = 8.0, allow_unfree: bool = True) -> tuple[bool, dict[str, str]]:
    """Verify a nixpkgs attribute directly with `nix eval` (works even without local index)."""
    clean = (attr or "").strip()
    if clean.startswith("pkgs."):
        clean = clean[5:]
    if not is_valid_nix_attr(clean):
        return False, {}

    with _index_lock:
        idx = _load_index_locked()
    if clean in idx:
        pname, version, desc = idx[clean]
        return True, {"attr": clean, "pname": pname, "version": version, "description": desc}

    if not shutil.which("nix"):
        return False, {}
    env = dict(os.environ)
    cmd = ["nix", "eval"]
    if allow_unfree:
        env["NIXPKGS_ALLOW_UNFREE"] = "1"
        cmd.append("--impure")
    cmd.extend(["--raw", f"nixpkgs#{clean}.name"])
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        if res.returncode != 0:
            return False, {}
        drv_name = res.stdout.strip()
        pname, version = clean, ""
        if "-" in drv_name:
            parts = drv_name.rsplit("-", 1)
            if parts[1] and parts[1][0].isdigit():
                pname, version = parts[0], parts[1]
        return True, {"attr": clean, "pname": pname, "version": version, "description": ""}
    except Exception:
        return False, {}


def _score_nix_item(query_low: str, attr: str, pname: str, desc: str) -> int:
    a_low = attr.lower()
    p_low = pname.lower()
    d_low = desc.lower()

    if a_low == query_low:
        score = 120
    elif p_low == query_low:
        score = 105
    elif a_low.startswith(query_low):
        score = 92
    elif p_low.startswith(query_low):
        score = 86
    elif query_low in a_low or query_low in p_low:
        score = 68
    elif query_low in d_low:
        score = 32
    else:
        return -1

    # Gently demote deep nested sub-packages / language libraries so real apps rise to the top
    dots = attr.count(".")
    if dots:
        score -= 18 * min(dots, 3)
    for prefix in ("python3", "perl", "haskellPackages.", "ocamlPackages.", "nodePackages.", "rPackages.", "texlivePackages.", "lua"):
        if attr.startswith(prefix):
            score -= 35
            break
    if a_low.endswith(("-dev", "-doc", "-man", "-lib", "-headers", "-static", "-debug")):
        score -= 22

    # Reward exact shorter top-level package names
    score -= min(len(attr) // 8, 8)
    return score


def search_local_index(query: str, limit: int = 40) -> list[AppEntry]:
    q_low = (query or "").strip().lower()
    if not q_low:
        return []
    with _index_lock:
        idx = _load_index_locked()
    if not idx:
        return []

    tokens = [t for t in q_low.split() if t]
    hits: list[tuple[int, str, list[str]]] = []
    for attr, meta in idx.items():
        pname, version, desc = meta[0], meta[1], meta[2]
        hay_check = f"{attr} {pname} {desc}".lower()
        if len(tokens) > 1 and not all(t in hay_check for t in tokens):
            continue
        score = _score_nix_item(q_low if len(tokens) == 1 else tokens[0], attr, pname, desc)
        if len(tokens) > 1:
            if score < 0:
                score = 45
            if all(t in f"{attr} {pname}".lower() for t in tokens):
                score += 25
        if score >= 0:
            hits.append((score, attr, meta))

    hits.sort(key=lambda item: (-item[0], len(item[1]), item[1]))
    out: list[AppEntry] = []
    for score, attr, meta in hits[:limit]:
        pname, version, desc = meta[0], meta[1], meta[2]
        fid = NIXPKGS_TO_FLATHUB.get(attr.lower(), "")
        out.append(
            AppEntry(
                id=f"nix:{attr}",
                name=pname or attr,
                summary=desc,
                description=desc,
                nix_attr=attr,
                flatpak_id=fid,
                version=version,
                score=score,
            )
        )
    return out


def search_nixpkgs_live(query: str, limit: int = 30, timeout: float = 15.0) -> list[AppEntry]:
    """Run live `nix search --json` fallback when local index hasn't been built yet."""
    q = (query or "").strip()
    if not q or not shutil.which("nix"):
        return []
    try:
        res = subprocess.run(
            ["nix", "search", "--json", "nixpkgs", q],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if res.returncode != 0:
            return []
        raw = json.loads(res.stdout or "{}")
    except Exception:
        return []

    q_low = q.lower()
    scored: list[tuple[int, AppEntry]] = []
    for full_key, val in raw.items():
        if not isinstance(val, dict):
            continue
        parts = full_key.split(".", 2)
        attr = parts[2] if len(parts) == 3 else full_key
        pname = str(val.get("pname") or attr)
        version = str(val.get("version") or "")
        desc = str(val.get("description") or "")
        sc = max(0, _score_nix_item(q_low, attr, pname, desc))
        fid = NIXPKGS_TO_FLATHUB.get(attr.lower(), "")
        scored.append(
            (
                sc,
                AppEntry(
                    id=f"nix:{attr}",
                    name=pname,
                    summary=desc,
                    description=desc,
                    nix_attr=attr,
                    flatpak_id=fid,
                    version=version,
                    score=sc,
                ),
            )
        )
    scored.sort(key=lambda pair: (-pair[0], len(pair[1].nix_attr), pair[1].nix_attr))
    return [pair[1] for pair in scored[:limit]]


def get_offline_seed_entries() -> list[AppEntry]:
    out: list[AppEntry] = []
    for item in OFFLINE_SEED_APPS:
        attr = item["attr"]
        out.append(
            AppEntry(
                id=f"nix:{attr}",
                name=item["name"],
                summary=item["summary"],
                description=item["summary"],
                developer=item["developer"],
                nix_attr=attr,
                flatpak_id=NIXPKGS_TO_FLATHUB.get(attr.lower(), ""),
                categories=[item["category"]],
            )
        )
    return out


def merge_results(flathub_hits: list[AppEntry], nix_hits: list[AppEntry], query: str = "") -> list[AppEntry]:
    """Merge rich Flathub entries with authoritative nixpkgs hits without duplicates."""
    merged: list[AppEntry] = []
    by_attr: dict[str, AppEntry] = {}
    by_name: dict[str, AppEntry] = {}
    by_fid: dict[str, AppEntry] = {}
    q_low = (query or "").strip().lower()

    for fh in flathub_hits:
        match_flathub_to_nix(fh)
        # Rich store apps get a presentation boost in App Store search
        base = 75
        n_low = fh.name.lower()
        if q_low:
            if n_low == q_low or (fh.nix_attr and fh.nix_attr.lower() == q_low):
                base = 140
            elif n_low.startswith(q_low) or (fh.nix_attr and fh.nix_attr.lower().startswith(q_low)):
                base = 115
            elif q_low in n_low or q_low in fh.summary.lower():
                base = 92
        fh.score = base + (10 if fh.is_verified else 0) + min(fh.installs_last_month // 20000, 12)
        merged.append(fh)
        if fh.nix_attr:
            by_attr[fh.nix_attr.lower()] = fh
        by_name[n_low] = fh
        if fh.flatpak_id:
            by_fid[fh.flatpak_id.lower()] = fh

    for nx in nix_hits:
        attr_low = nx.nix_attr.lower()
        name_low = nx.name.lower()
        target = by_attr.get(attr_low)
        if target is None and nx.flatpak_id:
            target = by_fid.get(nx.flatpak_id.lower())
        if target is None and "." not in nx.nix_attr:
            cand = by_name.get(name_low)
            if cand is not None and not cand.nix_attr:
                target = cand

        if target is not None:
            if not target.nix_attr:
                target.nix_attr = nx.nix_attr
                by_attr[attr_low] = target
            if not target.version and nx.version:
                target.version = nx.version
            if not target.summary and nx.summary:
                target.summary = nx.summary
            target.score = max(target.score, nx.score + 20)
        else:
            merged.append(nx)
            by_attr[attr_low] = nx
            by_name.setdefault(name_low, nx)

    merged.sort(key=lambda e: (-e.score, -e.installs_last_month, e.name.lower()))
    return merged


def apply_installed_state(
    entries: list[AppEntry],
    declared_pkgs: set[str],
    profile_pkgs: set[str],
    flatpak_ids: set[str],
) -> None:
    """Annotate AppEntry objects with live installed status across all three backends."""
    declared_low = {p.lower().removeprefix("pkgs.") for p in declared_pkgs}
    profile_low = {p.lower().removeprefix("pkgs.") for p in profile_pkgs}
    flatpak_low = {f.lower() for f in flatpak_ids}

    for entry in entries:
        attr_low = entry.nix_attr.lower() if entry.nix_attr else ""
        fid_low = entry.flatpak_id.lower() if entry.flatpak_id else ""
        entry.declared_in_nix = bool(attr_low and attr_low in declared_low)
        entry.installed_profile = bool(attr_low and attr_low in profile_low)
        entry.installed_flatpak = bool(fid_low and fid_low in flatpak_low)
        entry.installed_nix = entry.declared_in_nix
        if not entry.installed_nix and attr_low and "." not in attr_low:
            bin_path = shutil.which(attr_low)
            if bin_path:
                real = os.path.realpath(bin_path)
                m_store = re.match(r"^/nix/store/[a-z0-9]{32}-([^/]+)(?:/|$)", real)
                if m_store:
                    drv = m_store.group(1)
                    base = re.sub(r"-\d.*$", "", drv).lower()
                    if base in (attr_low, f"{attr_low}-unstable"):
                        entry.installed_nix = True
