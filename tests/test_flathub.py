"""Unit tests for Flathub AppStream parsing and HTML sanitization."""

import unittest

from nix_shelf.flathub import (
    _pick_branding,
    _pick_releases,
    _pick_screenshots,
    appstream_html_to_text,
    enrich_entry_from_appstream,
    parse_hit,
)


class TestFlathub(unittest.TestCase):
    def test_html_to_text_sanitizes_tags_and_lists(self) -> None:
        raw = "<p>Hello <b>world</b>!</p><ul><li>First feature</li><li>Second feature</li></ul>"
        text = appstream_html_to_text(raw)
        self.assertNotIn("<", text)
        self.assertIn("Hello world!", text)
        self.assertIn("• First feature", text)
        self.assertIn("• Second feature", text)

    def test_parse_hit_and_reject_insecure_icon(self) -> None:
        hit = {
            "app_id": "org.gimp.GIMP",
            "name": "GIMP",
            "summary": "Image Editor",
            "icon": "http://insecure.example/icon.png",
            "developer_name": "GIMP Team",
            "is_free_license": True,
            "verification_verified": True,
            "installs_last_month": 42000,
        }
        entry = parse_hit(hit)
        self.assertIsNotNone(entry)
        assert entry is not None
        self.assertEqual(entry.flatpak_id, "org.gimp.GIMP")
        self.assertEqual(entry.icon_url, "")  # rejects non-https
        self.assertTrue(entry.is_verified)

    def test_pick_screenshots_releases_branding(self) -> None:
        shots = _pick_screenshots([
            {
                "caption": "Main view",
                "sizes": [
                    {"width": "320", "height": "180", "src": "https://dl.flathub.org/s.png"},
                    {"width": "1248", "height": "702", "src": "https://dl.flathub.org/m.png"},
                    {"width": "2560", "height": "1440", "src": "https://dl.flathub.org/l.png"},
                ],
            }
        ])
        self.assertEqual(len(shots), 1)
        self.assertEqual(shots[0].thumb_url, "https://dl.flathub.org/m.png")
        self.assertEqual(shots[0].full_url, "https://dl.flathub.org/l.png")

        rels = _pick_releases([
            {"version": "5.3", "timestamp": "1794268800", "description": "<p>Bug fixes</p>"}
        ])
        self.assertEqual(rels[0].version, "5.3")
        self.assertEqual(rels[0].summary, "Bug fixes")

        light, dark = _pick_branding([
            {"type": "primary", "scheme_preference": "light", "value": "#5ab3f6"},
            {"type": "primary", "scheme_preference": "dark", "value": "#265787"},
            {"type": "primary", "scheme_preference": "dark", "value": "not-a-color"},
        ])
        self.assertEqual(light, "#5ab3f6")
        self.assertEqual(dark, "#265787")

    def test_enrich_entry_sets_version_and_homepage(self) -> None:
        entry = parse_hit({"app_id": "org.blender.Blender", "name": "Blender"})
        assert entry is not None
        enrich_entry_from_appstream(
            entry,
            {
                "name": "Blender",
                "releases": [{"version": "5.3", "timestamp": "1794268800", "description": "New"}],
                "urls": {"homepage": "https://www.blender.org"},
                "is_free_license": True,
            },
        )
        self.assertEqual(entry.version, "5.3")
        self.assertEqual(entry.homepage, "https://www.blender.org")


if __name__ == "__main__":
    unittest.main()
