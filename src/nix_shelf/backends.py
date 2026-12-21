"""Safe install/uninstall/try-out/rebuild execution backends (no shell=True injection)."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from typing import Optional

from .models import InstalledPackage, NixTarget, StoreConfig
from .nix_catalog import is_valid_nix_attr
from .nix_writer import apply_package_change, read_packages_file

_FLATPAK_ID_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_\-]*(?:\.[A-Za-z0-9_][A-Za-z0-9_\-]*)+$")


def is_valid_flatpak_id(app_id: str) -> bool:
    return bool(app_id and _FLATPAK_ID_RE.fullmatch(app_id.strip()))


def flatpak_available() -> bool:
    return bool(shutil.which("flatpak"))


def list_declarative_packages(target: Optional[NixTarget]) -> list[InstalledPackage]:
    if target is None or not target.exists:
        return []
    attrs = read_packages_file(target.path, preferred_attr=target.attr_path)
    return [
        InstalledPackage(
            name=attr,
            identifier=attr,
            source="declarative",
            nix_attr=attr,
            description=target.label,
            icon_name="package-x-generic-symbolic",
        )
        for attr in attrs
    ]


def list_nix_profile_packages() -> list[InstalledPackage]:
    if not shutil.which("nix"):
        return []
    try:
        res = subprocess.run(
            ["nix", "profile", "list", "--json"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return []
        data = json.loads(res.stdout)
        elems = data.get("elements") or {}
        out: list[InstalledPackage] = []
        if isinstance(elems, dict):
            for key, info in elems.items():
                if not isinstance(info, dict):
                    continue
                attr_path = str(info.get("attrPath") or key)
                clean_attr = attr_path.split(".", 2)[-1] if attr_path.startswith("legacyPackages.") else attr_path
                out.append(
                    InstalledPackage(
                        name=clean_attr or str(key),
                        identifier=str(key),
                        source="nix_profile",
                        nix_attr=clean_attr,
                        description=str(info.get("originalUrl") or "nix profile"),
                        icon_name="application-x-executable-symbolic",
                    )
                )
        return out
    except Exception:
        return []


def list_nix_env_packages() -> list[InstalledPackage]:
    """List legacy imperative `nix-env` packages (read-only)."""
    if not shutil.which("nix-env"):
        return []
    try:
        res = subprocess.run(
            ["nix-env", "-q", "--json"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return []
        raw = json.loads(res.stdout)
        out: list[InstalledPackage] = []
        if isinstance(raw, dict):
            for _drv, info in raw.items():
                if not isinstance(info, dict):
                    continue
                name = str(info.get("name") or "").strip()
                pname = str(info.get("pname") or name).strip()
                ver = str(info.get("version") or "").strip()
                if pname:
                    out.append(
                        InstalledPackage(
                            name=pname,
                            identifier=name or pname,
                            source="nix_env",
                            version=ver,
                            nix_attr=pname,
                            description="nix-env (legacy)",
                            icon_name="application-x-executable-symbolic",
                        )
                    )
        return out
    except Exception:
        return []


def remove_nix_env(identifier: str) -> tuple[bool, str]:
    clean = (identifier or "").strip()
    if not clean or clean.startswith("-"):
        return False, f"Invalid nix-env identifier: {identifier}"
    if not shutil.which("nix-env"):
        return False, "nix-env command not found"
    try:
        res = subprocess.run(
            ["nix-env", "-e", clean],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if res.returncode == 0:
            return True, ""
        return False, (res.stderr or "nix-env uninstall failed").strip()[:400]
    except Exception as exc:
        return False, str(exc)


def list_flatpak_packages() -> list[InstalledPackage]:
    if not flatpak_available():
        return []
    try:
        res = subprocess.run(
            ["flatpak", "list", "--app", "--columns=name,application,version"],
            capture_output=True,
            text=True,
            timeout=8,
        )
        if res.returncode != 0:
            return []
        out: list[InstalledPackage] = []
        for line in res.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) < 2:
                continue
            name, app_id = parts[0].strip(), parts[1].strip()
            ver = parts[2].strip() if len(parts) > 2 else ""
            if app_id:
                out.append(
                    InstalledPackage(
                        name=name or app_id,
                        identifier=app_id,
                        source="flatpak",
                        version=ver,
                        flatpak_id=app_id,
                        description="Flatpak",
                        icon_name="application-x-addon-symbolic",
                    )
                )
        return out
    except Exception:
        return []


def declare_add(target: NixTarget, attr: str) -> tuple[bool, str, str]:
    return apply_package_change(target.path, attr, "add", preferred_attr=target.attr_path)


def declare_remove(target: NixTarget, attr: str) -> tuple[bool, str, str]:
    return apply_package_change(target.path, attr, "remove", preferred_attr=target.attr_path)


def _nix_unfree_env_and_flags(allow_unfree: bool) -> tuple[dict[str, str], list[str]]:
    env = dict(os.environ)
    if allow_unfree:
        env["NIXPKGS_ALLOW_UNFREE"] = "1"
        return env, ["--impure"]
    env.pop("NIXPKGS_ALLOW_UNFREE", None)
    return env, []


def build_try_run_cmd(attr: str, allow_unfree: bool = True) -> list[str]:
    clean = (attr or "").strip().removeprefix("pkgs.")
    if not is_valid_nix_attr(clean):
        raise ValueError(f"Invalid package attribute: {attr}")
    flags = ["--impure"] if allow_unfree else []
    return ["nix", "run", *flags, f"nixpkgs#{clean}"]


def build_nix_shell_cmd(attr: str, allow_unfree: bool = True) -> list[str]:
    clean = (attr or "").strip().removeprefix("pkgs.")
    if not is_valid_nix_attr(clean):
        raise ValueError(f"Invalid package attribute: {attr}")
    flags = ["--impure"] if allow_unfree else []
    return ["nix", "shell", *flags, f"nixpkgs#{clean}"]


def _find_terminal_argv(inner_cmd: list[str]) -> list[str] | None:
    """Wrap an interactive shell command in the first available desktop terminal."""
    term_candidates = (
        ("ghostty", "-e"),
        ("foot",),
        ("alacritty", "-e"),
        ("kitty",),
        ("wezterm", "start", "--"),
        ("kgx", "--"),
        ("gnome-terminal", "--"),
        ("konsole", "-e"),
        ("xterm", "-e"),
    )
    for spec in term_candidates:
        exe = shutil.which(spec[0])
        if exe:
            return [exe, *spec[1:], *inner_cmd]
    return None


def launch_try_run(attr: str, allow_unfree: bool = True) -> tuple[bool, str]:
    if not shutil.which("nix"):
        return False, "nix command not found"
    try:
        cmd = build_try_run_cmd(attr, allow_unfree=allow_unfree)
    except ValueError as exc:
        return False, str(exc)
    env, _ = _nix_unfree_env_and_flags(allow_unfree)
    try:
        subprocess.Popen(
            cmd,
            env=env,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, ""
    except OSError as exc:
        return False, str(exc)


def launch_nix_shell(attr: str, allow_unfree: bool = True) -> tuple[bool, str]:
    if not shutil.which("nix"):
        return False, "nix command not found"
    try:
        shell_cmd = build_nix_shell_cmd(attr, allow_unfree=allow_unfree)
    except ValueError as exc:
        return False, str(exc)
    full_cmd = _find_terminal_argv(shell_cmd)
    if full_cmd is None:
        return False, "No terminal emulator found"
    env, _ = _nix_unfree_env_and_flags(allow_unfree)
    try:
        subprocess.Popen(
            full_cmd,
            env=env,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, ""
    except OSError as exc:
        return False, str(exc)


def install_nix_profile(attr: str, allow_unfree: bool = True) -> tuple[bool, str]:
    clean = (attr or "").strip().removeprefix("pkgs.")
    if not is_valid_nix_attr(clean):
        return False, f"Invalid package attribute: {attr}"
    if not shutil.which("nix"):
        return False, "nix command not found"
    env, flags = _nix_unfree_env_and_flags(allow_unfree)
    try:
        res = subprocess.run(
            ["nix", "profile", "add", *flags, f"nixpkgs#{clean}"],
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
        )
        if res.returncode == 0:
            return True, ""
        # Older Nix uses `nix profile install`
        res2 = subprocess.run(
            ["nix", "profile", "install", *flags, f"nixpkgs#{clean}"],
            capture_output=True,
            text=True,
            timeout=300,
            env=env,
        )
        if res2.returncode == 0:
            return True, ""
        return False, (res2.stderr or res.stderr or "nix profile install failed").strip()[:400]
    except Exception as exc:
        return False, str(exc)


def remove_nix_profile(identifier: str) -> tuple[bool, str]:
    clean = (identifier or "").strip()
    if not clean or clean.startswith("-"):
        return False, f"Invalid profile identifier: {identifier}"
    if not shutil.which("nix"):
        return False, "nix command not found"
    try:
        res = subprocess.run(
            ["nix", "profile", "remove", clean],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if res.returncode == 0:
            return True, ""
        return False, (res.stderr or "nix profile remove failed").strip()[:400]
    except Exception as exc:
        return False, str(exc)


def install_flatpak(app_id: str) -> tuple[bool, str]:
    clean = (app_id or "").strip()
    if not is_valid_flatpak_id(clean):
        return False, f"Invalid Flatpak ID: {app_id}"
    if not flatpak_available():
        return False, "flatpak is not installed"
    try:
        res = subprocess.run(
            ["flatpak", "install", "--user", "-y", "flathub", clean],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if res.returncode == 0:
            return True, ""
        return False, (res.stderr or "flatpak install failed").strip()[:400]
    except Exception as exc:
        return False, str(exc)


def remove_flatpak(app_id: str) -> tuple[bool, str]:
    clean = (app_id or "").strip()
    if not is_valid_flatpak_id(clean):
        return False, f"Invalid Flatpak ID: {app_id}"
    if not flatpak_available():
        return False, "flatpak is not installed"
    try:
        res = subprocess.run(
            ["flatpak", "uninstall", "-y", clean],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if res.returncode == 0:
            return True, ""
        return False, (res.stderr or "flatpak uninstall failed").strip()[:400]
    except Exception as exc:
        return False, str(exc)


def launch_installed_app(attr: str = "", flatpak_id: str = "") -> tuple[bool, str]:
    if flatpak_id and is_valid_flatpak_id(flatpak_id) and flatpak_available():
        try:
            subprocess.Popen(
                ["flatpak", "run", flatpak_id],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, ""
        except OSError:
            pass
    if attr and is_valid_nix_attr(attr):
        exe = shutil.which(attr)
        if exe:
            try:
                subprocess.Popen(
                    [exe],
                    start_new_session=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True, ""
            except OSError as exc:
                return False, str(exc)
    return False, "Could not locate launchable binary"


def build_rebuild_command(cfg: StoreConfig, target: NixTarget) -> list[str]:
    """Build a safe argv list for activating declarative NixOS / Home Manager changes."""
    if cfg.custom_rebuild_cmd.strip():
        return shlex.split(cfg.custom_rebuild_cmd.strip())

    mode = cfg.rebuild_mode
    if mode == "auto":
        if target.kind == "home-manager":
            mode = "home-manager"
        else:
            mode = "test"

    if mode == "home-manager":
        if target.flake_dir and target.flake_attr:
            return ["home-manager", "switch", "--flake", f"{target.flake_dir}#{target.flake_attr}"]
        return ["home-manager", "switch"]

    subcmd = "switch" if mode == "switch" else "test"
    base = ["nixos-rebuild", subcmd]
    if target.flake_dir and target.flake_attr:
        base.extend(["--flake", f"{target.flake_dir}#{target.flake_attr}"])
    elif target.flake_dir:
        base.extend(["--flake", target.flake_dir])

    # Prefer desktop-integrated privilege prompt (BalonixOS wrapper -> pkexec -> raw)
    balonix_sudo = shutil.which("balonix-sudo")
    if not balonix_sudo:
        cand = os.path.expanduser("~/balonixOS/scripts/desktop_apps/balonix-sudo")
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            balonix_sudo = cand
    if balonix_sudo:
        return [
            balonix_sudo,
            "--action",
            "Nix Shelf",
            "--reason",
            "Apply declarative package changes",
            *base,
        ]
    if shutil.which("pkexec"):
        return ["pkexec", *base]
    return base


def run_rebuild(cfg: StoreConfig, target: NixTarget) -> tuple[bool, str]:
    cmd = build_rebuild_command(cfg, target)
    if not cmd or not shutil.which(cmd[0]):
        return False, f"Command not found: {cmd[0] if cmd else '(empty)'}"
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if res.returncode == 0:
            return True, (res.stdout or "").strip()[-400:]
        return False, (res.stderr or res.stdout or "Rebuild failed").strip()[-500:]
    except Exception as exc:
        return False, str(exc)
