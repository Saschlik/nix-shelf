"""Data models shared across catalog, metadata, writer, and GTK4 UI layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

BackendMode = Literal["declarative", "nix_profile", "flatpak"]
SourceKind = Literal["nixpkgs", "flatpak"]
RebuildMode = Literal["auto", "test", "switch", "home-manager"]


@dataclass(slots=True)
class Screenshot:
    thumb_url: str
    full_url: str
    caption: str = ""
    width: int = 0
    height: int = 0


@dataclass(slots=True)
class ReleaseNote:
    version: str
    date_iso: str = ""
    summary: str = ""


@dataclass(slots=True)
class AppEntry:
    """Unified representation of a store app from nixpkgs, Flathub, or both."""

    id: str
    name: str
    summary: str = ""
    description: str = ""
    developer: str = ""
    icon_url: str = ""
    icon_name: str = ""
    nix_attr: str = ""
    flatpak_id: str = ""
    version: str = ""
    license: str = ""
    is_free_license: bool = True
    is_verified: bool = False
    verification_website: str = ""
    categories: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    screenshots: list[Screenshot] = field(default_factory=list)
    releases: list[ReleaseNote] = field(default_factory=list)
    brand_light: str = ""
    brand_dark: str = ""
    installs_last_month: int = 0
    trending_score: float = 0.0
    desktop_id: str = ""
    homepage: str = ""
    installed_nix: bool = False
    installed_profile: bool = False
    installed_flatpak: bool = False
    declared_in_nix: bool = False
    score: int = 0

    @property
    def is_installed(self) -> bool:
        return self.installed_nix or self.installed_profile or self.installed_flatpak or self.declared_in_nix

    @property
    def sources(self) -> list[SourceKind]:
        out: list[SourceKind] = []
        if self.nix_attr:
            out.append("nixpkgs")
        if self.flatpak_id:
            out.append("flatpak")
        return out

    @property
    def primary_key(self) -> str:
        return self.flatpak_id or self.nix_attr or self.id

    @property
    def has_rich_metadata(self) -> bool:
        return bool(self.screenshots or self.releases or (self.description and len(self.description) > 120))


@dataclass(slots=True)
class NixTarget:
    """Detected or user-configured declarative Nix file to edit."""

    path: str
    attr_path: str
    kind: Literal["balonix", "nixos", "home-manager", "custom"]
    label: str
    flake_dir: str = ""
    flake_attr: str = ""
    exists: bool = False
    writable: bool = False


InstalledSource = Literal["declarative", "nix_profile", "nix_env", "flatpak"]


@dataclass(slots=True)
class InstalledPackage:
    name: str
    identifier: str
    source: InstalledSource
    version: str = ""
    description: str = ""
    icon_name: str = ""
    icon_url: str = ""
    flatpak_id: str = ""
    nix_attr: str = ""


@dataclass(slots=True)
class StoreConfig:
    backend_mode: BackendMode = "declarative"
    nix_target_path: str = ""
    rebuild_mode: RebuildMode = "auto"
    enable_flathub_metadata: bool = True
    enable_flatpak_backend: bool = True
    show_unfree: bool = True
    language: str = "auto"  # "auto" | "de" | "en"
    custom_rebuild_cmd: str = ""
