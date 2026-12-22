"""Discover page — Apple App Store 'Today' & Google Play 'For You' storefront."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gtk, Pango

from nix_shelf import media
from nix_shelf.i18n import tr
from nix_shelf.models import AppEntry
from ui import tokens as T
from ui.widgets import (
    attach_horizontal_drag_scroll,
    make_action_button,
    make_app_icon,
    make_carousel_nav_buttons,
    make_chart_row,
    make_empty_state,
    make_horizontal_shelf,
)


class DiscoverPage(Gtk.Box):
    def __init__(
        self,
        on_open_app: Callable[[AppEntry], None],
        on_action: Callable[[AppEntry, str], None],
        on_open_category: Callable[[str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._on_open = on_open_app
        self._on_action = on_action
        self._on_category = on_open_category

        self._hero_items: list[AppEntry] = []
        self._hero_idx = 0
        self._hero_preview_urls: dict[str, str] = {}
        self._initial_load = True

        self._scroller = Gtk.ScrolledWindow()
        self._scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroller.set_vexpand(True)
        self._scroller.set_hexpand(True)

        clamp = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["xxl"])
        clamp.set_margin_top(T.SPACE["lg"])
        clamp.set_margin_bottom(88)
        clamp.set_margin_start(T.SPACE["xl"])
        clamp.set_margin_end(T.SPACE["xl"])
        clamp.set_valign(Gtk.Align.START)
        self._inner = clamp

        try:
            import gi as _gi

            _gi.require_version("Adw", "1")
            from gi.repository import Adw

            adw_clamp = Adw.Clamp()
            adw_clamp.set_maximum_size(T.CONTENT_MAX)
            adw_clamp.set_tightening_threshold(860)
            adw_clamp.set_child(clamp)
            self._scroller.set_child(adw_clamp)
        except Exception:
            self._scroller.set_child(clamp)

        self.append(self._scroller)
        self.show_loading()

    def show_loading(self) -> None:
        self._clear()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(96)
        box.set_halign(Gtk.Align.CENTER)
        sp = Gtk.Spinner()
        sp.set_size_request(32, 32)
        sp.start()
        box.append(sp)
        lbl = Gtk.Label(label=tr("discover.loading"))
        lbl.add_css_class("ns-dim")
        box.append(lbl)
        self._inner.append(box)

    def _clear(self) -> None:
        child = self._inner.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._inner.remove(child)
            child = nxt

    def set_hero_screenshot(self, app_id: str, url: str) -> None:
        if not url:
            return
        self._hero_preview_urls[app_id] = url
        if self._hero_items and self._hero_items[self._hero_idx].id == app_id:
            if hasattr(self, "_hero_slot"):
                self._rebuild_hero_content()

    def populate(
        self,
        popular: list[AppEntry],
        trending: list[AppEntry],
        updated: list[AppEntry],
        creative: list[AppEntry],
        dev: list[AppEntry],
        offline: bool = False,
    ) -> None:
        self._clear()

        if offline:
            banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            banner.add_css_class("ns-banner")
            ico = Gtk.Image.new_from_icon_name("network-offline-symbolic")
            banner.append(ico)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            t1 = Gtk.Label(label=tr("discover.offline.title"))
            t1.add_css_class("ns-app-title")
            t1.set_xalign(0.0)
            t2 = Gtk.Label(label=tr("discover.offline.desc"))
            t2.add_css_class("caption")
            t2.add_css_class("ns-dim")
            t2.set_xalign(0.0)
            tbox.append(t1)
            tbox.append(t2)
            banner.append(tbox)
            self._inner.append(banner)

        if not popular and not trending and not updated:
            self._inner.append(
                make_empty_state(
                    "system-software-install-symbolic",
                    tr("discover.offline.title"),
                    tr("discover.offline.desc"),
                )
            )
            return

        # 1. Editorial Hero Spotlight (top 3 featured apps)
        hero_pool = (creative[:1] + popular[:2] + trending[:1])[:3]
        seen_ids: set[str] = set()
        self._hero_items = []
        for item in hero_pool:
            if item.id not in seen_ids:
                seen_ids.add(item.id)
                self._hero_items.append(item)
        self._hero_idx = 0
        if self._hero_items:
            self._hero_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            self._rebuild_hero_content()
            self._inner.append(self._hero_slot)

        # 2. Horizontal Category Quick-Chips with arrow buttons & drag-scroll
        chip_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        chip_scroll = Gtk.ScrolledWindow()
        chip_scroll.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
        chip_scroll.set_propagate_natural_height(True)
        chip_scroll.set_hexpand(True)
        attach_horizontal_drag_scroll(chip_scroll)

        chip_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        chip_row.set_margin_top(2)
        chip_row.set_margin_bottom(4)
        for cat in T.CATEGORIES[:8]:
            btn = Gtk.Button()
            btn.add_css_class("ns-chip")
            btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            ci = Gtk.Image.new_from_icon_name(cat["icon"])
            ci.set_pixel_size(14)
            cl = Gtk.Label(label=tr(f"categories.{cat['key']}"))
            inner.append(ci)
            inner.append(cl)
            btn.set_child(inner)
            cid = cat["id"]
            btn.connect("clicked", lambda _b, c=cid, sc=chip_scroll: None if getattr(sc, "_ns_just_dragged", False) else self._on_category(c))
            chip_row.append(btn)
        chip_scroll.set_child(chip_row)

        c_prev, c_next = make_carousel_nav_buttons(chip_scroll, step=320.0)
        chip_bar.append(c_prev)
        chip_bar.append(chip_scroll)
        chip_bar.append(c_next)
        self._inner.append(chip_bar)

        # 3. Apple App Store Style 3-Column Top Charts (Ranks 1–9)
        if popular:
            charts_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            head = Gtk.Label(label=tr("discover.top_charts"))
            head.add_css_class("ns-section-title")
            head.set_xalign(0.0)
            charts_wrap.append(head)

            grid = Gtk.FlowBox()
            grid.set_selection_mode(Gtk.SelectionMode.NONE)
            grid.set_homogeneous(True)
            grid.set_column_spacing(12)
            grid.set_row_spacing(10)
            grid.set_min_children_per_line(1)
            grid.set_max_children_per_line(3)

            for rank, item in enumerate(popular[:9], start=1):
                grid.insert(make_chart_row(item, rank, self._on_open, self._on_action), -1)
            charts_wrap.append(grid)
            self._inner.append(charts_wrap)

        # 4. Curated Horizontal Carousels
        if trending:
            self._inner.append(
                make_horizontal_shelf(
                    tr("discover.trending"),
                    trending[:12],
                    self._on_open,
                    self._on_action,
                )
            )
        if creative:
            self._inner.append(
                make_horizontal_shelf(
                    tr("discover.creative"),
                    creative[:12],
                    self._on_open,
                    self._on_action,
                    on_see_all=lambda: self._on_category("Graphics"),
                )
            )
        if dev:
            self._inner.append(
                make_horizontal_shelf(
                    tr("discover.dev"),
                    dev[:12],
                    self._on_open,
                    self._on_action,
                    on_see_all=lambda: self._on_category("Development"),
                )
            )
        if updated:
            self._inner.append(
                make_horizontal_shelf(
                    tr("discover.recently_updated"),
                    updated[:12],
                    self._on_open,
                    self._on_action,
                )
            )

        if self._initial_load:
            from gi.repository import GLib

            self._initial_load = False

            def _top() -> bool:
                vadj = self._scroller.get_vadjustment()
                if vadj is not None:
                    vadj.set_value(0.0)
                return GLib.SOURCE_REMOVE

            GLib.idle_add(_top)

    def _rebuild_hero_content(self) -> None:
        slot = self._hero_slot
        child = slot.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            slot.remove(child)
            child = nxt

        entry = self._hero_items[self._hero_idx]
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        hero.add_css_class("ns-hero")
        hero.add_css_class("ns-hero-tint")
        hero.set_cursor(Gdk.Cursor.new_from_name("pointer"))

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        left.set_hexpand(True)
        left.set_valign(Gtk.Align.CENTER)

        eyebrow = Gtk.Label(label=tr("discover.featured"))
        eyebrow.add_css_class("ns-eyebrow")
        eyebrow.set_xalign(0.0)
        left.append(eyebrow)

        brand_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        brand_row.append(make_app_icon(entry, size=60, size_class="lg"))

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_col.set_valign(Gtk.Align.CENTER)
        title_col.set_hexpand(True)
        t = Gtk.Label(label=entry.name)
        t.add_css_class("ns-hero-title")
        t.set_xalign(0.0)
        t.set_wrap(True)
        t.set_lines(2)
        t.set_ellipsize(Pango.EllipsizeMode.END)
        title_col.append(t)
        if entry.developer:
            dev = Gtk.Label(label=entry.developer)
            dev.add_css_class("caption-heading")
            dev.add_css_class("ns-dim")
            dev.set_xalign(0.0)
            title_col.append(dev)
        brand_row.append(title_col)
        left.append(brand_row)

        desc = Gtk.Label(label=entry.summary or entry.description)
        desc.add_css_class("body")
        desc.add_css_class("ns-dim")
        desc.set_xalign(0.0)
        desc.set_wrap(True)
        desc.set_max_width_chars(38)
        desc.set_lines(2)
        desc.set_ellipsize(Pango.EllipsizeMode.END)
        left.append(desc)

        cta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        cta_row.set_margin_top(6)
        cta_row.append(make_action_button(entry, self._on_action, large=True))
        details_btn = Gtk.Button(label=tr("action.details"))
        details_btn.add_css_class("ns-pill")
        details_btn.connect("clicked", lambda _b: self._on_open(entry))
        cta_row.append(details_btn)
        left.append(cta_row)

        for clickable in (eyebrow, brand_row, desc):
            gc = Gtk.GestureClick.new()
            gc.connect("released", lambda _g, _n, _x, _y, e=entry: self._on_open(e))
            clickable.add_controller(gc)
        hero.append(left)

        # Right side: rounded screenshot preview if available
        preview_url = self._hero_preview_urls.get(entry.id) or (
            entry.screenshots[0].thumb_url if entry.screenshots else ""
        )
        if preview_url:
            frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            frame.set_size_request(320, 180)
            frame.set_valign(Gtk.Align.CENTER)
            frame.set_halign(Gtk.Align.END)
            frame.set_overflow(Gtk.Overflow.HIDDEN)
            frame.add_css_class("ns-hero-preview")

            pic = Gtk.Picture()
            pic.set_size_request(320, 180)
            pic.set_can_shrink(True)
            pic.set_content_fit(Gtk.ContentFit.COVER)
            frame.append(pic)

            pic_click = Gtk.GestureClick.new()
            pic_click.connect("released", lambda _g, _n, _x, _y: self._on_open(entry))
            frame.add_controller(pic_click)

            def _on_tex(tex: object | None) -> None:
                if tex is not None:
                    pic.set_paintable(tex)  # type: ignore[arg-type]

            media.load_texture_async(preview_url, _on_tex)
            hero.append(frame)

        slot.append(hero)

        if len(self._hero_items) > 1:
            dots = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            dots.set_halign(Gtk.Align.CENTER)
            for idx in range(len(self._hero_items)):
                d = Gtk.Button()
                d.add_css_class("ns-hero-dot")
                if idx == self._hero_idx:
                    d.add_css_class("active")
                d.connect("clicked", lambda _b, i=idx: self._select_hero(i))
                dots.append(d)
            slot.append(dots)

    def _select_hero(self, idx: int) -> None:
        if 0 <= idx < len(self._hero_items):
            self._hero_idx = idx
            self._rebuild_hero_content()
