#!/usr/bin/env python3
"""Print the Lines of Code section for an LLDP-Runner GitHub release.

The counts come from cloc, run on ``git archive`` of the release tag. Only files
tracked in the repository at that tag are counted, so virtual environments,
site lockfiles, caches, and installed dependencies never are. Example
configuration files (``*.example``) and the sourced ``scripts/example.private``
are renamed in the scratch copy so cloc counts them under their real language
instead of skipping them as unknown.

The output is GitHub Markdown: a per-language table followed by the statement
that the counts cover only this repository and were produced by cloc. Paste it
into the release notes as one block; no line is hard-wrapped.

Examples:

    tools/release_loc.py v0.39.1
    tools/release_loc.py v0.40.0 --repo ~/code/lrun/lldp-runner

Exit status: 0 on success; 2 when git or cloc is missing or fails.
"""

from __future__ import annotations

import argparse
import csv
import io
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Sequence
from pathlib import Path

DEFAULT_REPO = Path(__file__).resolve().parents[1]
SOURCED_SCRIPTS = {"scripts/example.private": "scripts/example.private.sh"}


def export_tag(repo: Path, tag: str, destination: Path) -> None:
    """Extract the files tracked at ``tag`` into ``destination``."""

    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", tag],
        check=True,
        capture_output=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(destination, filter="data")


def rename_for_cloc(root: Path) -> None:
    """Give example and sourced files an extension cloc recognizes."""

    for path in sorted(root.rglob("*.example")):
        if path.is_file():
            path.rename(path.with_suffix(""))
    for old, new in SOURCED_SCRIPTS.items():
        if (root / old).is_file():
            (root / old).rename(root / new)


def cloc_version() -> str:
    """Return the installed cloc version, such as ``2.06``."""

    result = subprocess.run(["cloc", "--version"], check=True, capture_output=True, text=True)
    return result.stdout.strip()


def run_cloc(root: Path) -> list[list[str]]:
    """Return cloc's CSV rows: files, language, blank, comment, code."""

    result = subprocess.run(
        ["cloc", "--quiet", "--csv", "--hide-rate", "."],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return [row for row in csv.reader(io.StringIO(result.stdout)) if row and row[0].isdigit()]


def _number(value: str) -> str:
    return f"{int(value):,}"


def format_section(rows: Sequence[Sequence[str]], tag: str, version: str) -> str:
    """Format cloc rows as the release-notes table and its statement."""

    languages = [row for row in rows if row[1] != "SUM"]
    totals = [row for row in rows if row[1] == "SUM"]
    lines = ["| Language | Files | Blank | Comment | Code |", "|---|--:|--:|--:|--:|"]
    for row in languages:
        cells = [_number(row[index]) for index in (0, 2, 3, 4)]
        lines.append(f"| {row[1]} | " + " | ".join(cells) + " |")
    if totals:
        cells = [f"**{_number(totals[0][index])}**" for index in (0, 2, 3, 4)]
        lines.append("| **Total** | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append(
        f"These counts cover only the first-party files tracked in this repository at the "
        f"`{tag}` tag. They do not include external components or dependencies, such as "
        f"Python, the packages listed under Versions, or anything uv installs. The counts "
        f"were generated with [cloc](https://github.com/AlDanial/cloc) {version}."
    )
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Print the Lines of Code section for a release's GitHub notes."
    )
    parser.add_argument("tag", help="release tag to count, such as v0.39.1")
    parser.add_argument(
        "--repo",
        type=Path,
        default=DEFAULT_REPO,
        help="Git working copy to read the tag from (default: this checkout)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Count the tag's tracked files with cloc and print the Markdown section."""

    args = _parser().parse_args(argv)
    for command in ("git", "cloc"):
        if shutil.which(command) is None:
            print(f"release_loc.py: {command} is not installed", file=sys.stderr)
            return 2
    try:
        with tempfile.TemporaryDirectory(prefix="release-loc-") as scratch:
            root = Path(scratch)
            export_tag(args.repo, args.tag, root)
            rename_for_cloc(root)
            section = format_section(run_cloc(root), args.tag, cloc_version())
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode() if isinstance(error.stderr, bytes) else error.stderr
        print(f"release_loc.py: {' '.join(error.cmd)} failed: {detail}".rstrip(), file=sys.stderr)
        return 2
    sys.stdout.write(section)
    return 0


if __name__ == "__main__":
    sys.exit(main())
