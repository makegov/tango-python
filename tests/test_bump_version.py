import difflib
import importlib.util
import shutil
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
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
    for name in VERSION_LINES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / name, tmp_path / name)
    return tmp_path


def _changed_lines(before: str, after: str) -> list[str]:
    diff = difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
    return [line for line in diff if line[:1] in "+-" and line[:3] not in ("+++", "---")]


def test_repo_version_sources_agree(bump_version):
    assert len(set(bump_version.read_versions(REPO_ROOT).values())) == 1


def test_set_version_rewrites_one_line_per_source(bump_version, repo):
    before = {name: (repo / name).read_text(encoding="utf-8") for name in VERSION_LINES}

    old = bump_version.set_version(repo, "99.1.0")

    for name, line in VERSION_LINES.items():
        after = (repo / name).read_text(encoding="utf-8")
        assert _changed_lines(before[name], after) == [
            f"-{line.format(old)}",
            f"+{line.format('99.1.0')}",
        ]


def test_set_version_keeps_crlf_line_endings(bump_version, repo):
    lock = repo / "uv.lock"
    lock.write_bytes(lock.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))

    bump_version.set_version(repo, "99.1.0")

    assert b"\n" not in lock.read_bytes().replace(b"\r\n", b"")


def test_disagreeing_sources_refuse_without_writing(bump_version, repo):
    init = repo / "tango" / "__init__.py"
    old = bump_version.current_version(repo)
    init.write_text(
        init.read_text(encoding="utf-8").replace(f'__version__ = "{old}"', '__version__ = "0.0.1"'),
        encoding="utf-8",
    )
    before = {name: (repo / name).read_bytes() for name in VERSION_LINES}

    with pytest.raises(bump_version.BumpError, match="disagree"):
        bump_version.set_version(repo, "99.1.0")

    assert {name: (repo / name).read_bytes() for name in VERSION_LINES} == before


@pytest.mark.parametrize("version", ["v99.1.0", "99.1", "99.1.0-rc1"])
def test_set_version_refuses_anything_but_x_y_z(bump_version, repo, version):
    with pytest.raises(bump_version.BumpError, match="not X.Y.Z"):
        bump_version.set_version(repo, version)


def test_main_reads_sets_and_fails_on_refusal(bump_version, repo, capsys):
    old = bump_version.current_version(repo)

    assert bump_version.main(["--current", "--root", str(repo)]) == 0
    assert capsys.readouterr().out == f"{old}\n"

    assert bump_version.main(["99.1.0", "--root", str(repo)]) == 0
    assert capsys.readouterr().out == "99.1.0\n"
    assert bump_version.current_version(repo) == "99.1.0"

    (repo / "uv.lock").write_text("", encoding="utf-8")
    assert bump_version.main(["--current", "--root", str(repo)]) == 1
    assert "uv.lock: expected one version, found 0" in capsys.readouterr().err
