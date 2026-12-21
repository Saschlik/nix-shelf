"""Categories page — colorful flat App Store grid with drill-down view."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk

from nix_shelf.i18n import tr
from nix_shelf.models import AppEntry
from ui import tokens as T
from ui.widgets import make_chart_row, make_empty_state


class CategoriesPage(Gtk.Box):
    def __init__(
        self,
        on_fetch_category: Callable[[str], None],
        on_open_app: Callable[[AppEntry], None],
        on_action: Callable[[AppEntry, str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._on_fetch = on_fetch_category
        self._on_open = on_open_app
        self._on_action = on_action
        self._active_category = ""

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)

        self._inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["xl"])
        self._inner.set_margin_top(T.SPACE["lg"])
        self._inner.set_margin_bottom(88)
        self._inner.set_margin_start(T.SPACE["xl"])
        self._inner.set_margin_end(T.SPACE["xl"])

        clamp = Adw.Clamp()
        clamp.set_maximum_size(T.CONTENT_MAX)
        clamp.set_tightening_threshold(860)
        clamp.set_child(self._inner)
        scroller.set_child(clamp)
        self.append(scroller)

        self.show_grid()

    def _clear(self) -> None:
        child = self._inner.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._inner.remove(child)
            child = nxt

    def show_grid(self) -> None:
        self._active_category = ""
        self._clear()

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        t = Gtk.Label(label=tr("categories.title"))
        t.add_css_class("ns-display")
        t.set_xalign(0.0)
        s = Gtk.Label(label=tr("categories.subtitle"))
        s.add_css_class("body")
        s.add_css_class("ns-dim")
        s.set_xalign(0.0)
        head.append(t)
        head.append(s)
        self._inner.append(head)

        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_homogeneous(True)
        grid.set_column_spacing(14)
        grid.set_row_spacing(14)
        grid.set_min_children_per_line(1)
        grid.set_max_children_per_line(3)

        for cat in T.CATEGORIES:
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            tile.add_css_class("ns-cat-tile")
            tile.add_css_class(cat["css"])
            tile.set_cursor(Gdk.Cursor.new_from_name("pointer"))

            icon_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            icon_wrap.add_css_class("ns-cat-icon-wrap")
            icon_wrap.set_halign(Gtk.Align.START)
            icon_wrap.set_valign(Gtk.Align.CENTER)
            ico = Gtk.Image.new_from_icon_name(cat["icon"])
            ico.set_pixel_size(22)
            ico.set_halign(Gtk.Align.CENTER)
            ico.set_valign(Gtk.Align.CENTER)
            ico.set_hexpand(True)
            ico.set_vexpand(True)
            icon_wrap.append(ico)
            tile.append(icon_wrap)

            lbl = Gtk.Label(label=tr(f"categories.{cat['key']}"))
            lbl.add_css_class("ns-section-title")
            lbl.set_xalign(0.0)
            tile.append(lbl)

            desc = Gtk.Label(label=tr(f"categories.{cat['key']}.desc"))
            desc.add_css_class("caption")
            desc.add_css_class("ns-dim")
            desc.set_xalign(0.0)
            desc.set_wrap(True)
            tile.append(desc)

            cid = cat["id"]
            click = Gtk.GestureClick.new()
            click.connect("released", lambda _g, _n, _x, _y, c=cid: self.open_category(c))
            tile.add_controller(click)
            grid.insert(tile, -1)

        self._inner.append(grid)

    def open_category(self, category_id: str) -> None:
        self._active_category = category_id
        self._clear()

        cat_meta = next((c for c in T.CATEGORIES if c["id"] == category_id), T.CATEGORIES[0])
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        back = Gtk.Button(label=f"‹  {tr('categories.back')}")
        back.add_css_class("ns-pill")
        back.connect("clicked", lambda _b: self.show_grid())
        bar.append(back)
        self._inner.append(bar)

        t = Gtk.Label(label=tr(f"categories.{cat_meta['key']}"))
        t.add_css_class("ns-display")
        t.set_xalign(0.0)
        self._inner.append(t)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(48)
        box.set_halign(Gtk.Align.CENTER)
        sp = Gtk.Spinner()
        sp.set_size_request(28, 28)
        sp.start()
        box.append(sp)
        lbl = Gtk.Label(label=tr("categories.loading"))
        lbl.add_css_class("ns-dim")
        box.append(lbl)
        self._results_holder = box
        self._inner.append(box)

        self._on_fetch(category_id)

    def set_category_results(self, category_id: str, entries: list[AppEntry]) -> None:
        if category_id != self._active_category:
            return
        if hasattr(self, "_results_holder") and self._results_holder.get_parent() == self._inner:
            self._inner.remove(self._results_holder)

        if not entries:
            holder = make_empty_state(
                "folder-open-symbolic",
                tr("discover.offline.title"),
                tr("discover.offline.desc"),
            )
            self._results_holder = holder
            self._inner.append(holder)
            return

        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_homogeneous(True)
        grid.set_column_spacing(12)
        grid.set_row_spacing(10)
        grid.set_min_children_per_line(1)
        grid.set_max_children_per_line(2)
        for item in entries:
            grid.insert(make_chart_row(item, None, self._on_open, self._on_action), -1)
        self._results_holder = grid
        self._inner.append(grid)
