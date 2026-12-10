import difflib
import importlib.util
import shutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
VERSIONED = ("pyproject.toml", "tango/__init__.py", "uv.lock", "CHANGELOG.md")
VERSION_LINES = {
    "pyproject.toml": 'version = "{}"',
    "tango/__init__.py": '__version__ = "{}"',
    "uv.lock": 'version = "{}"',
}


@pytest.fixture(scope="module")
def bump_version():
    spec = importlib.util.spec_from_file_location(
        "bump_version", REPO_ROOT / "scripts" / "bump_version.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for name in VERSIONED:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / name, tmp_path / name)
    return tmp_path


def _changed_lines(before: str, after: str) -> list[str]:
    diff = difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
    return [line for line in diff if line[:1] in "+-" and line[:3] not in ("+++", "---")]


def test_repo_version_sources_agree(bump_version):
    assert len(set(bump_version.read_versions(REPO_ROOT).values())) == 1


@pytest.mark.parametrize(
    ("level", "expected"),
    [("patch", "1.21.1"), ("minor", "1.22.0"), ("major", "2.0.0")],
)
def test_next_version(bump_version, level, expected):
    assert bump_version.next_version("1.21.0", level) == expected


def test_bump_rewrites_one_line_per_source_and_graduates_unreleased(bump_version, repo):
    before = {name: (repo / name).read_text(encoding="utf-8") for name in VERSIONED}

    old, new = bump_version.bump(repo, "minor", "2026-12-10")

    for name, line in VERSION_LINES.items():
        after = (repo / name).read_text(encoding="utf-8")
        assert _changed_lines(before[name], after) == [
            f"-{line.format(old)}",
            f"+{line.format(new)}",
        ]
    assert _changed_lines(
        before["CHANGELOG.md"], (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    ) == [
        "+",
        f"+## [{new}] - 2026-12-10",
    ]
    assert f"## [Unreleased]\n\n## [{new}] - 2026-12-10\n" in (repo / "CHANGELOG.md").read_text(
        encoding="utf-8"
    )


def test_bump_keeps_crlf_line_endings(bump_version, repo):
    lock = repo / "uv.lock"
    lock.write_bytes(lock.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))

    bump_version.bump(repo, "patch", "2026-12-10")

    assert b"\n" not in lock.read_bytes().replace(b"\r\n", b"")


def test_disagreeing_sources_refuse_without_writing(bump_version, repo):
    init = repo / "tango" / "__init__.py"
    old = bump_version.read_versions(repo)["tango/__init__.py"]
    init.write_text(
        init.read_text(encoding="utf-8").replace(f'__version__ = "{old}"', '__version__ = "0.0.1"'),
        encoding="utf-8",
    )
    before = {name: (repo / name).read_bytes() for name in VERSIONED}

    with pytest.raises(bump_version.BumpError, match="disagree"):
        bump_version.bump(repo, "patch", "2026-12-10")

    assert {name: (repo / name).read_bytes() for name in VERSIONED} == before


def test_empty_unreleased_refuses(bump_version, repo):
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Added\n\n## [1.0.0] - 2026-01-01\n\n- **x**\n",
        encoding="utf-8",
    )

    with pytest.raises(bump_version.BumpError, match="no entries"):
        bump_version.bump(repo, "patch", "2026-12-10")


def test_main_prints_new_version_and_fails_on_refusal(bump_version, repo, capsys):
    old = bump_version.read_versions(repo)["pyproject.toml"]

    assert bump_version.main(["patch", "--root", str(repo), "--date", "2026-12-10"]) == 0
    assert capsys.readouterr().out == bump_version.next_version(old, "patch") + "\n"

    (repo / "uv.lock").write_text("", encoding="utf-8")
    assert bump_version.main(["patch", "--root", str(repo)]) == 1
    assert "uv.lock: expected one version, found 0" in capsys.readouterr().err
