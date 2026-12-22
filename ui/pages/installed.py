"""Installed / Library page — declarative packages, nix profile, Flatpak & index status."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk, Pango

from nix_shelf.i18n import tr
from nix_shelf.models import InstalledPackage, NixTarget
from ui import tokens as T


class InstalledPage(Gtk.Box):
    def __init__(
        self,
        on_remove_pkg: Callable[[InstalledPackage], None],
        on_open_pkg: Callable[[InstalledPackage], None],
        on_promote_pkg: Callable[[InstalledPackage], None],
        on_refresh_index: Callable[[], None],
        on_review_pending: Callable[[], None],
        on_open_prefs: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._on_remove = on_remove_pkg
        self._on_open = on_open_pkg
        self._on_promote = on_promote_pkg
        self._on_refresh_index = on_refresh_index
        self._on_review = on_review_pending
        self._on_prefs = on_open_prefs

        self._target: NixTarget | None = None
        self._decl: list[InstalledPackage] = []
        self._prof: list[InstalledPackage] = []
        self._nix_env: list[InstalledPackage] = []
        self._flat: list[InstalledPackage] = []
        self._pending_count = 0
        self._index_count = 0
        self._index_building = False
        self._filter = ""

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)

        self._inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["xl"])
        self._inner.set_margin_top(T.SPACE["lg"])
        self._inner.set_margin_bottom(88)
        self._inner.set_margin_start(T.SPACE["xl"])
        self._inner.set_margin_end(T.SPACE["xl"])

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._title_lbl = Gtk.Label(label=tr("installed.title"))
        self._title_lbl.add_css_class("ns-display")
        self._title_lbl.set_xalign(0.0)
        self._sub_lbl = Gtk.Label(label=tr("installed.subtitle"))
        self._sub_lbl.add_css_class("body")
        self._sub_lbl.add_css_class("ns-dim")
        self._sub_lbl.set_xalign(0.0)
        head.append(self._title_lbl)
        head.append(self._sub_lbl)
        self._inner.append(head)

        self._top_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["lg"])
        self._inner.append(self._top_box)

        # Keep SearchEntry persistent so typing never steals focus
        self._filter_entry = Gtk.SearchEntry()
        self._filter_entry.set_placeholder_text(tr("installed.filter"))
        self._filter_entry.add_css_class("ns-search")
        self._filter_entry.add_css_class("compact")
        self._filter_entry.connect("search-changed", self._on_filter_changed)
        self._inner.append(self._filter_entry)

        self._sections_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["xl"])
        self._inner.append(self._sections_box)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(980)
        clamp.set_tightening_threshold(760)
        clamp.set_child(self._inner)
        scroller.set_child(clamp)
        self.append(scroller)

    def update_data(
        self,
        target: NixTarget | None,
        declarative: list[InstalledPackage],
        profile: list[InstalledPackage],
        nix_env: list[InstalledPackage],
        flatpak: list[InstalledPackage],
        pending_count: int,
        index_count: int,
        index_building: bool,
    ) -> None:
        self._target = target
        self._decl = declarative
        self._prof = profile
        self._nix_env = nix_env
        self._flat = flatpak
        self._pending_count = pending_count
        self._index_count = index_count
        self._index_building = index_building
        self._render()

    @staticmethod
    def _clear_box(box: Gtk.Box) -> None:
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    def _render(self) -> None:
        self._title_lbl.set_text(tr("installed.title"))
        self._sub_lbl.set_text(tr("installed.subtitle"))
        self._filter_entry.set_placeholder_text(tr("installed.filter"))
        self._clear_box(self._top_box)

        # Pending changes card
        if self._pending_count > 0:
            pcard = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            pcard.add_css_class("ns-banner")
            pbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            pbox.set_hexpand(True)
            key = "pending.summary_one" if self._pending_count == 1 else "pending.summary_many"
            pt = Gtk.Label(label=tr(key, count=self._pending_count))
            pt.add_css_class("ns-app-title")
            pt.set_xalign(0.0)
            pbox.append(pt)
            pcard.append(pbox)
            pbtn = Gtk.Button(label=tr("pending.preview"))
            pbtn.add_css_class("ns-action-primary")
            pbtn.connect("clicked", lambda _b: self._on_review())
            pcard.append(pbtn)
            self._top_box.append(pcard)

        # Target & Catalog Index Status Cards (2 columns)
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        top_row.set_homogeneous(True)

        tcard = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        tcard.add_css_class("ns-surface-panel")
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        tbox.set_hexpand(True)
        tl = Gtk.Label(label=tr("installed.target"))
        tl.add_css_class("ns-eyebrow")
        tl.set_xalign(0.0)
        tv = Gtk.Label(label=self._target.label if self._target else tr("installed.target.missing"))
        tv.add_css_class("ns-app-title")
        tv.set_xalign(0.0)
        tv.set_ellipsize(Pango.EllipsizeMode.START)
        tbox.append(tl)
        tbox.append(tv)
        tcard.append(tbox)
        tbtn = Gtk.Button(label=tr("prefs.target_choose"))
        tbtn.add_css_class("ns-pill")
        tbtn.set_valign(Gtk.Align.CENTER)
        tbtn.connect("clicked", lambda _b: self._on_prefs())
        tcard.append(tbtn)
        top_row.append(tcard)

        icard = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        icard.add_css_class("ns-surface-panel")
        ibox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        ibox.set_hexpand(True)
        il = Gtk.Label(label=tr("installed.index_card"))
        il.add_css_class("ns-eyebrow")
        il.set_xalign(0.0)
        if self._index_building:
            iv_text = tr("installed.index_building")
        elif self._index_count > 0:
            formatted = f"{self._index_count:,}".replace(",", ".")
            iv_text = tr("installed.index_status_ready", count=formatted)
        else:
            iv_text = tr("installed.index_status_empty")
        iv = Gtk.Label(label=iv_text)
        iv.add_css_class("ns-app-title")
        iv.add_css_class("ns-tnum")
        iv.set_xalign(0.0)
        ibox.append(il)
        ibox.append(iv)
        icard.append(ibox)
        ibtn = Gtk.Button(label=tr("installed.index_rebuild"))
        ibtn.add_css_class("ns-pill")
        ibtn.set_valign(Gtk.Align.CENTER)
        ibtn.set_sensitive(not self._index_building)
        ibtn.connect("clicked", lambda _b: self._on_refresh_index())
        icard.append(ibtn)
        top_row.append(icard)
        self._top_box.append(top_row)

        self._render_sections()

    def _render_sections(self) -> None:
        self._clear_box(self._sections_box)
        q = self._filter.strip().lower()

        # Calm note about temporary nix run / nix shell sessions
        temp_note = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        temp_note.add_css_class("ns-banner")
        temp_note.append(Gtk.Image.new_from_icon_name("utilities-terminal-symbolic"))
        tn_lbl = Gtk.Label(label=tr("installed.temp_hint"))
        tn_lbl.add_css_class("caption")
        tn_lbl.set_wrap(True)
        tn_lbl.set_xalign(0.0)
        temp_note.append(tn_lbl)
        self._sections_box.append(temp_note)

        self._append_section(
            tr("installed.declarative_title"),
            [p for p in self._decl if not q or q in p.name.lower()],
            tr("installed.declarative_empty"),
            allow_promote=False,
        )
        self._append_section(
            tr("installed.profile_title"),
            [p for p in self._prof if not q or q in p.name.lower()],
            tr("installed.profile_empty"),
            allow_promote=bool(self._target),
        )
        self._append_section(
            tr("installed.nix_env_title"),
            [p for p in self._nix_env if not q or q in p.name.lower()],
            tr("installed.nix_env_empty"),
            allow_promote=bool(self._target),
        )
        self._append_section(
            tr("installed.flatpak_title"),
            [p for p in self._flat if not q or q in p.name.lower() or q in p.identifier.lower()],
            tr("installed.flatpak_empty"),
            allow_promote=False,
        )

    def _on_filter_changed(self, entry: Gtk.SearchEntry) -> None:
        self._filter = entry.get_text()
        self._render_sections()

    def _append_section(
        self,
        title: str,
        pkgs: list[InstalledPackage],
        empty_msg: str,
        allow_promote: bool = False,
    ) -> None:
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        head = Gtk.Label(label=f"{title} ({len(pkgs)})")
        head.add_css_class("ns-section-title")
        head.add_css_class("ns-tnum")
        head.set_xalign(0.0)
        wrap.append(head)

        if not pkgs:
            em = Gtk.Label(label=empty_msg)
            em.add_css_class("body")
            em.add_css_class("ns-dim")
            em.set_xalign(0.0)
            wrap.append(em)
            self._sections_box.append(wrap)
            return

        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_homogeneous(True)
        grid.set_column_spacing(10)
        grid.set_row_spacing(8)
        grid.set_min_children_per_line(1)
        grid.set_max_children_per_line(1 if allow_promote else 2)
        for pkg in pkgs:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("ns-chart-row")

            ico = Gtk.Image.new_from_icon_name(pkg.icon_name or "package-x-generic-symbolic")
            ico.set_pixel_size(24)
            row.append(ico)

            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            txt.set_hexpand(True)
            txt.set_valign(Gtk.Align.CENTER)
            nl = Gtk.Label(label=pkg.name)
            nl.add_css_class("ns-app-title")
            nl.set_xalign(0.0)
            nl.set_ellipsize(Pango.EllipsizeMode.END)
            txt.append(nl)

            if pkg.version:
                sub = pkg.version
            elif pkg.identifier and pkg.identifier != pkg.name:
                sub = pkg.identifier
            elif pkg.source == "declarative":
                sub = "nixpkgs · .nix"
            elif pkg.source == "nix_profile":
                sub = "nix profile"
            elif pkg.source == "nix_env":
                sub = "nix-env"
            else:
                sub = "Flatpak"
            sl = Gtk.Label(label=sub)
            sl.add_css_class("caption")
            sl.add_css_class("ns-dim")
            sl.set_xalign(0.0)
            sl.set_ellipsize(Pango.EllipsizeMode.END)
            txt.append(sl)
            row.append(txt)

            click = Gtk.GestureClick.new()
            click.connect("released", lambda _g, _n, _x, _y, p=pkg: self._on_open(p))
            txt.add_controller(click)

            if allow_promote and pkg.nix_attr:
                prom = Gtk.Button(label=tr("action.promote"))
                prom.add_css_class("ns-action-soft")
                prom.set_valign(Gtk.Align.CENTER)
                prom.set_cursor(Gdk.Cursor.new_from_name("pointer"))
                prom.connect("clicked", lambda _b, p=pkg: self._on_promote(p))
                row.append(prom)

            rm = Gtk.Button(label=tr("action.remove"))
            rm.add_css_class("ns-action-danger")
            rm.set_valign(Gtk.Align.CENTER)
            rm.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            rm.connect("clicked", lambda _b, p=pkg: self._on_remove(p))
            row.append(rm)
            grid.insert(row, -1)

        wrap.append(grid)
        self._sections_box.append(wrap)
