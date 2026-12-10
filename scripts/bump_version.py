#!/usr/bin/env python3
"""Read or set the SDK version in every file that carries it.

Usage: python scripts/bump_version.py --current | X.Y.Z [--root DIR]

`--current` prints the version every source agrees on; `X.Y.Z` sets it in all of them. Both refuse when the sources disagree.

`version.yml` passes `release-plan`'s version here; `release-cut` owns the changelog, the commit, and the tag.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import NamedTuple

_SEMVER = re.compile(r"\d+\.\d+\.\d+")


class BumpError(Exception):
    """A version source is missing, disagrees with the others, or can't be edited."""


class Source(NamedTuple):
    path: str
    pattern: re.Pattern[str]


# Each pattern's `version` group is the one string the bump rewrites in that file.
SOURCES = (
    # Only `[project]`'s own key: the lookahead stops the match at the next table header.
    Source(
        "pyproject.toml",
        re.compile(
            r'^\[project\]\n(?:(?!\[)[^\n]*\n)*?version = "(?P<version>[^"]*)"', re.MULTILINE
        ),
    ),
    Source("tango/__init__.py", re.compile(r'^__version__ = "(?P<version>[^"]*)"', re.MULTILINE)),
    # The project's own entry; uv.lock lists dependencies in the same `[[package]]` shape.
    Source(
        "uv.lock",
        re.compile(
            r'^\[\[package\]\]\nname = "tango-python"\nversion = "(?P<version>[^"]*)"', re.MULTILINE
        ),
    ),
)


# Work in LF and write back the file's own endings: a Windows checkout with `core.autocrlf` has CRLF.
def _read(path: Path) -> str:
    if not path.is_file():
        raise BumpError(f"{path} not found")
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _write(path: Path, text: str) -> None:
    if b"\r\n" in path.read_bytes():
        text = text.replace("\n", "\r\n")
    path.write_bytes(text.encode("utf-8"))


def _match(source: Source, text: str) -> re.Match[str]:
    matches = list(source.pattern.finditer(text))
    if len(matches) != 1:
        raise BumpError(f"{source.path}: expected one version, found {len(matches)}")
    return matches[0]


def read_versions(root: Path) -> dict[str, str]:
    """Return the version each source carries, keyed by its path."""
    return {
        source.path: _match(source, _read(root / source.path)).group("version")
        for source in SOURCES
    }


def current_version(root: Path) -> str:
    """Return the version every source under `root` carries; raises `BumpError` when they disagree."""
    found = read_versions(root)
    if len(set(found.values())) != 1:
        raise BumpError(
            "version sources disagree: "
            + ", ".join(f"{path}={version}" for path, version in found.items())
        )
    return next(iter(found.values()))


def set_version(root: Path, new: str) -> str:
    """Set every version source under `root` to `new`; return the version it replaced."""
    if not _SEMVER.fullmatch(new):
        raise BumpError(f"{new!r} is not X.Y.Z")
    old = current_version(root)
    # Every edit is computed before anything is written, so a refusal leaves the tree untouched.
    edits: dict[Path, str] = {}
    for source in SOURCES:
        text = _read(root / source.path)
        start, end = _match(source, text).span("version")
        edits[root / source.path] = text[:start] + new + text[end:]
    for path, text in edits.items():
        _write(path, text)
    return old


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read or set the tango-python version.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("version", nargs="?", help="The version to set, as X.Y.Z.")
    action.add_argument("--current", action="store_true", help="Print the current version.")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root (default: this script's repo).",
    )
    args = parser.parse_args(argv)
    try:
        if args.current:
            print(current_version(args.root))
            return 0
        old = set_version(args.root, args.version)
    except BumpError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"bumped {old} -> {args.version}", file=sys.stderr)
    print(args.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
