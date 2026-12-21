"""Unit tests for backend validation, command construction, and image host guards."""

import os
import unittest

from nix_shelf.backends import (
    _nix_unfree_env_and_flags,
    build_nix_shell_cmd,
    build_rebuild_command,
    build_try_run_cmd,
    is_valid_flatpak_id,
    remove_nix_env,
)
from nix_shelf.media import _is_allowed_url
from nix_shelf.models import NixTarget, StoreConfig


class TestBackends(unittest.TestCase):
    def test_flatpak_id_validation(self) -> None:
        self.assertTrue(is_valid_flatpak_id("org.blender.Blender"))
        self.assertTrue(is_valid_flatpak_id("io.github.saschlik.NixShelf"))
        self.assertFalse(is_valid_flatpak_id("blender"))
        self.assertFalse(is_valid_flatpak_id("-evil.flag"))
        self.assertFalse(is_valid_flatpak_id("org.bad.id;rm"))

    def test_try_run_and_shell_commands_respect_unfree_and_reject_injection(self) -> None:
        self.assertEqual(build_try_run_cmd("blender"), ["nix", "run", "--impure", "nixpkgs#blender"])
        self.assertEqual(build_try_run_cmd("blender", allow_unfree=False), ["nix", "run", "nixpkgs#blender"])
        self.assertEqual(build_try_run_cmd("pkgs.vlc"), ["nix", "run", "--impure", "nixpkgs#vlc"])
        self.assertEqual(build_nix_shell_cmd("jq", allow_unfree=False), ["nix", "shell", "nixpkgs#jq"])
        self.assertEqual(build_nix_shell_cmd("spotify", allow_unfree=True), ["nix", "shell", "--impure", "nixpkgs#spotify"])
        with self.assertRaises(ValueError):
            build_try_run_cmd("--impure")
        with self.assertRaises(ValueError):
            build_nix_shell_cmd("jq;id")

        old = os.environ.get("NIXPKGS_ALLOW_UNFREE")
        os.environ["NIXPKGS_ALLOW_UNFREE"] = "1"
        try:
            env_off, flags_off = _nix_unfree_env_and_flags(False)
            self.assertNotIn("NIXPKGS_ALLOW_UNFREE", env_off)
            self.assertEqual(flags_off, [])
            env_on, flags_on = _nix_unfree_env_and_flags(True)
            self.assertEqual(env_on.get("NIXPKGS_ALLOW_UNFREE"), "1")
            self.assertEqual(flags_on, ["--impure"])
        finally:
            if old is None:
                os.environ.pop("NIXPKGS_ALLOW_UNFREE", None)
            else:
                os.environ["NIXPKGS_ALLOW_UNFREE"] = old

        ok, msg = remove_nix_env("--all")
        self.assertFalse(ok)
        self.assertIn("Invalid", msg)

    def test_rebuild_command_for_home_manager_and_nixos(self) -> None:
        hm_target = NixTarget(
            path="/home/user/.config/home-manager/home.nix",
            attr_path="home.packages",
            kind="home-manager",
            label="home.nix",
        )
        cfg = StoreConfig(rebuild_mode="auto")
        self.assertEqual(build_rebuild_command(cfg, hm_target), ["home-manager", "switch"])

        nix_target = NixTarget(
            path="/etc/nixos/configuration.nix",
            attr_path="environment.systemPackages",
            kind="nixos",
            label="configuration.nix",
            flake_dir="/etc/nixos",
            flake_attr="workstation",
        )
        cmd = build_rebuild_command(StoreConfig(rebuild_mode="switch"), nix_target)
        self.assertIn("nixos-rebuild", cmd)
        self.assertIn("switch", cmd)
        self.assertIn("/etc/nixos#workstation", cmd)

    def test_media_url_guard(self) -> None:
        self.assertTrue(_is_allowed_url("https://dl.flathub.org/media/icon.png"))
        self.assertFalse(_is_allowed_url("http://dl.flathub.org/media/icon.png"))
        self.assertFalse(_is_allowed_url("https://evil.example/payload.png"))


if __name__ == "__main__":
    unittest.main()
