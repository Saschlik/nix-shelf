"""Persistent XDG configuration and universal NixOS target auto-detection."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import asdict
from typing import Optional

from .models import NixTarget, StoreConfig


def xdg_config_home() -> str:
    return os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")


def xdg_cache_home() -> str:
    return os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")


def xdg_state_home() -> str:
    return os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")


CONFIG_FILE = os.path.join(xdg_config_home(), "nix-shelf", "config.json")
CACHE_DIR = os.path.join(xdg_cache_home(), "nix-shelf")
API_CACHE_DIR = os.path.join(CACHE_DIR, "api")
IMG_CACHE_DIR = os.path.join(CACHE_DIR, "images")
NIX_INDEX_FILE = os.path.join(CACHE_DIR, "nixpkgs-index.json")


def load_config() -> StoreConfig:
    if not os.path.isfile(CONFIG_FILE):
        return StoreConfig()
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            return StoreConfig()
        valid_fields = StoreConfig.__dataclass_fields__.keys()
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return StoreConfig(**filtered)
    except Exception:
        return StoreConfig()


def save_config(cfg: StoreConfig) -> None:
    parent = os.path.dirname(CONFIG_FILE)
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=parent, prefix=".nix-shelf-cfg-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(cfg), fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, CONFIG_FILE)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _find_flake_root(file_path: str) -> str:
    cur = os.path.dirname(os.path.realpath(file_path))
    for _ in range(8):
        if os.path.isfile(os.path.join(cur, "flake.nix")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return ""


def _detect_flake_host_attr(flake_dir: str) -> str:
    if not flake_dir:
        return ""
    flake_nix = os.path.join(flake_dir, "flake.nix")
    if not os.path.isfile(flake_nix):
        return ""
    try:
        hostname = os.uname().nodename
    except Exception:
        hostname = ""
    try:
        with open(flake_nix, "r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read()
    except OSError:
        return ""
    names = re.findall(r"nixosConfigurations\.([A-Za-z0-9_.\-]+)\s*=", text)
    if not names:
        return ""
    if hostname and hostname in names:
        return hostname
    # Common hostname prefix match (e.g. balonix-desktop -> desktop)
    for n in names:
        if hostname and (hostname.endswith(f"-{n}") or n.endswith(f"-{hostname}")):
            return n
    return names[0]


def _inspect_nix_file_kind(path: str) -> tuple[str, str]:
    """Return (kind, attr_path) by inspecting the Nix file contents."""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read()
    except OSError:
        return "custom", "environment.systemPackages"

    if re.search(r"balonix\.personal\.packages\s*=", text):
        return "balonix", "balonix.personal.packages"
    if re.search(r"home\.packages\s*=", text):
        return "home-manager", "home.packages"
    m_user = re.search(r"(users\.users\.[A-Za-z0-9_\-\"']+\.packages)\s*=", text)
    if m_user:
        return "nixos", m_user.group(1)
    if re.search(r"environment\.systemPackages\s*=", text):
        return "nixos", "environment.systemPackages"
    if path.endswith("home.nix"):
        return "home-manager", "home.packages"
    return "nixos", "environment.systemPackages"


def _build_target(path: str, forced_kind: str = "", label: str = "") -> NixTarget:
    real = os.path.realpath(path) if os.path.exists(path) else os.path.abspath(path)
    exists = os.path.isfile(real)
    writable = os.access(real, os.W_OK) if exists else os.access(os.path.dirname(real), os.W_OK)
    kind, attr_path = _inspect_nix_file_kind(real) if exists else (forced_kind or "nixos", "environment.systemPackages")
    if forced_kind:
        kind = forced_kind
    if kind == "balonix" and not exists:
        attr_path = "balonix.personal.packages"
    elif kind == "home-manager" and not exists:
        attr_path = "home.packages"
    flake_dir = _find_flake_root(real) if exists else ""
    flake_attr = _detect_flake_host_attr(flake_dir) if flake_dir else ""
    if not label:
        short = real.replace(os.path.expanduser("~"), "~", 1)
        label = short
    return NixTarget(
        path=real,
        attr_path=attr_path,
        kind=kind,  # type: ignore[arg-type]
        label=label,
        flake_dir=flake_dir,
        flake_attr=flake_attr,
        exists=exists,
        writable=writable,
    )


def detect_nix_targets() -> list[NixTarget]:
    """Discover declarative Nix package files across BalonixOS, NixOS, and Home Manager."""
    home = os.path.expanduser("~")
    candidates: list[tuple[str, str]] = []

    env_personal = os.environ.get("BALONIX_PERSONAL_REPO", "")
    if env_personal:
        candidates.append((os.path.join(env_personal, "settings/modules/06-apps/02-packages.nix"), "balonix"))

    candidates.extend([
        (os.path.join(home, "balonix-personal/settings/modules/06-apps/02-packages.nix"), "balonix"),
        ("/etc/balonix-personal/settings/modules/06-apps/02-packages.nix", "balonix"),
        (os.path.join(home, "balonixOS/settings/modules/06-apps/02-packages.nix"), "balonix"),
        (os.path.join(home, ".config/home-manager/home.nix"), "home-manager"),
        (os.path.join(home, ".config/nixpkgs/home.nix"), "home-manager"),
        (os.path.join(home, "nixos/configuration.nix"), "nixos"),
        (os.path.join(home, "nixos-config/configuration.nix"), "nixos"),
        ("/etc/nixos/configuration.nix", "nixos"),
    ])

    seen: set[str] = set()
    targets: list[NixTarget] = []
    for path, hint_kind in candidates:
        if not os.path.isfile(path):
            continue
        real = os.path.realpath(path)
        if real in seen:
            continue
        seen.add(real)
        targets.append(_build_target(real, forced_kind=hint_kind))
    return targets


def resolve_active_target(cfg: StoreConfig) -> Optional[NixTarget]:
    if cfg.nix_target_path:
        custom = os.path.expanduser(cfg.nix_target_path)
        if os.path.isfile(custom):
            return _build_target(custom)
    targets = detect_nix_targets()
    return targets[0] if targets else None
