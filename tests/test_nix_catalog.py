"""Unit tests for nixpkgs catalog matching, scoring, and result merging."""

import unittest

from nix_shelf.models import AppEntry
from nix_shelf.nix_catalog import (
    _score_nix_item,
    is_valid_nix_attr,
    match_flathub_to_nix,
    merge_results,
)


class TestNixCatalog(unittest.TestCase):
    def test_attr_validation(self) -> None:
        self.assertTrue(is_valid_nix_attr("blender"))
        self.assertTrue(is_valid_nix_attr("kdePackages.kdenlive"))
        self.assertTrue(is_valid_nix_attr("godot_4"))
        self.assertTrue(is_valid_nix_attr("pkgs.firefox"))
        self.assertFalse(is_valid_nix_attr("-f"))
        self.assertFalse(is_valid_nix_attr("foo bar"))
        self.assertFalse(is_valid_nix_attr("foo;bar"))

    def test_score_prefers_exact_top_level_app(self) -> None:
        s_exact = _score_nix_item("blender", "blender", "blender", "3D suite")
        s_nested = _score_nix_item("blender", "python312Packages.blender-lib", "blender-lib", "Helper")
        s_dev = _score_nix_item("blender", "blender-dev", "blender", "Headers")
        self.assertGreater(s_exact, s_nested)
        self.assertGreater(s_exact, s_dev)

    def test_flathub_to_nix_known_mapping(self) -> None:
        zed = AppEntry(id="dev.zed.Zed", name="Zed", flatpak_id="dev.zed.Zed")
        self.assertEqual(match_flathub_to_nix(zed), "zed-editor")

    def test_merge_deduplicates_flathub_and_nix(self) -> None:
        fh = [
            AppEntry(
                id="org.blender.Blender",
                name="Blender",
                summary="Free and open source 3D creation suite",
                icon_url="https://dl.flathub.org/icon.png",
                flatpak_id="org.blender.Blender",
                nix_attr="blender",
                is_verified=True,
                installs_last_month=25000,
            )
        ]
        nx = [
            AppEntry(
                id="nix:blender",
                name="blender",
                summary="3D Creation System",
                nix_attr="blender",
                version="5.2.3",
                score=120,
            ),
            AppEntry(
                id="nix:blender-mcp",
                name="blender-mcp",
                summary="CLI bridge",
                nix_attr="blender-mcp",
                version="0.2.0",
                score=90,
            ),
        ]
        merged = merge_results(fh, nx, query="blender")
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0].name, "Blender")
        self.assertEqual(merged[0].nix_attr, "blender")
        self.assertEqual(merged[0].version, "5.2.3")
        self.assertEqual(merged[0].icon_url, "https://dl.flathub.org/icon.png")
        self.assertEqual(merged[1].nix_attr, "blender-mcp")


if __name__ == "__main__":
    unittest.main()
