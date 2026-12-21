"""Async disk-cached image loader returning GTK4 Gdk.Texture objects."""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .config import IMG_CACHE_DIR

_ALLOWED_HOSTS = {"dl.flathub.org", "flathub.org"}
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_USER_AGENT = "nix-shelf/0.1 (+https://github.com/Saschlik/nix-shelf)"

_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="nix-shelf-img")
_mem_cache: dict[str, object] = {}
_mem_lock = threading.Lock()


def _is_allowed_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and (parsed.hostname or "") in _ALLOWED_HOSTS


def _disk_path(url: str) -> str:
    ext = ".png"
    path_low = urllib.parse.urlparse(url).path.lower()
    for cand in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
        if path_low.endswith(cand):
            ext = cand
            break
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:28]
    return os.path.join(IMG_CACHE_DIR, f"{digest}{ext}")


def _download_bytes(url: str) -> bytes | None:
    if not _is_allowed_url(url):
        return None
    dest = _disk_path(url)
    if os.path.isfile(dest) and os.path.getsize(dest) > 0:
        try:
            with open(dest, "rb") as fh:
                return fh.read(_MAX_IMAGE_BYTES)
        except OSError:
            pass

    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                return None
            data = resp.read(_MAX_IMAGE_BYTES)
            if not data:
                return None
    except (urllib.error.URLError, TimeoutError, OSError):
        return None

    try:
        os.makedirs(IMG_CACHE_DIR, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=IMG_CACHE_DIR, prefix=".img-", suffix=".tmp")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
        os.replace(tmp_path, dest)
    except OSError:
        pass
    return data


def load_texture_async(url: str, on_ready: Callable[[object | None], None]) -> None:
    """Fetch an image asynchronously and invoke `on_ready(Gdk.Texture | None)` on the GTK main loop."""
    if not url or not _is_allowed_url(url):
        return

    with _mem_lock:
        cached = _mem_cache.get(url)
    if cached is not None:
        on_ready(cached)
        return

    def _task() -> None:
        raw = _download_bytes(url)
        if not raw:
            return
        try:
            import gi

            gi.require_version("Gdk", "4.0")
            from gi.repository import Gdk, GLib

            gbytes = GLib.Bytes.new(raw)
            texture = Gdk.Texture.new_from_bytes(gbytes)
            with _mem_lock:
                if len(_mem_cache) > 256:
                    _mem_cache.clear()
                _mem_cache[url] = texture
            GLib.idle_add(lambda: (on_ready(texture), False)[1])
        except Exception:
            return

    _pool.submit(_task)


def clear_caches() -> None:
    """Remove cached images and API metadata from XDG cache directory."""
    import shutil

    from .config import API_CACHE_DIR

    with _mem_lock:
        _mem_cache.clear()
    for path in (IMG_CACHE_DIR, API_CACHE_DIR):
        if os.path.isdir(path):
            try:
                shutil.rmtree(path)
            except OSError:
                pass
