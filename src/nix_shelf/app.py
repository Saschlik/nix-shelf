"""GTK4 / Libadwaita application entry point and CLI flag handling."""

from __future__ import annotations

import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib

from . import APP_ID, theme
from .config import load_config
from .i18n import set_language


class NixShelfApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._initial_tab = "discover"
        self._initial_search = ""
        self._initial_app = ""

    def do_activate(self) -> None:
        from ui.window import NixShelfWindow

        cfg = load_config()
        set_language(cfg.language)

        win = self.props.active_window
        if win is None:
            # Register bundled SVG app icon cleanly even when running from a source checkout
            pkg_root = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
            icon_dir = os.path.join(pkg_root, "assets", "icons")
            if os.path.isdir(icon_dir):
                from gi.repository import Gdk, Gtk

                dpy = Gdk.Display.get_default()
                if dpy is not None:
                    Gtk.IconTheme.get_for_display(dpy).add_search_path(icon_dir)
            theme.apply()
            theme.watch()
            win = NixShelfWindow(self, cfg)

        if self._initial_search:
            win.open_search(self._initial_search)
            self._initial_search = ""
        elif self._initial_app:
            win.open_app_by_query(self._initial_app)
            self._initial_app = ""
        else:
            win.select_tab(self._initial_tab)

        win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        args = command_line.get_arguments()[1:]
        for arg in args:
            if arg.startswith("--tab="):
                tab = arg.split("=", 1)[1].strip().lower()
                if tab in ("discover", "categories", "search", "installed"):
                    self._initial_tab = tab
            elif arg.startswith("--search="):
                self._initial_search = arg.split("=", 1)[1].strip()
                self._initial_tab = "search"
            elif arg.startswith("--app="):
                self._initial_app = arg.split("=", 1)[1].strip()
            elif not arg.startswith("-") and not self._initial_search:
                self._initial_tab = arg.strip().lower() if arg in ("discover", "categories", "search", "installed") else self._initial_tab
        self.activate()
        return 0


def main(argv: list[str] | None = None) -> int:
    app = NixShelfApp()
    return int(app.run(argv if argv is not None else sys.argv))
