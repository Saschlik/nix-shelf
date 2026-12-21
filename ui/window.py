"""Main Nix Shelf window — navigation, floating pending bar, async workers & backend wiring."""

from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Adw, Gdk, GLib, Gtk

from nix_shelf import APP_NAME, backends, flathub, nix_catalog
from nix_shelf.config import resolve_active_target
from nix_shelf.i18n import tr
from nix_shelf.models import AppEntry, BackendMode, InstalledPackage, NixTarget, StoreConfig
from ui import tokens as T
from ui.pages.categories import CategoriesPage
from ui.pages.detail import AppDetailPage
from ui.pages.discover import DiscoverPage
from ui.pages.installed import InstalledPage
from ui.pages.preferences import StorePreferencesDialog
from ui.pages.search import SearchPage


class NixShelfWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, cfg: StoreConfig) -> None:
        super().__init__(application=app, title=APP_NAME)
        self._cfg = cfg
        self._target: NixTarget | None = resolve_active_target(cfg)
        self._pending_diffs: list[str] = []
        self._pending_count = 0

        self._declared_pkgs: set[str] = set()
        self._profile_pkgs: set[str] = set()
        self._flatpak_ids: set[str] = set()
        self._decl_list: list[InstalledPackage] = []
        self._prof_list: list[InstalledPackage] = []
        self._nix_env_list: list[InstalledPackage] = []
        self._flat_list: list[InstalledPackage] = []

        self._active_detail: AppDetailPage | None = None
        self._last_discover_data: dict[str, list[AppEntry]] = {}
        self._last_discover_offline = False

        self.add_css_class("nix-shelf-window")
        self.set_default_size(*T.WINDOW_DEFAULT)
        self.set_size_request(*T.WINDOW_MIN)

        # Navigation view lets detail pages push/pop seamlessly like Apple App Store
        self._nav_view = Adw.NavigationView()
        self._nav_view.connect("popped", lambda _nv, _pg: setattr(self, "_active_detail", None))

        root_page = Adw.NavigationPage(title=APP_NAME)
        root_overlay = Gtk.Overlay()
        toolbar = Adw.ToolbarView()

        # ── Top Header Bar ───────────────────────────────────────────────
        hb = Adw.HeaderBar()
        hb.add_css_class("flat")
        hb.add_css_class("store-header")

        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        brand.set_valign(Gtk.Align.CENTER)
        b_ico = Gtk.Image.new_from_icon_name("io.github.saschlik.NixShelf")
        b_ico.set_pixel_size(24)
        brand.append(b_ico)
        b_lbl = Gtk.Label(label=tr("app.title"))
        b_lbl.add_css_class("ns-brand-title")
        brand.append(b_lbl)
        hb.pack_start(brand)

        # Center Pill Switcher
        switcher = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        switcher.add_css_class("nav-capsule")
        self._nav_btns: dict[str, Gtk.Button] = {}
        for tab_id, tab_key in (
            ("discover", "nav.discover"),
            ("categories", "nav.categories"),
            ("search", "nav.search"),
            ("installed", "nav.installed"),
        ):
            btn = Gtk.Button(label=tr(tab_key))
            btn.add_css_class("nav-pill")
            btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
            btn.connect("clicked", lambda _b, t=tab_id: self.select_tab(t))
            self._nav_btns[tab_id] = btn
            switcher.append(btn)
        hb.set_title_widget(switcher)

        # Right Utility Buttons (Quick Search + Preferences)
        prefs_btn = Gtk.Button()
        prefs_btn.add_css_class("ns-icon-btn")
        prefs_btn.set_icon_name("emblem-system-symbolic")
        prefs_btn.set_tooltip_text(tr("prefs.title"))
        prefs_btn.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        prefs_btn.connect("clicked", lambda _b: self._open_preferences())
        hb.pack_end(prefs_btn)

        quick_search = Gtk.Button()
        quick_search.add_css_class("ns-icon-btn")
        quick_search.set_icon_name("system-search-symbolic")
        quick_search.set_tooltip_text(tr("nav.search"))
        quick_search.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        quick_search.connect("clicked", lambda _b: (self.select_tab("search"), self._search_page.focus_input()))
        hb.pack_end(quick_search)

        toolbar.add_top_bar(hb)

        # ── Main Tab Stack ───────────────────────────────────────────────
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_transition_duration(150)

        self._discover_page = DiscoverPage(
            on_open_app=self._open_detail,
            on_action=self._handle_quick_action,
            on_open_category=self._jump_to_category,
        )
        self._categories_page = CategoriesPage(
            on_fetch_category=self._load_category,
            on_open_app=self._open_detail,
            on_action=self._handle_quick_action,
        )
        self._search_page = SearchPage(
            on_search=self._run_search,
            on_open_app=self._open_detail,
            on_action=self._handle_quick_action,
        )
        self._installed_page = InstalledPage(
            on_remove_pkg=self._handle_remove_installed,
            on_open_pkg=self._open_installed_detail,
            on_promote_pkg=self._handle_promote_installed,
            on_refresh_index=self._trigger_index_build,
            on_review_pending=self._open_pending_dialog,
            on_open_prefs=self._open_preferences,
        )

        self._stack.add_named(self._discover_page, "discover")
        self._stack.add_named(self._categories_page, "categories")
        self._stack.add_named(self._search_page, "search")
        self._stack.add_named(self._installed_page, "installed")
        toolbar.set_content(self._stack)

        root_overlay.set_child(toolbar)

        # ── Floating Pending Declarative Changes Pill ────────────────────
        self._pending_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self._pending_bar.add_css_class("ns-pending-bar")
        self._pending_bar.set_halign(Gtk.Align.CENTER)
        self._pending_bar.set_valign(Gtk.Align.END)
        self._pending_bar.set_margin_bottom(20)
        self._pending_lbl = Gtk.Label(label="")
        self._pending_lbl.add_css_class("ns-app-title")
        self._pending_bar.append(self._pending_lbl)
        review_btn = Gtk.Button(label=tr("pending.preview"))
        review_btn.add_css_class("ns-action-primary")
        review_btn.connect("clicked", lambda _b: self._open_pending_dialog())
        self._pending_bar.append(review_btn)
        self._pending_bar.set_visible(False)
        root_overlay.add_overlay(self._pending_bar)

        root_page.set_child(root_overlay)
        self._nav_view.add(root_page)

        self._toasts = Adw.ToastOverlay()
        self._toasts.set_child(self._nav_view)
        self.set_content(self._toasts)

        # Ctrl+F shortcut to jump straight to Search
        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.select_tab("discover")
        self._refresh_installed_state(then=self._load_discover)
        # Warm local nixpkgs catalog index quietly in the background
        if not nix_catalog.has_local_index():
            self._trigger_index_build(silent=True)

    # ── Navigation & Shortcuts ───────────────────────────────────────────
    def _on_key_pressed(self, _ctrl: Gtk.EventControllerKey, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        if (state & Gdk.ModifierType.CONTROL_MASK) and keyval in (Gdk.KEY_f, Gdk.KEY_k):
            while self._nav_view.get_visible_page() != self._nav_view.get_navigation_stack().get_item(0):
                self._nav_view.pop()
            self.select_tab("search")
            self._search_page.focus_input()
            return True
        if keyval == Gdk.KEY_Escape and self._active_detail is not None:
            self._nav_view.pop()
            return True
        return False

    def select_tab(self, tab_id: str) -> None:
        if tab_id not in self._nav_btns:
            tab_id = "discover"
        self._stack.set_visible_child_name(tab_id)
        for key, btn in self._nav_btns.items():
            if key == tab_id:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")
        if tab_id == "installed":
            self._update_installed_view()

    def open_search(self, query: str) -> None:
        self.select_tab("search")
        self._search_page.run_query(query)

    def open_app_by_query(self, query: str) -> None:
        self.select_tab("search")
        self._search_page.run_query(query)

        def _worker() -> None:
            fh = flathub.search_flathub(query, per_page=5) if self._cfg.enable_flathub_metadata else []
            nx = nix_catalog.search_local_index(query, limit=5) or nix_catalog.search_nixpkgs_live(query, limit=5)
            merged = nix_catalog.merge_results(fh, nx, query)
            if merged:
                nix_catalog.apply_installed_state(merged, self._declared_pkgs, self._profile_pkgs, self._flatpak_ids)
                GLib.idle_add(lambda: (self._open_detail(merged[0]), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    def _jump_to_category(self, category_id: str) -> None:
        self.select_tab("categories")
        self._categories_page.open_category(category_id)

    def _toast(self, msg: str) -> None:
        self._toasts.add_toast(Adw.Toast.new(msg))

    # ── Installed State & Local Index ────────────────────────────────────
    def _refresh_installed_state(self, then: object = None) -> None:
        def _worker() -> None:
            self._target = resolve_active_target(self._cfg)
            decl = backends.list_declarative_packages(self._target)
            prof = backends.list_nix_profile_packages()
            nenv = backends.list_nix_env_packages()
            flat = backends.list_flatpak_packages() if self._cfg.enable_flatpak_backend else []

            def _apply() -> bool:
                self._decl_list = decl
                self._prof_list = prof
                self._nix_env_list = nenv
                self._flat_list = flat
                self._declared_pkgs = {p.nix_attr for p in decl if p.nix_attr}
                self._profile_pkgs = {p.nix_attr for p in prof + nenv if p.nix_attr}
                self._flatpak_ids = {p.flatpak_id for p in flat if p.flatpak_id}
                self._update_installed_view()
                if callable(then):
                    then()
                return GLib.SOURCE_REMOVE

            GLib.idle_add(_apply)

        threading.Thread(target=_worker, daemon=True).start()

    def _update_installed_view(self) -> None:
        count, _ts, building = nix_catalog.get_index_stats()
        self._search_page.set_index_building(building)
        self._installed_page.update_data(
            target=self._target,
            declarative=self._decl_list,
            profile=self._prof_list,
            nix_env=self._nix_env_list,
            flatpak=self._flat_list,
            pending_count=self._pending_count,
            index_count=count,
            index_building=building,
        )

    def _trigger_index_build(self, silent: bool = False) -> None:
        def _done(ok: bool, count: int, err: str) -> None:
            def _ui() -> bool:
                self._update_installed_view()
                if ok and self._last_discover_data:
                    self._rerender_discover()
                if not silent:
                    if ok:
                        self._toast(tr("installed.index_status_ready", count=count))
                    else:
                        self._toast(tr("toast.error", msg=err))
                return GLib.SOURCE_REMOVE

            GLib.idle_add(_ui)

        started = nix_catalog.build_local_index(on_done=_done, force=not silent)
        if started:
            self._update_installed_view()

    # ── Discover Loading ─────────────────────────────────────────────────
    def _filter_unfree(self, items: list[AppEntry]) -> list[AppEntry]:
        if self._cfg.show_unfree:
            return items
        return [e for e in items if e.is_free_license]

    def _load_discover(self) -> None:
        def _worker() -> None:
            offline = False
            if self._cfg.enable_flathub_metadata:
                pop = flathub.fetch_collection("popular", per_page=18)
                trd = flathub.fetch_collection("trending", per_page=16)
                upd = flathub.fetch_collection("recently-updated", per_page=16)
                cre = flathub.fetch_category("Graphics", per_page=16)
                dev = flathub.fetch_category("Development", per_page=16)
                if not pop and not trd:
                    offline = True
            else:
                pop = trd = upd = cre = dev = []
                offline = True

            if offline:
                seeds = nix_catalog.get_offline_seed_entries()
                pop = seeds
                trd = seeds[:10]
                cre = [s for s in seeds if "Graphics" in s.categories]
                dev = [s for s in seeds if "Development" in s.categories]

            for lst in (pop, trd, upd, cre, dev):
                for entry in lst:
                    nix_catalog.match_flathub_to_nix(entry)
                nix_catalog.apply_installed_state(lst, self._declared_pkgs, self._profile_pkgs, self._flatpak_ids)

            pop = self._filter_unfree(pop)
            trd = self._filter_unfree(trd)
            upd = self._filter_unfree(upd)
            cre = self._filter_unfree(cre)
            dev = self._filter_unfree(dev)

            def _ui() -> bool:
                self._last_discover_data = {
                    "popular": pop,
                    "trending": trd,
                    "updated": upd,
                    "creative": cre,
                    "dev": dev,
                }
                self._last_discover_offline = offline
                self._discover_page.populate(pop, trd, upd, cre, dev, offline=offline)
                # Lazily fetch HD screenshot preview for top 3 spotlight items
                if not offline and self._cfg.enable_flathub_metadata:
                    hero_ids = [e.flatpak_id for e in (cre[:1] + pop[:2]) if e.flatpak_id]
                    self._prefetch_hero_screenshots(hero_ids)
                return GLib.SOURCE_REMOVE

            GLib.idle_add(_ui)

        threading.Thread(target=_worker, daemon=True).start()

    def _prefetch_hero_screenshots(self, app_ids: list[str]) -> None:
        def _worker() -> None:
            for aid in app_ids:
                data = flathub.fetch_appstream(aid)
                if not data:
                    continue
                shots = data.get("screenshots") or []
                if not shots:
                    continue
                sizes = shots[0].get("sizes") or []
                valid = [s for s in sizes if isinstance(s, dict) and str(s.get("src", "")).startswith("https://")]
                if not valid:
                    continue
                valid.sort(key=lambda s: int(s.get("width") or 0))
                pick = next((s for s in valid if int(s.get("width") or 0) >= 624), valid[0])
                url = str(pick.get("src") or "")
                if url:
                    GLib.idle_add(lambda a=aid, u=url: (self._discover_page.set_hero_screenshot(a, u), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    def _rerender_discover(self) -> None:
        d = self._last_discover_data
        if not d:
            return
        for lst in d.values():
            nix_catalog.apply_installed_state(lst, self._declared_pkgs, self._profile_pkgs, self._flatpak_ids)
        self._discover_page.populate(
            d.get("popular", []),
            d.get("trending", []),
            d.get("updated", []),
            d.get("creative", []),
            d.get("dev", []),
            offline=self._last_discover_offline,
        )

    # ── Category & Search Workers ────────────────────────────────────────
    def _load_category(self, category_id: str) -> None:
        def _worker() -> None:
            entries = (
                flathub.fetch_category(category_id, per_page=30)
                if self._cfg.enable_flathub_metadata
                else [s for s in nix_catalog.get_offline_seed_entries() if category_id in s.categories]
            )
            for e in entries:
                nix_catalog.match_flathub_to_nix(e)
            nix_catalog.apply_installed_state(entries, self._declared_pkgs, self._profile_pkgs, self._flatpak_ids)
            entries = self._filter_unfree(entries)
            GLib.idle_add(lambda: (self._categories_page.set_category_results(category_id, entries), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    def _run_search(self, query: str) -> None:
        def _worker() -> None:
            fh_hits = flathub.search_flathub(query, per_page=24) if self._cfg.enable_flathub_metadata else []
            nx_hits = nix_catalog.search_local_index(query, limit=36)
            if not nx_hits:
                nx_hits = nix_catalog.search_nixpkgs_live(query, limit=24)
            merged = nix_catalog.merge_results(fh_hits, nx_hits, query)
            nix_catalog.apply_installed_state(merged, self._declared_pkgs, self._profile_pkgs, self._flatpak_ids)
            merged = self._filter_unfree(merged)
            GLib.idle_add(lambda: (self._search_page.set_results(query, merged), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    # ── Detail Page & Metadata Enrichment ────────────────────────────────
    def _open_detail(self, entry: AppEntry) -> None:
        page = AppDetailPage(
            entry=entry,
            default_backend=self._cfg.backend_mode,
            flatpak_enabled=self._cfg.enable_flatpak_backend,
            allow_unfree=self._cfg.show_unfree,
            on_install=self._install_entry,
            on_remove=self._remove_entry,
            on_try_run=self._try_run_entry,
            on_try_shell=self._try_shell_entry,
            on_launch=self._launch_entry,
            on_copy=self._copy_text,
        )
        self._active_detail = page
        self._nav_view.push(page)

        # Fetch full AppStream metadata + verify nixpkgs match in background
        def _enrich() -> None:
            changed = False
            if self._cfg.enable_flathub_metadata and entry.flatpak_id:
                data = flathub.fetch_appstream(entry.flatpak_id)
                if data:
                    flathub.enrich_entry_from_appstream(entry, data)
                    changed = True
            if not entry.nix_attr:
                cand = nix_catalog.match_flathub_to_nix(entry)
                if cand:
                    ok, meta = nix_catalog.verify_nix_attr(cand)
                    if ok:
                        entry.nix_attr = cand
                        if not entry.version and meta.get("version"):
                            entry.version = meta["version"]
                        changed = True
            nix_catalog.apply_installed_state([entry], self._declared_pkgs, self._profile_pkgs, self._flatpak_ids)
            if changed:
                GLib.idle_add(lambda: (self._active_detail is page and page.refresh(), False)[1])

        threading.Thread(target=_enrich, daemon=True).start()

    def _open_installed_detail(self, pkg: InstalledPackage) -> None:
        entry = AppEntry(
            id=pkg.identifier,
            name=pkg.name,
            summary=pkg.description,
            nix_attr=pkg.nix_attr,
            flatpak_id=pkg.flatpak_id,
            version=pkg.version,
            installed_nix=(pkg.source == "declarative"),
            declared_in_nix=(pkg.source == "declarative"),
            installed_profile=(pkg.source == "nix_profile"),
            installed_flatpak=(pkg.source == "flatpak"),
        )
        self._open_detail(entry)

    # ── Install / Remove / Try-Run / Launch Actions ──────────────────────
    def _handle_quick_action(self, entry: AppEntry, action: str) -> None:
        if action == "open":
            self._launch_entry(entry)
        elif action == "open_detail":
            self._open_detail(entry)
        elif action == "install":
            mode: BackendMode = self._cfg.backend_mode
            if mode == "declarative" and not entry.nix_attr and entry.flatpak_id and self._cfg.enable_flatpak_backend:
                # Let user see source choice explicitly rather than silently switching backend
                self._open_detail(entry)
                return
            self._install_entry(entry, mode)

    def _install_entry(self, entry: AppEntry, mode: BackendMode) -> None:
        if mode == "declarative":
            if not self._target:
                self._toast(tr("installed.target.missing"))
                self._open_preferences()
                return
            attr = entry.nix_attr
            if not attr:
                self._toast(tr("detail.unverified_nix"))
                return

            def _worker() -> None:
                ok_attr, _ = nix_catalog.verify_nix_attr(attr, allow_unfree=self._cfg.show_unfree)
                if not ok_attr:
                    GLib.idle_add(lambda: (self._toast(tr("toast.error", msg=f"Attribute not found: {attr}")), False)[1])
                    return
                ok, diff_or_err, status = backends.declare_add(self._target, attr)  # type: ignore[arg-type]

                def _ui() -> bool:
                    if not ok:
                        self._toast(tr("toast.error", msg=diff_or_err))
                        return GLib.SOURCE_REMOVE
                    if status == "added":
                        self._pending_count += 1
                        if diff_or_err:
                            self._pending_diffs.append(diff_or_err)
                        self._update_pending_bar()
                    self._toast(tr("toast.added_declarative", name=entry.name, file=self._target.label))  # type: ignore[union-attr]
                    self._refresh_installed_state(then=self._after_state_change)
                    return GLib.SOURCE_REMOVE

                GLib.idle_add(_ui)

            threading.Thread(target=_worker, daemon=True).start()
            return

        if mode == "nix_profile":
            if not entry.nix_attr:
                self._toast(tr("toast.error", msg="No nixpkgs attribute"))
                return
            self._toast(f"{tr('action.install')}: {entry.name}…")

            def _prof() -> None:
                ok, err = backends.install_nix_profile(entry.nix_attr, allow_unfree=self._cfg.show_unfree)
                GLib.idle_add(lambda: (
                    self._toast(tr("toast.install_ok", name=entry.name) if ok else tr("toast.error", msg=err)),
                    self._refresh_installed_state(then=self._after_state_change),
                    False,
                )[2])

            threading.Thread(target=_prof, daemon=True).start()
            return

        if mode == "flatpak":
            if not entry.flatpak_id:
                self._toast(tr("toast.error", msg="No Flatpak ID"))
                return
            self._toast(f"{tr('action.install')}: {entry.name}…")

            def _flat() -> None:
                ok, err = backends.install_flatpak(entry.flatpak_id)
                GLib.idle_add(lambda: (
                    self._toast(tr("toast.install_ok", name=entry.name) if ok else tr("toast.error", msg=err)),
                    self._refresh_installed_state(then=self._after_state_change),
                    False,
                )[2])

            threading.Thread(target=_flat, daemon=True).start()

    def _remove_entry(self, entry: AppEntry, mode: BackendMode) -> None:
        if mode == "declarative":
            if not self._target or not entry.nix_attr:
                return
            ok, diff_or_err, status = backends.declare_remove(self._target, entry.nix_attr)
            if not ok:
                self._toast(tr("toast.error", msg=diff_or_err))
                return
            if status == "removed":
                self._pending_count += 1
                if diff_or_err:
                    self._pending_diffs.append(diff_or_err)
                self._update_pending_bar()
            self._toast(tr("toast.removed_declarative", name=entry.name, file=self._target.label))
            self._refresh_installed_state(then=self._after_state_change)
            return

        if mode == "nix_profile":
            target_id = next((p.identifier for p in self._prof_list if p.nix_attr == entry.nix_attr), entry.nix_attr)
            threading.Thread(
                target=lambda: (
                    res := backends.remove_nix_profile(target_id),
                    GLib.idle_add(lambda: (
                        self._toast(tr("toast.remove_ok", name=entry.name) if res[0] else tr("toast.error", msg=res[1])),
                        self._refresh_installed_state(then=self._after_state_change),
                        False,
                    )[2]),
                ),
                daemon=True,
            ).start()
            return

        if mode == "flatpak" and entry.flatpak_id:
            threading.Thread(
                target=lambda: (
                    res := backends.remove_flatpak(entry.flatpak_id),
                    GLib.idle_add(lambda: (
                        self._toast(tr("toast.remove_ok", name=entry.name) if res[0] else tr("toast.error", msg=res[1])),
                        self._refresh_installed_state(then=self._after_state_change),
                        False,
                    )[2]),
                ),
                daemon=True,
            ).start()

    def _handle_remove_installed(self, pkg: InstalledPackage) -> None:
        if pkg.source == "nix_env":
            def _rm_env() -> None:
                ok, err = backends.remove_nix_env(pkg.identifier)
                GLib.idle_add(lambda: (
                    self._toast(tr("toast.remove_ok", name=pkg.name) if ok else tr("toast.error", msg=err)),
                    self._refresh_installed_state(then=self._after_state_change),
                    False,
                )[2])

            threading.Thread(target=_rm_env, daemon=True).start()
            return
        entry = AppEntry(
            id=pkg.identifier,
            name=pkg.name,
            nix_attr=pkg.nix_attr,
            flatpak_id=pkg.flatpak_id,
        )
        mode: BackendMode = "declarative" if pkg.source == "declarative" else ("nix_profile" if pkg.source == "nix_profile" else "flatpak")
        self._remove_entry(entry, mode)

    def _handle_promote_installed(self, pkg: InstalledPackage) -> None:
        """Promote an imperative `nix profile` or `nix-env` package cleanly into the declarative `.nix` file."""
        if not self._target:
            self._toast(tr("installed.target.missing"))
            self._open_preferences()
            return
        attr = pkg.nix_attr or pkg.name
        ok, diff_or_err, status = backends.declare_add(self._target, attr)
        if not ok:
            self._toast(tr("toast.error", msg=diff_or_err))
            return
        if status == "added":
            self._pending_count += 1
            if diff_or_err:
                self._pending_diffs.append(diff_or_err)
            self._update_pending_bar()
        target_label = self._target.label
        self._toast(tr("toast.promoted", name=pkg.name, file=target_label))

        def _cleanup_imperative() -> None:
            if pkg.source == "nix_profile":
                backends.remove_nix_profile(pkg.identifier)
            elif pkg.source == "nix_env":
                backends.remove_nix_env(pkg.identifier)
            GLib.idle_add(lambda: (self._refresh_installed_state(then=self._after_state_change), False)[1])

        threading.Thread(target=_cleanup_imperative, daemon=True).start()

    def _try_run_entry(self, entry: AppEntry) -> None:
        ok, err = backends.launch_try_run(entry.nix_attr, allow_unfree=self._cfg.show_unfree)
        if ok:
            self._toast(tr("toast.try_started", name=entry.name))
        else:
            self._toast(tr("toast.error", msg=err))

    def _try_shell_entry(self, entry: AppEntry) -> None:
        ok, err = backends.launch_nix_shell(entry.nix_attr, allow_unfree=self._cfg.show_unfree)
        if ok:
            self._toast(tr("toast.shell_started", name=entry.name))
        else:
            self._toast(tr("toast.error", msg=err))

    def _launch_entry(self, entry: AppEntry) -> None:
        ok, err = backends.launch_installed_app(attr=entry.nix_attr, flatpak_id=entry.flatpak_id)
        if not ok:
            self._toast(tr("toast.error", msg=err))

    def _copy_text(self, text: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(text)
        self._toast(tr("action.copied"))

    def _after_state_change(self) -> None:
        self._rerender_discover()
        if self._active_detail is not None:
            nix_catalog.apply_installed_state(
                [self._active_detail.entry],
                self._declared_pkgs,
                self._profile_pkgs,
                self._flatpak_ids,
            )
            self._active_detail.refresh()

    # ── Pending Changes Bar & Apply Dialog ───────────────────────────────
    def _update_pending_bar(self) -> None:
        if self._pending_count <= 0:
            self._pending_bar.set_visible(False)
            return
        key = "pending.summary_one" if self._pending_count == 1 else "pending.summary_many"
        self._pending_lbl.set_text(tr(key, count=self._pending_count))
        self._pending_bar.set_visible(True)

    def _open_pending_dialog(self) -> None:
        if not self._target:
            return
        dlg = Adw.Dialog(title=tr("pending.title"))
        dlg.set_content_width(680)
        dlg.set_content_height(460)

        view = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        hb.add_css_class("flat")
        view.add_top_bar(hb)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        body.set_margin_start(24)
        body.set_margin_end(24)
        body.set_margin_bottom(24)

        desc = Gtk.Label(label=tr("pending.desc", file=self._target.label))
        desc.add_css_class("body")
        desc.add_css_class("ns-dim")
        desc.set_xalign(0.0)
        desc.set_wrap(True)
        body.append(desc)

        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        diff_lbl = Gtk.Label(label="\n".join(self._pending_diffs) or "—")
        diff_lbl.add_css_class("ns-diff-box")
        diff_lbl.set_xalign(0.0)
        diff_lbl.set_yalign(0.0)
        diff_lbl.set_selectable(True)
        scroller.set_child(diff_lbl)
        body.append(scroller)

        cmd_lbl = Gtk.Label(label=" ".join(backends.build_rebuild_command(self._cfg, self._target)))
        cmd_lbl.add_css_class("caption")
        cmd_lbl.add_css_class("monospace")
        cmd_lbl.add_css_class("ns-dim")
        cmd_lbl.set_xalign(0.0)
        cmd_lbl.set_wrap(True)
        body.append(cmd_lbl)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_row.set_halign(Gtk.Align.END)

        keep_btn = Gtk.Button(label=tr("pending.save_only"))
        keep_btn.add_css_class("ns-pill")
        keep_btn.connect("clicked", lambda _b: (self._clear_pending(), dlg.close()))
        btn_row.append(keep_btn)

        apply_btn = Gtk.Button(label=tr("pending.rebuild_now"))
        apply_btn.add_css_class("ns-action-primary")
        apply_btn.add_css_class("lg")

        def _do_rebuild(_b: Gtk.Button) -> None:
            dlg.close()
            target = self._target
            if not target:
                return
            self._toast(f"{tr('pending.rebuild_now')}…")

            def _worker() -> None:
                ok, out = backends.run_rebuild(self._cfg, target)
                GLib.idle_add(lambda: (
                    self._clear_pending() if ok else None,
                    self._toast(tr("toast.rebuild_ok") if ok else tr("toast.error", msg=out)),
                    self._refresh_installed_state(then=self._after_state_change),
                    False,
                )[3])

            threading.Thread(target=_worker, daemon=True).start()

        apply_btn.connect("clicked", _do_rebuild)
        btn_row.append(apply_btn)
        body.append(btn_row)

        view.set_content(body)
        dlg.set_child(view)
        dlg.present(self)

    def _clear_pending(self) -> None:
        self._pending_count = 0
        self._pending_diffs.clear()
        self._update_pending_bar()
        self._update_installed_view()

    # ── Preferences ──────────────────────────────────────────────────────
    def _open_preferences(self) -> None:
        dlg = StorePreferencesDialog(self._cfg, self._on_prefs_changed, self._toast)
        dlg.present(self)

    def _on_prefs_changed(self, cfg: StoreConfig) -> None:
        self._cfg = cfg
        self._target = resolve_active_target(cfg)
        for tab_id, tab_key in (
            ("discover", "nav.discover"),
            ("categories", "nav.categories"),
            ("search", "nav.search"),
            ("installed", "nav.installed"),
        ):
            self._nav_btns[tab_id].set_label(tr(tab_key))
        self._update_pending_bar()
        self._refresh_installed_state(then=self._load_discover)
