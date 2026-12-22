"""Full Apple App Store product detail page with screenshot gallery & lightbox."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
from gi.repository import Adw, Gdk, Gtk, Pango

from nix_shelf import media
from nix_shelf.i18n import tr
from nix_shelf.models import AppEntry, BackendMode, Screenshot
from ui import tokens as T
from ui.widgets import (
    attach_horizontal_drag_scroll,
    format_installs,
    make_app_icon,
    make_badge,
    make_carousel_nav_buttons,
)


class AppDetailPage(Adw.NavigationPage):
    def __init__(
        self,
        entry: AppEntry,
        default_backend: BackendMode,
        flatpak_enabled: bool,
        allow_unfree: bool,
        on_install: Callable[[AppEntry, BackendMode], None],
        on_remove: Callable[[AppEntry, BackendMode], None],
        on_try_run: Callable[[AppEntry], None],
        on_try_shell: Callable[[AppEntry], None],
        on_launch: Callable[[AppEntry], None],
        on_copy: Callable[[str], None],
    ) -> None:
        super().__init__(title=entry.name)
        self.entry = entry
        self._on_install = on_install
        self._on_remove = on_remove
        self._on_try_run = on_try_run
        self._on_try_shell = on_try_shell
        self._on_launch = on_launch
        self._on_copy = on_copy
        self._flatpak_enabled = flatpak_enabled
        self._allow_unfree = allow_unfree
        self._snippet_mode = "system"

        # Choose sensible initial backend for this app
        if default_backend == "flatpak" and entry.flatpak_id and flatpak_enabled:
            self._selected_backend: BackendMode = "flatpak"
        elif entry.nix_attr:
            self._selected_backend = "nix_profile" if default_backend == "nix_profile" else "declarative"
        elif entry.flatpak_id and flatpak_enabled:
            self._selected_backend = "flatpak"
        else:
            self._selected_backend = "declarative"

        toolbar = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.add_css_class("flat")
        hb.set_show_title(False)
        toolbar.add_top_bar(hb)

        self._scroller = Gtk.ScrolledWindow()
        self._scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroller.set_vexpand(True)

        self._root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=T.SPACE["xl"])
        self._root.set_margin_top(T.SPACE["md"])
        self._root.set_margin_bottom(88)
        self._root.set_margin_start(T.SPACE["xl"])
        self._root.set_margin_end(T.SPACE["xl"])

        clamp = Adw.Clamp()
        clamp.set_maximum_size(980)
        clamp.set_tightening_threshold(760)
        clamp.set_child(self._root)
        self._scroller.set_child(clamp)
        toolbar.set_content(self._scroller)
        self.set_child(toolbar)

        # In-place widget references so toggling install/snippet options never jumps scroll
        self._actions_box: Gtk.Widget | None = None
        self._backend_btns: dict[BackendMode, Gtk.Button] = {}
        self._snippet_btns: dict[str, Gtk.Button] = {}
        self._snippet_code_lbl: Gtk.Label | None = None
        self._current_snippet: str = ""

        self.refresh()

    def _clear(self) -> None:
        child = self._root.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._root.remove(child)
            child = nxt

    def _set_backend(self, mode: BackendMode) -> None:
        if mode == self._selected_backend:
            return
        self._selected_backend = mode
        for key, btn in self._backend_btns.items():
            if key == mode:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")
        self._rebuild_actions()

    def _set_snippet_mode(self, mode: str) -> None:
        if mode == self._snippet_mode:
            return
        self._snippet_mode = mode
        for key, btn in self._snippet_btns.items():
            if key == mode:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")
        self._update_snippet_text()

    def _snippet_for(self, mode: str) -> str:
        attr = self.entry.nix_attr
        flag = " --impure" if self._allow_unfree else ""
        prefix = "NIXPKGS_ALLOW_UNFREE=1 " if self._allow_unfree else ""
        snippets = {
            "system": f"environment.systemPackages = with pkgs; [ {attr} ];",
            "home": f"home.packages = with pkgs; [ {attr} ];",
            "run": f"{prefix}nix run{flag} nixpkgs#{attr}",
            "shell": f"{prefix}nix shell{flag} nixpkgs#{attr}",
        }
        return snippets.get(mode, snippets["system"])

    def _update_snippet_text(self) -> None:
        self._current_snippet = self._snippet_for(self._snippet_mode)
        if self._snippet_code_lbl is not None:
            self._snippet_code_lbl.set_text(self._current_snippet)

    def _rebuild_actions(self) -> None:
        if self._actions_box is None:
            return
        box = self._actions_box
        # Support both Adw.WrapBox (remove_all) and Gtk.Box
        if hasattr(box, "remove_all"):
            box.remove_all()  # type: ignore[attr-defined]
        else:
            child = box.get_first_child()
            while child is not None:
                nxt = child.get_next_sibling()
                box.remove(child)  # type: ignore[attr-defined]
                child = nxt

        e = self.entry
        is_installed_selected = (
            (self._selected_backend == "declarative" and e.declared_in_nix)
            or (self._selected_backend == "nix_profile" and e.installed_profile)
            or (self._selected_backend == "flatpak" and e.installed_flatpak)
        )
        can_launch = e.installed_nix or e.installed_profile or e.installed_flatpak
        unfree_blocked = not e.is_free_license and not self._allow_unfree

        def _add(w: Gtk.Widget) -> None:
            box.append(w)  # type: ignore[attr-defined]

        if can_launch:
            open_btn = Gtk.Button(label=tr("action.open"))
            open_btn.add_css_class("ns-action-primary")
            open_btn.add_css_class("lg")
            open_btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            open_btn.connect("clicked", lambda _b: self._on_launch(e))
            _add(open_btn)

        if is_installed_selected:
            rm_btn = Gtk.Button(label=tr("action.remove"))
            rm_btn.add_css_class("ns-action-danger")
            rm_btn.add_css_class("lg")
            rm_btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            rm_btn.connect("clicked", lambda _b: self._on_remove(e, self._selected_backend))
            _add(rm_btn)
        else:
            can_install = (self._selected_backend == "flatpak" and bool(e.flatpak_id)) or bool(e.nix_attr)
            if can_install:
                ins_btn = Gtk.Button(label=tr("action.install"))
                ins_btn.add_css_class("ns-action-primary" if not can_launch else "ns-action-soft")
                ins_btn.add_css_class("lg")
                ins_btn.set_sensitive(not (unfree_blocked and self._selected_backend != "flatpak"))
                ins_btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
                ins_btn.connect("clicked", lambda _b: self._on_install(e, self._selected_backend))
                _add(ins_btn)

        if e.nix_attr:
            try_btn = Gtk.Button(label=tr("action.try"))
            try_btn.add_css_class("ns-action-soft")
            try_btn.add_css_class("lg")
            try_btn.set_sensitive(not unfree_blocked)
            try_btn.set_tooltip_text(tr("detail.try_hint"))
            try_btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            try_btn.connect("clicked", lambda _b: self._on_try_run(e))
            _add(try_btn)

            sh_btn = Gtk.Button(label=tr("action.try_shell"))
            sh_btn.add_css_class("ns-pill")
            sh_btn.set_sensitive(not unfree_blocked)
            sh_btn.set_tooltip_text(tr("detail.try_shell_hint"))
            sh_btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            sh_btn.connect("clicked", lambda _b: self._on_try_shell(e))
            _add(sh_btn)

    def refresh(self) -> None:
        vadj = self._scroller.get_vadjustment()
        saved_scroll = vadj.get_value() if vadj is not None else 0.0
        self._clear()
        self._backend_btns = {}
        self._snippet_btns = {}
        self._snippet_code_lbl = None
        e = self.entry

        # ── Header Hero Row ──────────────────────────────────────────────
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=22)
        header.append(make_app_icon(e, size=104, size_class="lg"))

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        info.set_hexpand(True)
        info.set_valign(Gtk.Align.CENTER)

        title = Gtk.Label(label=e.name)
        title.add_css_class("ns-detail-title")
        title.set_xalign(0.0)
        title.set_wrap(True)
        info.append(title)

        dev_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        if e.developer:
            dev = Gtk.Label(label=e.developer)
            dev.add_css_class("caption-heading")
            dev.add_css_class("ns-dim")
            dev_row.append(dev)
        if e.is_verified:
            dev_row.append(make_badge(f"✓ {tr('detail.verified')}", "accent"))
        if e.license:
            dev_row.append(make_badge(tr("detail.foss") if e.is_free_license else tr("detail.proprietary"), "foss" if e.is_free_license else "warn"))
        info.append(dev_row)

        if e.summary:
            sm = Gtk.Label(label=e.summary)
            sm.add_css_class("body")
            sm.add_css_class("ns-dim")
            sm.set_xalign(0.0)
            sm.set_wrap(True)
            info.append(sm)

        # Action Pills Row (wraps cleanly on narrow windows)
        if hasattr(Adw, "WrapBox"):
            actions: Gtk.Widget = Adw.WrapBox(child_spacing=10, line_spacing=8)
        else:
            actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions.set_margin_top(8)
        self._actions_box = actions
        self._rebuild_actions()

        info.append(actions)
        header.append(info)
        self._root.append(header)

        # ── Source Selector Segmented Pill ───────────────────────────────
        available_modes: list[tuple[BackendMode, str]] = []
        if e.nix_attr:
            available_modes.append(("declarative", tr("detail.backend.nix")))
            available_modes.append(("nix_profile", tr("detail.backend.profile")))
        if e.flatpak_id and self._flatpak_enabled:
            available_modes.append(("flatpak", tr("detail.backend.flatpak")))

        if len(available_modes) > 1:
            picker_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            p_lbl = Gtk.Label(label=tr("detail.source_picker"))
            p_lbl.add_css_class("caption-heading")
            p_lbl.add_css_class("ns-dim")
            picker_row.append(p_lbl)

            seg = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            seg.add_css_class("ns-segmented")
            for mode, mlabel in available_modes:
                sb = Gtk.Button(label=mlabel)
                sb.add_css_class("ns-seg-btn")
                if mode == self._selected_backend:
                    sb.add_css_class("active")
                sb.set_cursor(Gdk.Cursor.new_from_name("pointer"))
                sb.connect("clicked", lambda _b, m=mode: self._set_backend(m))
                self._backend_btns[mode] = sb
                seg.append(sb)
            picker_row.append(seg)
            self._root.append(picker_row)

        # Notice if proprietary package is blocked by current preference
        if not e.is_free_license and not self._allow_unfree:
            ub = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            ub.add_css_class("ns-banner")
            ub.append(Gtk.Image.new_from_icon_name("security-high-symbolic"))
            ul = Gtk.Label(label=tr("detail.unfree_blocked"))
            ul.add_css_class("caption")
            ul.set_wrap(True)
            ub.append(ul)
            self._root.append(ub)

        # Notice if missing one source
        if not e.nix_attr and e.flatpak_id:
            nb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            nb.add_css_class("ns-banner")
            nb.append(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
            nl = Gtk.Label(label=tr("detail.unverified_nix"))
            nl.add_css_class("caption")
            nb.append(nl)
            self._root.append(nb)

        # ── Metadata Strip (Apple App Store Style) ───────────────────────
        strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        strip.add_css_class("ns-meta-strip")
        strip.set_homogeneous(True)

        metas = [
            (tr("detail.version"), e.version or "—"),
            (tr("detail.license"), e.license or (tr("detail.foss") if e.is_free_license else "—")),
            (tr("detail.category"), e.categories[0] if e.categories else "—"),
            (tr("detail.monthly_installs"), format_installs(e.installs_last_month)),
        ]
        for k_lbl, val in metas:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col.set_halign(Gtk.Align.CENTER)
            kl = Gtk.Label(label=k_lbl)
            kl.add_css_class("ns-eyebrow")
            vl = Gtk.Label(label=val)
            vl.add_css_class("ns-app-title")
            vl.add_css_class("ns-tnum")
            vl.set_ellipsize(Pango.EllipsizeMode.END)
            vl.set_max_width_chars(18)
            col.append(kl)
            col.append(vl)
            strip.append(col)
        self._root.append(strip)

        # ── Screenshot Carousel ──────────────────────────────────────────
        if e.screenshots:
            sw = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            sh_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            sh = Gtk.Label(label=tr("detail.screenshots"))
            sh.add_css_class("ns-section-title")
            sh.set_xalign(0.0)
            sh.set_hexpand(True)
            sh_head.append(sh)

            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
            scroller.set_propagate_natural_height(True)
            attach_horizontal_drag_scroll(scroller)
            srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            srow.set_margin_top(2)
            srow.set_margin_bottom(6)
            for idx, shot in enumerate(e.screenshots):
                srow.append(self._make_screenshot_card(shot, idx))
            scroller.set_child(srow)

            if len(e.screenshots) > 1:
                b_prev, b_next = make_carousel_nav_buttons(scroller, step=434.0)
                sh_head.append(b_prev)
                sh_head.append(b_next)

            sw.append(sh_head)
            sw.append(scroller)
            self._root.append(sw)

        # ── Description ──────────────────────────────────────────────────
        desc_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        desc_panel.add_css_class("ns-surface-panel")
        dh = Gtk.Label(label=tr("detail.description"))
        dh.add_css_class("ns-section-title")
        dh.set_xalign(0.0)
        desc_panel.append(dh)

        dtext = Gtk.Label(label=e.description or e.summary or tr("detail.no_desc"))
        dtext.add_css_class("body")
        dtext.set_xalign(0.0)
        dtext.set_wrap(True)
        dtext.set_selectable(True)
        desc_panel.append(dtext)
        self._root.append(desc_panel)

        # ── What's New (Latest Release Note) ─────────────────────────────
        if e.releases:
            rel = e.releases[0]
            rel_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            rel_panel.add_css_class("ns-surface-panel")
            rh_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            rh = Gtk.Label(label=tr("detail.whats_new"))
            rh.add_css_class("ns-section-title")
            rh.set_hexpand(True)
            rh.set_xalign(0.0)
            rh_row.append(rh)
            rv = Gtk.Label(label=f"v{rel.version}" + (f" · {rel.date_iso}" if rel.date_iso else ""))
            rv.add_css_class("caption-heading")
            rv.add_css_class("ns-dim")
            rv.add_css_class("ns-tnum")
            rh_row.append(rv)
            rel_panel.append(rh_row)

            if rel.summary:
                rt = Gtk.Label(label=rel.summary[:700])
                rt.add_css_class("body")
                rt.add_css_class("ns-dim")
                rt.set_xalign(0.0)
                rt.set_wrap(True)
                rel_panel.append(rt)
            self._root.append(rel_panel)

        # ── Nix Commands & Declaration Snippet Card (In-Place Toggle) ────
        if e.nix_attr:
            nix_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            nix_panel.add_css_class("ns-surface-panel")
            nh_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            nh = Gtk.Label(label=tr("detail.nix_snippet"))
            nh.add_css_class("ns-section-title")
            nh.set_hexpand(True)
            nh.set_xalign(0.0)
            nh_row.append(nh)

            self._current_snippet = self._snippet_for(self._snippet_mode)
            copy_btn = Gtk.Button(label=tr("action.copy"))
            copy_btn.add_css_class("ns-pill")
            copy_btn.set_valign(Gtk.Align.CENTER)
            copy_btn.connect("clicked", lambda _b: self._on_copy(self._current_snippet))
            nh_row.append(copy_btn)
            nix_panel.append(nh_row)

            seg = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            seg.add_css_class("ns-segmented")
            seg.set_halign(Gtk.Align.START)
            for smode, skey in (
                ("system", "detail.snippet.system"),
                ("home", "detail.snippet.home"),
                ("run", "detail.snippet.run"),
                ("shell", "detail.snippet.shell"),
            ):
                sb = Gtk.Button(label=tr(skey))
                sb.add_css_class("ns-seg-btn")
                if smode == self._snippet_mode:
                    sb.add_css_class("active")
                sb.set_cursor(Gdk.Cursor.new_from_name("pointer"))
                sb.connect("clicked", lambda _b, m=smode: self._set_snippet_mode(m))
                self._snippet_btns[smode] = sb
                seg.append(sb)
            nix_panel.append(seg)

            code = Gtk.Label(label=self._current_snippet)
            code.add_css_class("ns-code-box")
            code.set_xalign(0.0)
            code.set_wrap(True)
            code.set_selectable(True)
            self._snippet_code_lbl = code
            nix_panel.append(code)
            self._root.append(nix_panel)

        # Preserve scroll offset across full refreshes (e.g. after async metadata enrichment)
        if saved_scroll > 0.0:
            from gi.repository import GLib

            def _restore_scroll() -> bool:
                adj = self._scroller.get_vadjustment()
                if adj is not None:
                    max_val = max(0.0, adj.get_upper() - adj.get_page_size())
                    adj.set_value(min(saved_scroll, max_val))
                return GLib.SOURCE_REMOVE

            GLib.idle_add(_restore_scroll)

    def _make_screenshot_card(self, shot: Screenshot, idx: int) -> Gtk.Widget:
        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.add_css_class("ns-screenshot-card")
        frame.set_size_request(420, 236)
        frame.set_overflow(Gtk.Overflow.HIDDEN)
        frame.set_cursor(Gdk.Cursor.new_from_name("pointer"))

        pic = Gtk.Picture()
        pic.set_size_request(420, 236)
        pic.set_can_shrink(True)
        pic.set_content_fit(Gtk.ContentFit.COVER)
        frame.append(pic)

        def _on_tex(tex: object | None) -> None:
            if tex is not None:
                pic.set_paintable(tex)  # type: ignore[arg-type]

        media.load_texture_async(shot.thumb_url, _on_tex)

        def _on_shot_release(_g: Gtk.GestureClick, _n: int, _x: float, _y: float, i: int = idx) -> None:
            p: Gtk.Widget | None = frame
            while p is not None:
                if getattr(p, "_ns_just_dragged", False):
                    return
                p = p.get_parent()
            self._open_lightbox(i)

        click = Gtk.GestureClick.new()
        click.connect("released", _on_shot_release)
        frame.add_controller(click)
        return frame

    def _open_lightbox(self, idx: int) -> None:
        shots = self.entry.screenshots
        if not shots:
            return
        cur = [idx]
        dlg = Adw.Dialog()
        dlg.set_content_width(980)
        dlg.set_content_height(640)

        view = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.add_css_class("flat")
        view.add_top_bar(hb)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_start(16)
        body.set_margin_end(16)
        body.set_margin_bottom(16)

        pic = Gtk.Picture()
        pic.set_vexpand(True)
        pic.set_hexpand(True)
        pic.set_can_shrink(True)
        pic.set_content_fit(Gtk.ContentFit.CONTAIN)
        body.append(pic)

        cap = Gtk.Label()
        cap.add_css_class("caption")
        cap.add_css_class("ns-dim")
        body.append(cap)

        def _load() -> None:
            s = shots[cur[0]]
            cap.set_text(s.caption or f"{cur[0] + 1} / {len(shots)}")
            media.load_texture_async(s.full_url or s.thumb_url, lambda tex: pic.set_paintable(tex) if tex else None)  # type: ignore[arg-type]

        if len(shots) > 1:
            nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            nav.set_halign(Gtk.Align.CENTER)
            prev_b = Gtk.Button(label="‹")
            prev_b.add_css_class("ns-pill")
            next_b = Gtk.Button(label="›")
            next_b.add_css_class("ns-pill")
            prev_b.connect("clicked", lambda _b: (cur.__setitem__(0, (cur[0] - 1) % len(shots)), _load()))
            next_b.connect("clicked", lambda _b: (cur.__setitem__(0, (cur[0] + 1) % len(shots)), _load()))
            nav.append(prev_b)
            nav.append(next_b)
            body.append(nav)

        view.set_content(body)
        dlg.set_child(view)
        _load()
        dlg.present(self)
