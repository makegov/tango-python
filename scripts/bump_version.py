#!/usr/bin/env python3
"""Bump the SDK version in every file that carries it, and graduate `## [Unreleased]` in CHANGELOG.md.

Usage: python scripts/bump_version.py {patch|minor|major} [--date YYYY-MM-DD] [--root DIR]

Prints the new version on stdout. Writes nothing unless every source agrees and every edit applies; `version.yml` commits and tags.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path
from typing import NamedTuple

LEVELS = ("patch", "minor", "major")
CHANGELOG = "CHANGELOG.md"

_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_UNRELEASED = re.compile(r"^## \[Unreleased\][ \t]*$", re.MULTILINE)
_SECTION = re.compile(r"^## ", re.MULTILINE)
_BULLET = re.compile(r"^- \S", re.MULTILINE)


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


def next_version(current: str, level: str) -> str:
    """Return `current` bumped by `level`, resetting the lower parts."""
    match = _SEMVER.fullmatch(current)
    if match is None:
        raise BumpError(f"current version {current!r} is not X.Y.Z")
    major, minor, patch = (int(part) for part in match.groups())
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    if level == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise BumpError(f"unknown level {level!r}; expected one of {', '.join(LEVELS)}")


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


def set_version(source: Source, text: str, new: str) -> str:
    match = _match(source, text)
    start, end = match.span("version")
    return text[:start] + new + text[end:]


def graduate_changelog(text: str, new: str, date: str) -> str:
    """Open `## [new] - date` under `## [Unreleased]`, so the unreleased bullets become that release's."""
    heads = list(_UNRELEASED.finditer(text))
    if len(heads) != 1:
        raise BumpError(f"{CHANGELOG}: expected one '## [Unreleased]', found {len(heads)}")
    if re.search(rf"^## \[{re.escape(new)}\]", text, re.MULTILINE):
        raise BumpError(f"{CHANGELOG}: '## [{new}]' already exists")
    head = heads[0]
    following = _SECTION.search(text, head.end())
    body = text[head.end() : following.start() if following else len(text)]
    if not _BULLET.search(body):
        raise BumpError(
            f"{CHANGELOG}: '## [Unreleased]' has no entries, so {new} would ship empty notes; add a changelog.d/ fragment, or label the PRs `skip version`"
        )
    return f"{text[: head.end()]}\n\n## [{new}] - {date}{text[head.end() :]}"


def bump(root: Path, level: str, date: str) -> tuple[str, str]:
    """Bump every version source under `root` and graduate its changelog; return `(old, new)`."""
    found = read_versions(root)
    if len(set(found.values())) != 1:
        raise BumpError(
            "version sources disagree: "
            + ", ".join(f"{path}={version}" for path, version in found.items())
        )
    current = next(iter(found.values()))
    new = next_version(current, level)
    # Every edit is computed before anything is written, so a refusal leaves the tree untouched.
    edits = {
        root / source.path: set_version(source, _read(root / source.path), new)
        for source in SOURCES
    }
    edits[root / CHANGELOG] = graduate_changelog(_read(root / CHANGELOG), new, date)
    for path, text in edits.items():
        _write(path, text)
    return current, new


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bump the tango-python version and graduate the changelog."
    )
    parser.add_argument("level", choices=LEVELS)
    parser.add_argument("--date", help="Date for the release heading (default: today, UTC).")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root (default: this script's repo).",
    )
    args = parser.parse_args(argv)
    date = args.date or dt.datetime.now(dt.UTC).strftime("%Y-%m-%d")
    try:
        old, new = bump(args.root, args.level, date)
    except BumpError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"bumped {old} -> {new} ({args.level})", file=sys.stderr)
    print(new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
