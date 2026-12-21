"""Search page — instant hybrid nixpkgs + Flathub App Store search."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from nix_shelf.i18n import tr
from nix_shelf.models import AppEntry
from ui import tokens as T
from ui.widgets import make_chart_row, make_empty_state


class SearchPage(Gtk.Box):
    def __init__(
        self,
        on_search: Callable[[str], None],
        on_open_app: Callable[[AppEntry], None],
        on_action: Callable[[AppEntry, str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._on_search = on_search
        self._on_open = on_open_app
        self._on_action = on_action
        self._debounce_id: int | None = None
        self._filter = "all"
        self._last_query = ""
        self._last_results: list[AppEntry] = []

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["lg"])
        root.set_margin_top(T.SPACE["lg"])
        root.set_margin_bottom(88)
        root.set_margin_start(T.SPACE["xl"])
        root.set_margin_end(T.SPACE["xl"])

        # Centered Capsule Search Bar
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(tr("search.placeholder"))
        self.search_entry.add_css_class("ns-search")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", self._on_changed)
        self.search_entry.connect("activate", self._on_activate)
        root.append(self.search_entry)

        # Source filter pills
        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._filter_btns: dict[str, Gtk.Button] = {}
        for fid, fkey in (
            ("all", "search.filter.all"),
            ("nixpkgs", "search.filter.nixpkgs"),
            ("flatpak", "search.filter.flatpak"),
            ("foss", "search.filter.foss"),
        ):
            btn = Gtk.Button(label=tr(fkey))
            btn.add_css_class("ns-chip")
            if fid == self._filter:
                btn.add_css_class("active")
            btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            btn.connect("clicked", lambda _b, f=fid: self._set_filter(f))
            self._filter_btns[fid] = btn
            filter_row.append(btn)
        root.append(filter_row)

        # Subtle background index banner (hidden when ready)
        self._index_banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._index_banner.add_css_class("ns-banner")
        isp = Gtk.Spinner()
        isp.start()
        self._index_banner.append(isp)
        ilbl = Gtk.Label(label=tr("search.index_hint"))
        ilbl.add_css_class("caption")
        self._index_banner.append(ilbl)
        self._index_banner.set_visible(False)
        root.append(self._index_banner)

        self._body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["md"])
        root.append(self._body)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(T.CONTENT_MAX)
        clamp.set_tightening_threshold(860)
        clamp.set_child(root)
        scroller.set_child(clamp)
        self.append(scroller)

        self._show_welcome()

    def set_index_building(self, building: bool) -> None:
        self._index_banner.set_visible(building)

    def focus_input(self) -> None:
        self.search_entry.grab_focus()

    def run_query(self, query: str) -> None:
        self.search_entry.set_text(query)
        self._trigger_now()

    def _on_changed(self, _entry: Gtk.SearchEntry) -> None:
        if self._debounce_id is not None:
            GLib.source_remove(self._debounce_id)
        self._debounce_id = GLib.timeout_add(220, self._fire_debounced)

    def _on_activate(self, _entry: Gtk.SearchEntry) -> None:
        if self._debounce_id is not None:
            GLib.source_remove(self._debounce_id)
            self._debounce_id = None
        self._trigger_now()

    def _fire_debounced(self) -> bool:
        self._debounce_id = None
        self._trigger_now()
        return GLib.SOURCE_REMOVE

    def _trigger_now(self) -> None:
        q = self.search_entry.get_text().strip()
        self._last_query = q
        if not q:
            self._last_results = []
            self._show_welcome()
            return
        self._show_loading()
        self._on_search(q)

    def _set_filter(self, fid: str) -> None:
        self._filter = fid
        for key, btn in self._filter_btns.items():
            if key == fid:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")
        if self._last_query:
            self._render_results(self._last_query, self._last_results)

    def _clear_body(self) -> None:
        child = self._body.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._body.remove(child)
            child = nxt

    def _show_welcome(self) -> None:
        self._clear_body()
        self._body.append(
            make_empty_state(
                "system-search-symbolic",
                tr("search.empty.title"),
                tr("search.empty.desc"),
            )
        )
        tag_lbl = Gtk.Label(label=tr("search.trending_tags"))
        tag_lbl.add_css_class("ns-eyebrow")
        tag_lbl.set_halign(Gtk.Align.CENTER)
        self._body.append(tag_lbl)

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_column_spacing(8)
        flow.set_row_spacing(8)
        flow.set_max_children_per_line(8)
        flow.set_halign(Gtk.Align.CENTER)
        for term in T.TRENDING_SEARCHES:
            b = Gtk.Button(label=term)
            b.add_css_class("ns-chip")
            b.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            b.connect("clicked", lambda _b, t=term: self.run_query(t))
            flow.insert(b, -1)
        self._body.append(flow)

    def _show_loading(self) -> None:
        self._clear_body()
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_margin_top(24)
        box.set_halign(Gtk.Align.CENTER)
        sp = Gtk.Spinner()
        sp.start()
        box.append(sp)
        lbl = Gtk.Label(label=tr("search.searching"))
        lbl.add_css_class("ns-dim")
        box.append(lbl)
        self._body.append(box)

    def set_results(self, query: str, results: list[AppEntry]) -> None:
        if query.strip() != self.search_entry.get_text().strip():
            return
        self._last_query = query
        self._last_results = results
        self._render_results(query, results)

    def _render_results(self, query: str, results: list[AppEntry]) -> None:
        self._clear_body()
        filtered: list[AppEntry] = []
        for r in results:
            if self._filter == "nixpkgs" and not r.nix_attr:
                continue
            if self._filter == "flatpak" and not r.flatpak_id:
                continue
            if self._filter == "foss" and not r.is_free_license:
                continue
            filtered.append(r)

        if not filtered:
            self._body.append(
                make_empty_state(
                    "edit-find-symbolic",
                    tr("search.no_results", query=query),
                    tr("search.no_results.desc"),
                )
            )
            return

        count_lbl = Gtk.Label(label=tr("search.results_count", count=len(filtered)))
        count_lbl.add_css_class("caption-heading")
        count_lbl.add_css_class("ns-dim")
        count_lbl.set_xalign(0.0)
        self._body.append(count_lbl)

        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_homogeneous(True)
        grid.set_column_spacing(12)
        grid.set_row_spacing(10)
        grid.set_min_children_per_line(1)
        grid.set_max_children_per_line(2)
        for item in filtered:
            grid.insert(make_chart_row(item, None, self._on_open, self._on_action), -1)
        self._body.append(grid)
