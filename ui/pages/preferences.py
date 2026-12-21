"""Preferences dialog — install mode, declarative target file, privacy & cache."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from nix_shelf import media
from nix_shelf.config import detect_nix_targets, save_config
from nix_shelf.i18n import set_language, tr
from nix_shelf.models import StoreConfig


class StorePreferencesDialog(Adw.PreferencesDialog):
    def __init__(
        self,
        cfg: StoreConfig,
        on_changed: Callable[[StoreConfig], None],
        on_toast: Callable[[str], None],
    ) -> None:
        super().__init__(title=tr("prefs.title"))
        self._cfg = cfg
        self._on_changed = on_changed
        self._on_toast = on_toast
        self.set_content_width(580)
        self.set_content_height(600)

        page = Adw.PreferencesPage()
        self.add(page)

        # ── General ──────────────────────────────────────────────────────
        gen = Adw.PreferencesGroup(title=tr("prefs.general"))
        page.add(gen)

        lang_row = Adw.ComboRow(title=tr("prefs.language"))
        lang_opts = [("auto", tr("prefs.language.auto")), ("de", "Deutsch"), ("en", "English")]
        lang_row.set_model(Gtk.StringList.new([lbl for _, lbl in lang_opts]))
        lang_idx = next((i for i, (k, _) in enumerate(lang_opts) if k == cfg.language), 0)
        lang_row.set_selected(lang_idx)
        lang_row.connect(
            "notify::selected",
            lambda r, _p: self._update(language=lang_opts[r.get_selected()][0]),
        )
        gen.add(lang_row)

        mode_row = Adw.ComboRow(title=tr("prefs.backend"))
        mode_opts = [
            ("declarative", tr("prefs.backend.declarative")),
            ("nix_profile", tr("prefs.backend.nix_profile")),
            ("flatpak", tr("prefs.backend.flatpak")),
        ]
        mode_row.set_model(Gtk.StringList.new([lbl for _, lbl in mode_opts]))
        m_idx = next((i for i, (k, _) in enumerate(mode_opts) if k == cfg.backend_mode), 0)
        mode_row.set_selected(m_idx)
        mode_row.connect(
            "notify::selected",
            lambda r, _p: self._update(backend_mode=mode_opts[r.get_selected()][0]),
        )
        gen.add(mode_row)

        # ── Declarative Target ───────────────────────────────────────────
        decl = Adw.PreferencesGroup(title=tr("prefs.declarative"))
        page.add(decl)

        targets = detect_nix_targets()
        self._target_row = Adw.ActionRow(title=tr("prefs.target_file"))
        current_label = cfg.nix_target_path or (
            f"{targets[0].label} ({tr('prefs.target_auto')})" if targets else tr("installed.target.missing")
        )
        self._target_row.set_subtitle(current_label)
        choose_btn = Gtk.Button(label=tr("prefs.target_choose"))
        choose_btn.add_css_class("ns-pill")
        choose_btn.set_valign(Gtk.Align.CENTER)
        choose_btn.connect("clicked", self._choose_file)
        self._target_row.add_suffix(choose_btn)
        decl.add(self._target_row)

        reb_row = Adw.ComboRow(title=tr("prefs.rebuild_mode"))
        reb_opts = [
            ("auto", tr("prefs.rebuild.auto")),
            ("test", tr("prefs.rebuild.test")),
            ("switch", tr("prefs.rebuild.switch")),
            ("home-manager", tr("prefs.rebuild.hm")),
        ]
        reb_row.set_model(Gtk.StringList.new([lbl for _, lbl in reb_opts]))
        r_idx = next((i for i, (k, _) in enumerate(reb_opts) if k == cfg.rebuild_mode), 0)
        reb_row.set_selected(r_idx)
        reb_row.connect(
            "notify::selected",
            lambda r, _p: self._update(rebuild_mode=reb_opts[r.get_selected()][0]),
        )
        decl.add(reb_row)

        # ── Sources & Privacy ────────────────────────────────────────────
        src = Adw.PreferencesGroup(title=tr("prefs.sources"))
        page.add(src)

        fh_row = Adw.SwitchRow(
            title=tr("prefs.flathub_meta"),
            subtitle=tr("prefs.flathub_meta.desc"),
        )
        fh_row.set_active(cfg.enable_flathub_metadata)
        fh_row.connect("notify::active", lambda r, _p: self._update(enable_flathub_metadata=r.get_active()))
        src.add(fh_row)

        fp_row = Adw.SwitchRow(
            title=tr("prefs.flatpak_backend"),
            subtitle=tr("prefs.flatpak_backend.desc"),
        )
        fp_row.set_active(cfg.enable_flatpak_backend)
        fp_row.connect("notify::active", lambda r, _p: self._update(enable_flatpak_backend=r.get_active()))
        src.add(fp_row)

        uf_row = Adw.SwitchRow(
            title=tr("prefs.show_unfree"),
            subtitle=tr("prefs.show_unfree.desc"),
        )
        uf_row.set_active(cfg.show_unfree)
        uf_row.connect("notify::active", lambda r, _p: self._update(show_unfree=r.get_active()))
        src.add(uf_row)

        # ── Metadata Attribution & Legal Notice ──────────────────────────
        notices = Adw.PreferencesGroup(title=tr("prefs.attribution_group"))
        page.add(notices)

        attr_row = Adw.ActionRow(
            title=tr("prefs.attribution.title"),
            subtitle=tr("prefs.attribution.desc"),
        )
        attr_row.add_prefix(Gtk.Image.new_from_icon_name("dialog-information-symbolic"))
        notices.add(attr_row)

        # ── Cache ────────────────────────────────────────────────────────
        cache = Adw.PreferencesGroup(title=tr("prefs.cache"))
        page.add(cache)

        clr_row = Adw.ActionRow(title=tr("prefs.clear_cache"))
        clr_btn = Gtk.Button(label=tr("prefs.clear_cache.btn"))
        clr_btn.add_css_class("ns-pill")
        clr_btn.set_valign(Gtk.Align.CENTER)
        clr_btn.connect("clicked", self._on_clear_cache)
        clr_row.add_suffix(clr_btn)
        cache.add(clr_row)

    def _update(self, **kwargs: object) -> None:
        for k, v in kwargs.items():
            setattr(self._cfg, k, v)
        if "language" in kwargs:
            set_language(self._cfg.language)
        save_config(self._cfg)
        self._on_changed(self._cfg)

    def _choose_file(self, _btn: Gtk.Button) -> None:
        fd = Gtk.FileDialog(title=tr("prefs.target_file"))
        filt = Gtk.FileFilter()
        filt.set_name("Nix (*.nix)")
        filt.add_pattern("*.nix")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(filt)
        fd.set_filters(store)

        def _done(dialog: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dialog.open_finish(res)
                if gfile is not None:
                    path = gfile.get_path() or ""
                    if path:
                        self._target_row.set_subtitle(path)
                        self._update(nix_target_path=path)
            except Exception:
                pass

        fd.open(self.get_root(), None, _done)  # type: ignore[arg-type]

    def _on_clear_cache(self, _btn: Gtk.Button) -> None:
        media.clear_caches()
        self._on_toast(tr("prefs.cache_cleared"))
