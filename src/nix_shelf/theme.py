"""Zero-border theme bridge: native Libadwaita Light/Dark + optional live Matugen M3 palette."""

from __future__ import annotations

import json
import os
import re

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

_PKG_ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
APP_CSS = os.path.join(_PKG_ROOT, "ui", "style.css")

_MATUGEN_JSON_CANDIDATES = (
    os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "matugen/generated/astal-colors.json"),
    os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "balonix/runtime/configs/matugen/generated/astal-colors.json"),
    "/etc/balonix/configs/matugen/generated/astal-colors.json",
)
_MATUGEN_CSS_CANDIDATES = (
    os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "matugen/generated/gtk-4.css"),
    os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "balonix/runtime/configs/matugen/generated/gtk-4.css"),
    "/etc/balonix/configs/matugen/generated/gtk-4.css",
)

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{3,8}$")

_M3_LIGHT_FALLBACKS = (
    ("surface", "@window_bg_color"),
    ("surface_dim", "@window_bg_color"),
    ("surface_bright", "@view_bg_color"),
    ("surface_container_lowest", "@view_bg_color"),
    ("surface_container_low", "@headerbar_bg_color"),
    ("surface_container", "@card_bg_color"),
    ("surface_container_high", "shade(@window_bg_color, 0.94)"),
    ("surface_container_highest", "shade(@window_bg_color, 0.89)"),
    ("primary", "@accent_bg_color"),
    ("on_primary", "@accent_fg_color"),
    ("primary_container", "alpha(@accent_bg_color, 0.16)"),
    ("on_primary_container", "@accent_color"),
    ("secondary", "@accent_color"),
    ("secondary_container", "shade(@window_bg_color, 0.93)"),
    ("on_secondary_container", "@window_fg_color"),
    ("error", "@destructive_bg_color"),
    ("on_error", "@destructive_fg_color"),
    ("error_container", "alpha(@destructive_bg_color, 0.16)"),
    ("on_error_container", "@error_color"),
    ("on_surface", "@window_fg_color"),
    ("on_surface_variant", "alpha(@window_fg_color, 0.68)"),
)

_M3_DARK_FALLBACKS = (
    ("surface", "@window_bg_color"),
    ("surface_dim", "@window_bg_color"),
    ("surface_bright", "lighter(@card_bg_color)"),
    ("surface_container_lowest", "@view_bg_color"),
    ("surface_container_low", "@headerbar_bg_color"),
    ("surface_container", "@card_bg_color"),
    ("surface_container_high", "mix(@window_bg_color, @window_fg_color, 0.10)"),
    ("surface_container_highest", "mix(@window_bg_color, @window_fg_color, 0.16)"),
    ("primary", "@accent_bg_color"),
    ("on_primary", "@accent_fg_color"),
    ("primary_container", "alpha(@accent_bg_color, 0.22)"),
    ("on_primary_container", "@window_fg_color"),
    ("secondary", "@accent_color"),
    ("secondary_container", "mix(@window_bg_color, @window_fg_color, 0.12)"),
    ("on_secondary_container", "@window_fg_color"),
    ("error", "@destructive_bg_color"),
    ("on_error", "@destructive_fg_color"),
    ("error_container", "alpha(@destructive_bg_color, 0.22)"),
    ("on_error_container", "@window_fg_color"),
    ("on_surface", "@window_fg_color"),
    ("on_surface_variant", "alpha(@window_fg_color, 0.72)"),
)

_provider: Gtk.CssProvider | None = None
_monitors: list[Gio.FileMonitor] = []
_debounce_id: int | None = None


def _read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def _load_matugen_palette() -> dict[str, str]:
    for path in _MATUGEN_JSON_CANDIDATES:
        raw = _read(path)
        if not raw:
            continue
        try:
            data = json.loads(raw)
            if isinstance(data, dict) and data:
                return data
        except Exception:
            continue
    return {}


def _load_matugen_css() -> str:
    for path in _MATUGEN_CSS_CANDIDATES:
        raw = _read(path)
        if raw:
            return raw
    return ""


def _compose_css() -> str:
    palette = _load_matugen_palette()
    is_dark = Adw.StyleManager.get_default().get_dark()
    fallbacks = _M3_DARK_FALLBACKS if is_dark else _M3_LIGHT_FALLBACKS
    lines = []
    for key, fallback in fallbacks:
        val = str(palette.get(key, "")).strip()
        color = val if _HEX_RE.match(val) else fallback
        lines.append(f"@define-color m3_{key} {color};")
    matugen_gtk = _load_matugen_css() if palette else ""
    app_css = _read(APP_CSS)
    return "\n".join(lines) + "\n" + matugen_gtk + "\n" + app_css


def apply() -> bool:
    global _provider
    display = Gdk.Display.get_default()
    if display is None:
        return False
    if _provider is not None:
        Gtk.StyleContext.remove_provider_for_display(display, _provider)
    _provider = Gtk.CssProvider()
    _provider.connect("parsing-error", _on_parsing_error)
    _provider.load_from_data(_compose_css().encode("utf-8"), -1)
    Gtk.StyleContext.add_provider_for_display(
        display, _provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
    )
    return True


def _on_parsing_error(_provider: Gtk.CssProvider, _section: object, error: GLib.Error) -> None:
    print(f"[nix-shelf.theme] CSS error: {error.message}")


def watch() -> None:
    """Re-apply theme when system color scheme or Matugen files change."""
    global _monitors
    for old in _monitors:
        try:
            old.cancel()
        except Exception:
            pass
    _monitors = []

    def _reload() -> bool:
        global _debounce_id
        _debounce_id = None
        apply()
        return GLib.SOURCE_REMOVE

    def _schedule(*_args: object) -> None:
        global _debounce_id
        if _debounce_id is not None:
            GLib.source_remove(_debounce_id)
        _debounce_id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 80, _reload)

    sm = Adw.StyleManager.get_default()
    sm.connect("notify::dark", _schedule)

    for path in (*_MATUGEN_JSON_CANDIDATES, *_MATUGEN_CSS_CANDIDATES, APP_CSS):
        if not os.path.isdir(os.path.dirname(path)):
            continue
        try:
            mon = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            mon.connect("changed", _schedule)
            _monitors.append(mon)
        except Exception:
            continue
