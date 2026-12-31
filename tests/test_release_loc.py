"""tools/release_loc.py: count a tag's tracked files for the release notes."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TOOL = Path(__file__).parents[1] / "tools" / "release_loc.py"

FAKE_CLOC = """#!/bin/sh
if [ "$1" = "--version" ]; then echo 9.99; exit 0; fi
find . -type f | sort > "$CLOC_SEEN"
echo 'files,language,blank,comment,code,"github.com/AlDanial/cloc v 9.99"'
echo '2,Python,10,5,1234'
echo '1,TOML,0,2,3'
echo '3,SUM,10,7,1237'
"""


def _load_tool():
    spec = importlib.util.spec_from_file_location("release_loc_test", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


tool = _load_tool()


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def tagged_repo(tmp_path: Path) -> Path:
    """A repository whose tag differs from the working tree."""

    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    repo = tmp_path / "repo"
    (repo / "configs").mkdir(parents=True)
    (repo / "scripts").mkdir()
    (repo / "app.py").write_text("print('x')\n")
    (repo / "configs" / "sample.toml.example").write_text("a = 1\n")
    (repo / "scripts" / "example.private").write_text("# sourced\n")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "tag", "v1.0.0")
    (repo / "untracked.py").write_text("print('not released')\n")
    (repo / ".venv").mkdir()
    (repo / ".venv" / "dep.py").write_text("print('dependency')\n")
    return repo


@pytest.fixture
def fake_cloc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a stand-in cloc on PATH that records the files it was shown."""

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    cloc = bin_dir / "cloc"
    cloc.write_text(FAKE_CLOC)
    cloc.chmod(0o755)
    seen = tmp_path / "seen.txt"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("CLOC_SEEN", str(seen))
    return seen


def test_counts_only_tracked_files_with_recognizable_names(
    tagged_repo: Path, fake_cloc: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert tool.main(["v1.0.0", "--repo", str(tagged_repo)]) == 0

    assert fake_cloc.read_text().split() == [
        "./app.py",
        "./configs/sample.toml",
        "./scripts/example.private.sh",
    ]
    output = capsys.readouterr().out
    assert output.splitlines()[:5] == [
        "| Language | Files | Blank | Comment | Code |",
        "|---|--:|--:|--:|--:|",
        "| Python | 2 | 10 | 5 | 1,234 |",
        "| TOML | 1 | 0 | 2 | 3 |",
        "| **Total** | **3** | **10** | **7** | **1,237** |",
    ]
    statement = output.splitlines()[-1]
    assert "only the first-party files tracked in this repository at the `v1.0.0` tag" in statement
    assert "do not include external components or dependencies" in statement
    assert statement.endswith("[cloc](https://github.com/AlDanial/cloc) 9.99.")
    assert "\n\n" in output and len(output.splitlines()) == 7


def test_unknown_tag_and_missing_cloc_exit_2(
    tagged_repo: Path,
    fake_cloc: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert tool.main(["v9.9.9", "--repo", str(tagged_repo)]) == 2
    assert "git -C" in capsys.readouterr().err

    monkeypatch.setattr(tool.shutil, "which", lambda name: None if name == "cloc" else name)
    assert tool.main(["v1.0.0", "--repo", str(tagged_repo)]) == 2
    assert "cloc is not installed" in capsys.readouterr().err


def test_tool_is_shipped_executable_and_standard_library_only() -> None:
    assert os.access(TOOL, os.X_OK)
    assert TOOL.read_text(encoding="utf-8").startswith("#!/usr/bin/env python3\n")
    result = subprocess.run(
        [sys.executable, "-I", "-S", str(TOOL), "--help"], capture_output=True, text=True
    )
    assert result.returncode == 0 and "Lines of Code" in result.stdout
