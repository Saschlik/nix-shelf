"""Safe lexer-aware declarative Nix package list reader and editor."""

from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
import tempfile
from typing import Optional

from .nix_catalog import is_valid_nix_attr

_LIST_HEADER_PATTERNS = (
    re.compile(r"balonix\.personal\.packages\s*=\s*(?:with\s+[\w.]+\s*;\s*)?\["),
    re.compile(r"environment\.systemPackages\s*=\s*(?:with\s+[\w.]+\s*;\s*)?\["),
    re.compile(r"home\.packages\s*=\s*(?:with\s+[\w.]+\s*;\s*)?\["),
    re.compile(r"users\.users\.[A-Za-z0-9_\-\"']+\.packages\s*=\s*(?:with\s+[\w.]+\s*;\s*)?\["),
)
_TOKEN_RE = re.compile(r"^(?:pkgs\.)?([A-Za-z0-9_+][A-Za-z0-9_+.\-]*)$")


def find_package_list_span(
    content: str, preferred_attr: str = ""
) -> Optional[tuple[int, int, str, bool]]:
    """
    Locate a declarative package list `[ ... ]` in Nix source.

    Returns (body_start, close_bracket_idx, matched_header, uses_with_pkgs) or None.
    Respects `#` line comments, `/* ... */` block comments, `"..."` strings,
    `''...''` indented strings, and nested `[ ... ]`.
    """
    candidates: list[re.Pattern[str]] = []
    if preferred_attr:
        esc = re.escape(preferred_attr)
        candidates.append(re.compile(rf"{esc}\s*=\s*(?:with\s+[\w.]+\s*;\s*)?\["))
    candidates.extend(_LIST_HEADER_PATTERNS)

    match = None
    for pat in candidates:
        for m in pat.finditer(content):
            if not _is_inside_comment_or_string(content, m.start()):
                match = m
                break
        if match is not None:
            break
    if match is None:
        return None

    header = match.group(0)
    uses_with = "with " in header
    body_start = match.end()
    idx = body_start
    n = len(content)
    depth = 1
    in_line = False
    in_block = False
    in_str = False
    in_mstr = False
    escape = False

    while idx < n and depth > 0:
        ch = content[idx]
        nxt = content[idx + 1] if idx + 1 < n else ""
        if in_line:
            if ch == "\n":
                in_line = False
        elif in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                idx += 1
        elif in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        elif in_mstr:
            if ch == "'" and nxt == "'":
                # Escaped '' inside indented string (''' or ''$)
                third = content[idx + 2] if idx + 2 < n else ""
                if third in ("'", "$"):
                    idx += 2
                else:
                    in_mstr = False
                    idx += 1
        else:
            if ch == "#":
                in_line = True
            elif ch == "/" and nxt == "*":
                in_block = True
                idx += 1
            elif ch == '"':
                in_str = True
            elif ch == "'" and nxt == "'":
                in_mstr = True
                idx += 1
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    return body_start, idx, header, uses_with
        idx += 1
    return None


def _is_inside_comment_or_string(content: str, pos: int) -> bool:
    idx = 0
    in_line = False
    in_block = False
    in_str = False
    in_mstr = False
    escape = False
    while idx < pos:
        ch = content[idx]
        nxt = content[idx + 1] if idx + 1 < pos else ""
        if in_line:
            if ch == "\n":
                in_line = False
        elif in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                idx += 1
        elif in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        elif in_mstr:
            if ch == "'" and nxt == "'":
                third = content[idx + 2] if idx + 2 < pos else ""
                if third in ("'", "$"):
                    idx += 2
                else:
                    in_mstr = False
                    idx += 1
        else:
            if ch == "#":
                in_line = True
            elif ch == "/" and nxt == "*":
                in_block = True
                idx += 1
            elif ch == '"':
                in_str = True
            elif ch == "'" and nxt == "'":
                in_mstr = True
                idx += 1
        idx += 1
    return in_line or in_block or in_str or in_mstr


def _strip_comments_preserve_lines(body: str) -> str:
    out: list[str] = []
    idx = 0
    n = len(body)
    in_line = False
    in_block = False
    in_str = False
    escape = False
    while idx < n:
        ch = body[idx]
        nxt = body[idx + 1] if idx + 1 < n else ""
        if in_line:
            if ch == "\n":
                in_line = False
                out.append(ch)
        elif in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                idx += 1
            elif ch == "\n":
                out.append(ch)
        elif in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        else:
            if ch == "#":
                in_line = True
            elif ch == "/" and nxt == "*":
                in_block = True
                idx += 1
            elif ch == '"':
                in_str = True
                out.append(ch)
            else:
                out.append(ch)
        idx += 1
    return "".join(out)


def read_packages_from_text(content: str, preferred_attr: str = "") -> list[str]:
    span = find_package_list_span(content, preferred_attr=preferred_attr)
    if span is None:
        return []
    body = _strip_comments_preserve_lines(content[span[0]:span[1]])
    pkgs: list[str] = []
    seen: set[str] = set()
    # Skip parenthesized expressions (e.g. (pkgs.foo.override { ... }))
    depth_paren = 0
    for tok in re.split(r"(\(|\)|\s+)", body):
        if tok == "(":
            depth_paren += 1
            continue
        if tok == ")":
            depth_paren = max(0, depth_paren - 1)
            continue
        if depth_paren > 0:
            continue
        s = tok.strip()
        if not s:
            continue
        m = _TOKEN_RE.fullmatch(s)
        if m:
            attr = m.group(1)
            if attr not in seen:
                seen.add(attr)
                pkgs.append(attr)
    return pkgs


def read_packages_file(path: str, preferred_attr: str = "") -> list[str]:
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return read_packages_from_text(fh.read(), preferred_attr=preferred_attr)
    except OSError:
        return []


def validate_nix_syntax(text: str) -> tuple[bool, str]:
    if not shutil.which("nix-instantiate"):
        return True, ""
    fd, tmp_path = tempfile.mkstemp(prefix=".nix-shelf-chk-", suffix=".nix")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        res = subprocess.run(
            ["nix-instantiate", "--parse", tmp_path],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode == 0:
            return True, ""
        return False, (res.stderr or res.stdout or "Nix syntax error").strip()
    except Exception as exc:
        return False, str(exc)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def add_package_to_text(
    content: str, attr: str, preferred_attr: str = ""
) -> tuple[bool, str, str]:
    """Return (ok, new_text_or_error, status_msg)."""
    clean = (attr or "").strip().removeprefix("pkgs.")
    if not is_valid_nix_attr(clean):
        return False, f"Invalid package attribute: {attr}", ""

    span = find_package_list_span(content, preferred_attr=preferred_attr)
    if span is None:
        return False, "No declarative package list ([ ... ]) found in file.", ""

    existing = set(read_packages_from_text(content, preferred_attr=preferred_attr))
    if clean in existing:
        return True, content, "already_present"

    body_start, close_idx, _header, uses_with = span
    body = content[body_start:close_idx]
    indent = "    "
    needs_pkgs_prefix = not uses_with
    for line in reversed(body.splitlines()):
        stripped = line.split("#", 1)[0].strip()
        if stripped:
            lead = line[: len(line) - len(line.lstrip())]
            if lead:
                indent = lead
            if uses_with:
                needs_pkgs_prefix = False
            elif stripped.startswith("pkgs."):
                needs_pkgs_prefix = True
            break

    entry = f"pkgs.{clean}" if needs_pkgs_prefix else clean
    before = content[:close_idx]
    after = content[close_idx:]

    insertion = f"{indent}{entry}\n"
    if before and not before.endswith("\n"):
        # Handle single-line empty list like `[ ];`
        if before.rstrip().endswith("["):
            before = before.rstrip() + "\n"
            close_indent = _line_indent_at(content, body_start)
            after = f"{close_indent}{after}"
        else:
            insertion = "\n" + insertion

    new_content = f"{before}{insertion}{after}"
    return True, new_content, "added"


def remove_package_from_text(
    content: str, attr: str, preferred_attr: str = ""
) -> tuple[bool, str, str]:
    """Remove a single package entry cleanly from a declarative Nix list."""
    clean = (attr or "").strip().removeprefix("pkgs.")
    if not is_valid_nix_attr(clean):
        return False, f"Invalid package attribute: {attr}", ""

    span = find_package_list_span(content, preferred_attr=preferred_attr)
    if span is None:
        return False, "No declarative package list ([ ... ]) found in file.", ""

    body_start, close_idx, _header, _uses_with = span
    body = content[body_start:close_idx]
    target_re = re.compile(rf"^\s*(?:pkgs\.)?{re.escape(clean)}\s*(?:#.*)?$")
    lines = body.splitlines(keepends=True)
    new_lines: list[str] = []
    removed = False
    for line in lines:
        if not removed and target_re.match(line.rstrip("\r\n")):
            removed = True
            continue
        new_lines.append(line)

    if not removed:
        # Handle inline token removal on multi-entry line carefully
        inline_re = re.compile(rf"(?<![A-Za-z0-9_+.\-])(?:pkgs\.)?{re.escape(clean)}(?![A-Za-z0-9_+.\-])")
        out_inline: list[str] = []
        for line in lines:
            if not removed:
                code, hash_sep, comment = line.partition("#")
                if inline_re.search(code):
                    code_new = re.sub(r"[ \t]{2,}", " ", inline_re.sub("", code, count=1))
                    out_inline.append(f"{code_new}{hash_sep}{comment}")
                    removed = True
                    continue
            out_inline.append(line)
        new_lines = out_inline

    if not removed:
        return True, content, "not_present"

    new_content = f"{content[:body_start]}{''.join(new_lines)}{content[close_idx:]}"
    return True, new_content, "removed"


def _line_indent_at(content: str, pos: int) -> str:
    line_start = content.rfind("\n", 0, pos) + 1
    line = content[line_start:pos]
    return line[: len(line) - len(line.lstrip())]


def make_unified_diff(old: str, new: str, filename: str = "packages.nix") -> str:
    diff = difflib.unified_diff(
        old.splitlines(keepends=True),
        new.splitlines(keepends=True),
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        n=2,
    )
    return "".join(diff)


def atomic_write_nix(path: str, content: str) -> tuple[bool, str]:
    ok, err = validate_nix_syntax(content)
    if not ok:
        return False, f"Nix syntax check failed: {err}"
    real = os.path.realpath(path)
    parent = os.path.dirname(real)
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=parent, prefix=".nix-shelf-", suffix=".nix")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, real)
    except OSError as exc:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        return False, str(exc)

    # Track newly created files in git repos so Nix flakes see them immediately
    git_dir = parent
    for _ in range(6):
        if os.path.isdir(os.path.join(git_dir, ".git")):
            if shutil.which("git"):
                subprocess.run(
                    ["git", "-C", git_dir, "add", "-N", real],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
            break
        nxt = os.path.dirname(git_dir)
        if nxt == git_dir:
            break
        git_dir = nxt
    return True, ""


def apply_package_change(
    path: str,
    attr: str,
    action: str,
    preferred_attr: str = "",
) -> tuple[bool, str, str]:
    """Read, edit, validate, and atomically write a declarative Nix package change."""
    if not os.path.isfile(path):
        return False, f"File not found: {path}", ""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            old = fh.read()
    except OSError as exc:
        return False, str(exc), ""

    if action == "add":
        ok, new_or_err, status = add_package_to_text(old, attr, preferred_attr=preferred_attr)
    else:
        ok, new_or_err, status = remove_package_from_text(old, attr, preferred_attr=preferred_attr)
    if not ok:
        return False, new_or_err, ""
    if status in ("already_present", "not_present"):
        return True, "", status

    wrote, err = atomic_write_nix(path, new_or_err)
    if not wrote:
        return False, err, ""
    return True, make_unified_diff(old, new_or_err, os.path.basename(path)), status
