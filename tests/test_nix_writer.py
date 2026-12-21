"""Unit tests for the lexer-aware declarative Nix package writer."""

import os
import tempfile
import unittest

from nix_shelf.nix_writer import (
    add_package_to_text,
    apply_package_change,
    find_package_list_span,
    make_unified_diff,
    read_packages_from_text,
    remove_package_from_text,
)


class TestNixWriter(unittest.TestCase):
    def test_standard_nixos_system_packages(self) -> None:
        src = """
{ pkgs, ... }:
{
  # environment.systemPackages = [ fake-comment ];
  environment.systemPackages = with pkgs; [
    vim
    git # version control
    /* block comment
       ignored-pkg */
    firefox
  ];
}
"""
        pkgs = read_packages_from_text(src)
        self.assertEqual(pkgs, ["vim", "git", "firefox"])

        ok, added, status = add_package_to_text(src, "blender")
        self.assertTrue(ok)
        self.assertEqual(status, "added")
        self.assertIn("    blender\n", added)
        self.assertEqual(read_packages_from_text(added), ["vim", "git", "firefox", "blender"])

        # Idempotent add
        ok2, same, status2 = add_package_to_text(added, "blender")
        self.assertTrue(ok2)
        self.assertEqual(status2, "already_present")
        self.assertEqual(same, added)

        # Clean removal preserves comments & unrelated entries
        ok3, removed, status3 = remove_package_from_text(added, "git")
        self.assertTrue(ok3)
        self.assertEqual(status3, "removed")
        self.assertEqual(read_packages_from_text(removed), ["vim", "firefox", "blender"])
        self.assertIn("/* block comment", removed)

    def test_explicit_pkgs_prefix_preserved_without_with(self) -> None:
        src = """
{ pkgs, ... }:
{
  home.packages = [
    pkgs.ripgrep
    pkgs.fd
  ];
}
"""
        ok, new_text, status = add_package_to_text(src, "jq")
        self.assertTrue(ok)
        self.assertEqual(status, "added")
        self.assertIn("    pkgs.jq\n", new_text)

        ok_rm, after_rm, st_rm = remove_package_from_text(new_text, "fd")
        self.assertTrue(ok_rm)
        self.assertEqual(st_rm, "removed")
        self.assertEqual(read_packages_from_text(after_rm), ["ripgrep", "jq"])

    def test_balonix_personal_packages_and_nested_brackets(self) -> None:
        src = """
{ pkgs, inputs, ... }:
{
  balonix.personal.packages = with pkgs; [
    inputs.foo.packages.${pkgs.stdenv.hostPlatform.system}.default
    obsidian
    (python3.withPackages (ps: [ ps.pyyaml ]))
    zed-editor
  ];
}
"""
        span = find_package_list_span(src)
        self.assertIsNotNone(span)
        pkgs = read_packages_from_text(src)
        self.assertIn("obsidian", pkgs)
        self.assertIn("zed-editor", pkgs)
        self.assertNotIn("ps.pyyaml", pkgs)

        ok, updated, _ = add_package_to_text(src, "krita")
        self.assertTrue(ok)
        self.assertIn("    krita\n", updated)

    def test_empty_single_line_list(self) -> None:
        src = "{ pkgs, ... }: { environment.systemPackages = with pkgs; [ ]; }\n"
        ok, updated, status = add_package_to_text(src, "htop")
        self.assertTrue(ok)
        self.assertEqual(status, "added")
        self.assertEqual(read_packages_from_text(updated), ["htop"])

    def test_rejects_invalid_attribute_injection(self) -> None:
        src = "{ pkgs, ... }: { environment.systemPackages = with pkgs; [ git ]; }\n"
        for bad in ("--impure", "git; rm -rf /", "foo bar", ""):
            ok, _msg, _st = add_package_to_text(src, bad)
            self.assertFalse(ok)

    def test_apply_package_change_roundtrip_and_diff(self) -> None:
        src = "{ pkgs, ... }:\n{\n  home.packages = with pkgs; [\n    htop\n  ];\n}\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "home.nix")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src)
            ok, diff, status = apply_package_change(path, "blender", "add", preferred_attr="home.packages")
            self.assertTrue(ok)
            self.assertEqual(status, "added")
            self.assertIn("+    blender", diff)
            self.assertTrue(make_unified_diff(src, src).strip() == "")


if __name__ == "__main__":
    unittest.main()
