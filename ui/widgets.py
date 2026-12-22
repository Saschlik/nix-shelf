"""Reusable App Store / Play Store GTK4 widgets for Nix Shelf."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from nix_shelf import media
from nix_shelf.i18n import tr
from nix_shelf.models import AppEntry


def format_installs(count: int) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1_000:
        return f"{count // 1_000}k"
    return str(count) if count > 0 else "—"


def make_badge(text: str, style: str = "") -> Gtk.Label:
    lbl = Gtk.Label(label=text)
    lbl.add_css_class("ns-badge")
    if style:
        lbl.add_css_class(style)
    lbl.set_valign(Gtk.Align.CENTER)
    return lbl


def make_app_icon(entry: AppEntry, size: int = 56, size_class: str = "md") -> Gtk.Widget:
    """Crisp fixed-size squircle icon with async image loading and monogram fallback."""
    stack = Gtk.Stack()
    stack.set_size_request(size, size)
    stack.set_hexpand(False)
    stack.set_vexpand(False)
    stack.set_halign(Gtk.Align.CENTER)
    stack.set_valign(Gtk.Align.CENTER)
    stack.set_overflow(Gtk.Overflow.HIDDEN)
    stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
    stack.set_transition_duration(140)

    initials = (entry.name.strip()[:1] or "N").upper()
    fallback = Gtk.Label(label=initials)
    fallback.set_size_request(size, size)
    fallback.add_css_class("ns-icon-fallback")
    fallback.add_css_class(size_class)
    fallback.set_halign(Gtk.Align.CENTER)
    fallback.set_valign(Gtk.Align.CENTER)
    stack.add_named(fallback, "fallback")

    if entry.icon_name and not entry.icon_url:
        icon_img = Gtk.Image.new_from_icon_name(entry.icon_name)
        icon_img.set_pixel_size(size)
        stack.add_named(icon_img, "img")
        stack.set_visible_child_name("img")
        return stack

    if entry.icon_url:
        # Gtk.Image with pixel_size guarantees an exact square icon (never stretches layout)
        img = Gtk.Image()
        img.set_pixel_size(size)
        img.set_size_request(size, size)
        img.set_halign(Gtk.Align.CENTER)
        img.set_valign(Gtk.Align.CENTER)
        img.add_css_class("ns-icon-picture")
        if size_class == "lg":
            img.add_css_class("lg")
        stack.add_named(img, "img")

        def _on_tex(tex: object | None) -> None:
            if tex is not None:
                img.set_from_paintable(tex)  # type: ignore[arg-type]
                stack.set_visible_child_name("img")

        media.load_texture_async(entry.icon_url, _on_tex)

    return stack


def make_action_button(
    entry: AppEntry,
    on_action: Callable[[AppEntry, str], None],
    large: bool = False,
) -> Gtk.Button:
    """Primary App Store capsule action button (`Holen` / `Öffnen` / `Vorgemerkt`)."""
    if entry.installed_nix or entry.installed_profile or entry.installed_flatpak:
        label = tr("action.open")
        action = "open"
        css = "ns-action-installed"
    elif entry.declared_in_nix:
        label = tr("action.queued")
        action = "open_detail"
        css = "ns-action-soft"
    else:
        label = tr("action.get")
        action = "install"
        css = "ns-action-primary"

    btn = Gtk.Button(label=label)
    btn.add_css_class(css)
    if large:
        btn.add_css_class("lg")
    btn.set_valign(Gtk.Align.CENTER)
    btn.set_halign(Gtk.Align.END)
    btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
    btn.connect("clicked", lambda _b: on_action(entry, action))
    return btn


def make_chart_row(
    entry: AppEntry,
    rank: int | None,
    on_open: Callable[[AppEntry], None],
    on_action: Callable[[AppEntry, str], None],
) -> Gtk.Widget:
    """Compact App Store chart row: optional rank + icon + title/meta + action pill."""
    outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    outer.add_css_class("ns-chart-row")
    outer.set_hexpand(True)

    # Clickable area opens detail page without intercepting action pill clicks
    open_area = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    open_area.set_hexpand(True)
    open_area.set_valign(Gtk.Align.CENTER)
    open_area.set_cursor(Gdk.Cursor.new_from_name("pointer"))

    if rank is not None:
        rank_lbl = Gtk.Label(label=str(rank))
        rank_lbl.add_css_class("ns-rank")
        rank_lbl.set_xalign(0.5)
        rank_lbl.set_valign(Gtk.Align.CENTER)
        open_area.append(rank_lbl)

    open_area.append(make_app_icon(entry, size=50, size_class="sm"))

    meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    meta.set_valign(Gtk.Align.CENTER)
    meta.set_hexpand(True)

    title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
    title = Gtk.Label(label=entry.name)
    title.add_css_class("ns-app-title")
    title.set_xalign(0.0)
    title.set_ellipsize(Pango.EllipsizeMode.END)
    title.set_max_width_chars(18)
    title_row.append(title)

    if entry.is_verified:
        ver_icon = Gtk.Image.new_from_icon_name("emblem-ok-symbolic")
        ver_icon.set_pixel_size(13)
        ver_icon.set_tooltip_text(tr("detail.verified"))
        ver_icon.add_css_class("accent")
        title_row.append(ver_icon)

    meta.append(title_row)

    sub_text = entry.summary or entry.developer or entry.nix_attr or ""
    sub = Gtk.Label(label=sub_text)
    sub.add_css_class("caption")
    sub.add_css_class("ns-dim")
    sub.set_xalign(0.0)
    sub.set_ellipsize(Pango.EllipsizeMode.END)
    sub.set_max_width_chars(24)
    meta.append(sub)

    badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    if entry.nix_attr:
        badges.append(make_badge(tr("badge.nix"), "accent"))
    elif entry.flatpak_id:
        badges.append(make_badge(tr("badge.flatpak")))
    if entry.is_free_license and entry.license:
        badges.append(make_badge(tr("badge.foss"), "foss"))
    meta.append(badges)

    open_area.append(meta)

    click = Gtk.GestureClick.new()
    click.connect("released", lambda _g, _n, _x, _y: on_open(entry))
    open_area.add_controller(click)

    outer.append(open_area)
    outer.append(make_action_button(entry, on_action))
    return outer


def smooth_scroll_x(scroller: Gtk.ScrolledWindow, delta: float, duration_ms: int = 240) -> None:
    """Smooth ease-out-cubic horizontal scroll for carousel arrow buttons."""
    hadj = scroller.get_hadjustment()
    if hadj is None:
        return
    start = hadj.get_value()
    max_val = max(0.0, hadj.get_upper() - hadj.get_page_size())
    target = max(0.0, min(max_val, start + delta))
    if abs(target - start) < 1.0:
        return

    import time

    t0 = time.monotonic()
    dur = max(0.05, duration_ms / 1000.0)
    old_id = getattr(scroller, "_ns_anim_id", None)
    if old_id:
        try:
            GLib.source_remove(old_id)
        except Exception:
            pass

    def _step() -> bool:
        elapsed = time.monotonic() - t0
        p = min(1.0, elapsed / dur)
        eased = 1.0 - (1.0 - p) ** 3
        hadj.set_value(start + (target - start) * eased)
        if p >= 1.0:
            setattr(scroller, "_ns_anim_id", None)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    setattr(scroller, "_ns_anim_id", GLib.timeout_add(16, _step))


def attach_horizontal_drag_scroll(scroller: Gtk.ScrolledWindow) -> None:
    """Allow dragging horizontally with a normal mouse (no Shift+Scroll required)."""
    drag = Gtk.GestureDrag.new()
    drag.set_button(1)
    drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    state = {"start_val": 0.0, "dragging": False}

    def _begin(_g: Gtk.GestureDrag, _x: float, _y: float) -> None:
        hadj = scroller.get_hadjustment()
        state["start_val"] = hadj.get_value() if hadj is not None else 0.0
        state["dragging"] = False

    def _update(_g: Gtk.GestureDrag, ox: float, oy: float) -> None:
        if not state["dragging"]:
            # Only claim the gesture for clearly horizontal drags so vertical scroll & clicks stay intact
            if abs(ox) > 10.0 and abs(ox) > abs(oy) * 1.25:
                state["dragging"] = True
            else:
                return
        hadj = scroller.get_hadjustment()
        if hadj is not None:
            max_val = max(0.0, hadj.get_upper() - hadj.get_page_size())
            hadj.set_value(max(0.0, min(max_val, state["start_val"] - ox)))

    def _end(_g: Gtk.GestureDrag, _ox: float, _oy: float) -> None:
        if state["dragging"]:
            # Suppress child release/click right after a real drag pan
            setattr(scroller, "_ns_just_dragged", True)
            GLib.timeout_add(60, lambda: (setattr(scroller, "_ns_just_dragged", False), False)[1])
        state["dragging"] = False

    drag.connect("drag-begin", _begin)
    drag.connect("drag-update", _update)
    drag.connect("drag-end", _end)
    scroller.add_controller(drag)


def make_carousel_nav_buttons(scroller: Gtk.ScrolledWindow, step: float = 540.0) -> tuple[Gtk.Button, Gtk.Button]:
    """Create crisp prev/next buttons that auto-dim at scroll bounds."""
    b_prev = Gtk.Button(label="‹")
    b_prev.add_css_class("ns-carousel-btn")
    b_prev.set_valign(Gtk.Align.CENTER)
    b_prev.set_cursor(Gdk.Cursor.new_from_name("pointer"))
    b_prev.connect("clicked", lambda _b: smooth_scroll_x(scroller, -step))

    b_next = Gtk.Button(label="›")
    b_next.add_css_class("ns-carousel-btn")
    b_next.set_valign(Gtk.Align.CENTER)
    b_next.set_cursor(Gdk.Cursor.new_from_name("pointer"))
    b_next.connect("clicked", lambda _b: smooth_scroll_x(scroller, step))

    def _sync(*_args: object) -> None:
        hadj = scroller.get_hadjustment()
        if hadj is None:
            return
        val = hadj.get_value()
        max_val = max(0.0, hadj.get_upper() - hadj.get_page_size())
        b_prev.set_sensitive(val > 1.0)
        b_next.set_sensitive(val < max_val - 1.0)

    hadj = scroller.get_hadjustment()
    if hadj is not None:
        hadj.connect("value-changed", _sync)
        hadj.connect("changed", _sync)
    GLib.idle_add(lambda: (_sync(), False)[1])
    return b_prev, b_next


def make_app_tile(
    entry: AppEntry,
    on_open: Callable[[AppEntry], None],
    on_action: Callable[[AppEntry, str], None],
    card_width: int = 268,
) -> Gtk.Widget:
    """Horizontal carousel / grid card modeled after Apple App Store & Google Play."""
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    card.add_css_class("ns-card")
    card.set_size_request(card_width, 192)
    card.set_valign(Gtk.Align.FILL)
    card.set_cursor(Gdk.Cursor.new_from_name("pointer"))

    def _open_if_not_dragged() -> None:
        p: Gtk.Widget | None = card
        while p is not None:
            if getattr(p, "_ns_just_dragged", False):
                return
            p = p.get_parent()
        on_open(entry)

    top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    top.append(make_app_icon(entry, size=56, size_class="md"))

    tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    tbox.set_hexpand(True)
    tbox.set_valign(Gtk.Align.CENTER)

    name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    name = Gtk.Label(label=entry.name)
    name.add_css_class("ns-app-title")
    name.set_xalign(0.0)
    name.set_ellipsize(Pango.EllipsizeMode.END)
    name_row.append(name)
    if entry.is_verified:
        v = Gtk.Image.new_from_icon_name("emblem-ok-symbolic")
        v.set_pixel_size(13)
        v.add_css_class("accent")
        name_row.append(v)
    tbox.append(name_row)

    dev = Gtk.Label(label=entry.developer or entry.nix_attr or tr("badge.nix"))
    dev.add_css_class("caption")
    dev.add_css_class("ns-dim")
    dev.set_xalign(0.0)
    dev.set_ellipsize(Pango.EllipsizeMode.END)
    tbox.append(dev)
    top.append(tbox)

    top_click = Gtk.GestureClick.new()
    top_click.connect("released", lambda _g, _n, _x, _y: _open_if_not_dragged())
    top.add_controller(top_click)
    card.append(top)

    summary = Gtk.Label(label=entry.summary or entry.description or entry.nix_attr)
    summary.add_css_class("body")
    summary.add_css_class("ns-dim")
    summary.set_xalign(0.0)
    summary.set_yalign(0.0)
    summary.set_wrap(True)
    summary.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    summary.set_lines(2)
    summary.set_ellipsize(Pango.EllipsizeMode.END)
    summary.set_vexpand(True)
    summary.set_margin_bottom(4)
    sum_click = Gtk.GestureClick.new()
    sum_click.connect("released", lambda _g, _n, _x, _y: _open_if_not_dragged())
    summary.add_controller(sum_click)
    card.append(summary)

    bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    badges.set_hexpand(True)
    badges.set_valign(Gtk.Align.CENTER)
    if entry.nix_attr:
        badges.append(make_badge(tr("badge.nix"), "accent"))
    elif entry.flatpak_id:
        badges.append(make_badge(tr("badge.flatpak")))
    if entry.is_free_license and entry.license:
        badges.append(make_badge(tr("badge.foss"), "foss"))
    bottom.append(badges)
    bottom.append(make_action_button(entry, on_action))
    card.append(bottom)

    return card


def make_horizontal_shelf(
    title: str,
    entries: list[AppEntry],
    on_open: Callable[[AppEntry], None],
    on_action: Callable[[AppEntry, str], None],
    on_see_all: Callable[[], None] | None = None,
) -> Gtk.Widget:
    """Section header + smooth horizontal scrollable row with mouse-drag & arrow controls."""
    wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

    head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    lbl = Gtk.Label(label=title)
    lbl.add_css_class("ns-section-title")
    lbl.set_xalign(0.0)
    lbl.set_hexpand(True)
    head.append(lbl)

    scroller = Gtk.ScrolledWindow()
    scroller.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
    scroller.set_propagate_natural_height(True)
    scroller.set_hexpand(True)
    attach_horizontal_drag_scroll(scroller)

    if len(entries) > 2:
        b_prev, b_next = make_carousel_nav_buttons(scroller, step=564.0)
        head.append(b_prev)
        head.append(b_next)

    if on_see_all is not None:
        more = Gtk.Button(label=tr("discover.see_all"))
        more.add_css_class("ns-pill")
        more.set_valign(Gtk.Align.CENTER)
        more.connect("clicked", lambda _b: on_see_all())
        head.append(more)

    wrap.append(head)

    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
    row.set_margin_top(2)
    row.set_margin_bottom(6)
    row.set_margin_start(2)
    row.set_margin_end(2)
    for entry in entries:
        row.append(make_app_tile(entry, on_open, on_action))
    scroller.set_child(row)
    wrap.append(scroller)
    return wrap


def make_empty_state(icon_name: str, title: str, description: str) -> Gtk.Widget:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    box.add_css_class("ns-empty-wrap")
    box.set_halign(Gtk.Align.CENTER)
    box.set_valign(Gtk.Align.CENTER)

    icon = Gtk.Image.new_from_icon_name(icon_name)
    icon.set_pixel_size(48)
    icon.add_css_class("ns-dim")
    box.append(icon)

    t = Gtk.Label(label=title)
    t.add_css_class("ns-headline")
    box.append(t)

    d = Gtk.Label(label=description)
    d.add_css_class("body")
    d.add_css_class("ns-dim")
    d.set_wrap(True)
    d.set_max_width_chars(48)
    d.set_justify(Gtk.Justification.CENTER)
    box.append(d)
    return box
