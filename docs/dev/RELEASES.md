# Release Engineering Guide

## Inputs

Use the exact prior release tar archive as the patch base. Verify its hash when
available. Do not reconstruct a base tree from memory or an unrelated working
directory.

## Release sequence

1. Extract the prior archive into a clean base tree.
2. Create a separate working tree.
3. Implement source, tests, configuration, examples, docs, and changelog.
4. Run focused tests while developing.
5. Verify release dependency constraints and create/check the site lockfile.
6. Run the complete test and compile gates.
7. Generate a patch from the exact base to the release tree.
8. Apply the patch to another fresh base extraction.
9. Compare patched and staged trees by content.
10. Build a source archive with one versioned top-level directory.
11. Extract the archive, compare contents, and rerun release tests.
12. Generate checksums, a machine-readable manifest, and a validation report.

## Dependency reproducibility

Published project and development dependencies declare supported minimums so
packaging metadata does not impose an artificial upper cap. Release-managed uv
environments use exact versions under `[tool.uv].constraint-dependencies` and
`build-constraint-dependencies`. Mirror those selections in the versioned file
under `constraints/` and test that both sources remain identical.

After extracting a release, the maintainer runs `uv lock` and then
`uv sync --all-groups --locked` on the supported release platform. Record the
uv, Python, and operating-system versions used. A dependency upgrade is a
release change: update the constraints, regenerate the lock, and rerun static
analysis,
tests, archive validation, and production replay. Ordinary operators continue
to use `--no-sync`.

For a Linux release, the versioned constraint file identifies the exact package
set validated on Linux. It must not retain a `sys_platform == 'win32'` entry or
turn a Windows-only package such as Colorama into an unconditional/Linux
requirement. Add a Linux marker only when a dependency is genuinely Linux-only;
platform-neutral packages do not receive decorative markers. A regression test
must compare the text manifest with the concatenated runtime/build uv arrays and
reject any Windows marker. Generate/check the lock on Linux in the connected
maintainer environment.

## Dependency currency

Every release cycle checks for and adopts the latest published version of
Python, each runtime dependency, each development tool, and the build backend.
Update the exact pins in `pyproject.toml` and the versioned `constraints/`
file, regenerate the site lock, and run the complete validation. Hold a
component back at its known-good version only when the new version fails tests
and no simple fix is available. Name the held component, the failing version,
and the obstacle in the release notes, and check again when its next version is
published.

## Artifact exclusions

Do not package:

```text
.git/
.venv/
.pytest_cache/
__pycache__/
*.pyc
build/
dist/
*.egg-info/
```

## Changelog discipline

Describe behavior introduced, corrected, or retired by the release. Mention a
schema number only when that schema changes; the current-version inventory
belongs in [`SCHEMA.md`](SCHEMA.md). Do not pad a new entry by restating an
established feature from several releases earlier. A brief reminder is useful
only when it explains a direct dependency, compatibility boundary, or operator
impact of the current change.

Keep historical entries intact except for factual or editorial corrections.
Release-specific validation results belong in the validation report rather than
being repeated as enduring product behavior.

## Release report

State exactly which checks passed, failed, or were not available. Include base
and artifact hashes, test counts, schema versions, archive-root validation, and
any limitation of the validation environment.

## Documentation site

<https://robert-patrick-texas.github.io/lldp-runner/> is built with
`tools/md2html/`, the generator that vakr, segl, sunstone, flo, and netwatch
use. It is an unchanged copy from
[vakr](https://github.com/robert-patrick-texas/vakr) at commit `b7b8a8c`, where
its tests and guide are. Update it there first, then copy it here.

`.github/workflows/pages.yml` publishes every push to `main`, so the site
follows `main`, not the last release. A broken link or heading anchor stops the
workflow, and the site stays as it was. In the repository's settings, Pages has
the source "GitHub Actions".

To check the pages before a push, commit the change and build an export of it.
An export holds no local files:

```bash
mkdir /tmp/lldp-docs /tmp/lldp-site
git archive HEAD | tar -x -C /tmp/lldp-docs
cd /tmp/lldp-docs
uv run tools/md2html/md2html.py . /tmp/lldp-site --title lldp-runner \
    --release "$(uv version --short)" --check \
    --repo-url https://github.com/robert-patrick-texas/lldp-runner
```

## GitHub release notes

GitHub renders every newline in a release body as a line break, so write each
paragraph and list item on one line; do not paste the changelog's 80-column
wrapping. Fenced code blocks keep their lines. Structure the notes as:

1. One to three sentences summarizing the release.
2. `New`, `Changed`, `Fixed`, and `Additional Notes`, in that order, omitting
   any heading with nothing under it. Upgrading steps, downloads, the
   validation report link, and the full diff link belong in `Additional Notes`.
3. `Lines of Code`: the output of `tools/release_loc.py vX.Y.Z`, which runs
   cloc on the files tracked at the tag and adds the statement that the counts
   exclude external components and dependencies.
4. `Versions`: Python, the runtime dependencies, uv, the build backend, and the
   development tools, with the previous and new release versions in two
   columns and each changed version in bold.
