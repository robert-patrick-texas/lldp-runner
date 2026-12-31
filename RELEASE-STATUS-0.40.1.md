# LLDP-Runner 0.40.1 Release Status

**Release date:** 2026-12-31

**Release state:** Documentation release complete. The installation guide has
safe upgrade steps for every shared layout, and the documentation website is
built and published from `main`. Discovery, installation scripts, and outputs
are unchanged from 0.40.0. `./scripts/check.sh` passes end to end.

## Source provenance

- Base release tag: `v0.40.0`
- Base commit: `25133e7`
- Changes: `51a39e9`, `8cc6559`, `e2d4687`, `d90517a`, and the release commit
- Final release tag: `v0.40.1`
- Repository: <https://github.com/robert-patrick-texas/lldp-runner>

## 0.40.1 acceptance contract

### 1. Upgrade steps for shared installations — complete

- Numbered steps: note where the data is, pause the schedule, make a backup,
  look for edited files, update uv and Python, install, synchronize, and check.
  The guide also says how to return to the old release.
- Separate ownership commands for an installation that keeps its data directly
  in `/opt/lldp-runner`. The commands in 0.40.0 took the operator group's write
  access from `runs/` and `outputs/` there.
- A warning that the ownership commands let the operator group read every file
  in the installation, credential files included.
- The move of data into `var/` now sets `persistent_root` back to `auto`.

### 2. Documentation website — complete

`tools/md2html/` builds the site, and `.github/workflows/pages.yml` publishes
every push to `main`. A broken link stops the build. `scripts/md-to-html.sh` is
unchanged.

### 3. Tests on an installed server — complete

`uv run pytest`, which the upgrade steps use, passes in an installation. Four
tests no longer read the installed configuration or data, and the six tests that
need git are skipped where it is missing.

### 4. Behavior unchanged

No source module under `src/lldp_runner/` changed apart from the version. No
script, launcher, or example configuration changed.

### 5. Release metadata — complete

The application version is `0.40.1`. The constraints manifest moved to
`constraints/release-0.40.1.txt` with identical pins, and the release test now
rejects a leftover `release-0.40.0.txt`.

## Machine-readable schema versions

Unchanged from 0.40.0:

- discovery JSON: 8
- topology graph: 2
- diff JSON: 12
- run JSON: 3
- scoreboard JSON: 1

## Dependency and release metadata

```text
cryptography>=50.0     exact pin 51.0.1
gufo-snmp>=0.13.0      exact pin 0.14.0
pysnmp>=7.1.29         exact pin 7.1.38
```

The exact manifest is `constraints/release-0.40.1.txt`. Every pin is still the
newest stable release on the release date. Nothing is held back.

## Known limitation

Unchanged from 0.40.0: with SNMPv3, Gufo SNMP 0.13.0 and 0.14.0 can return part
of a table and report no error when replies are large. See "Gufo and large
SNMPv3 replies" in [`docs/SNMP.md`](docs/SNMP.md).

## Validation results

All checks ran on the release tree in a networked Linux environment, after
`uv lock` and `uv sync --all-groups --locked`.

| Check | Exit | Result |
| --- | ---: | --- |
| `./scripts/check.sh` | 0 | Ruff, format, Ty, and pytest all pass |
| `ruff format --check .` | 0 | 157 files already formatted |
| `ty check` | 0 | all checks passed (0 diagnostics) |
| Full pytest (`-ra`), Python 3.15.3 | 0 | 1099 passed, 0 skipped, 0 failed |
| Full pytest (`-ra`), Python 3.14.4 | 0 | 1099 passed, 0 skipped, 0 failed |
| Full pytest (`-ra`), Python 3.13.18 | 0 | 1099 passed, 0 skipped, 0 failed |
| Python compilation (`src tests scripts tools`) | 0 | completed |
| Shell syntax (`scripts/*.sh`, `scripts/lrun-*`) | 0 | completed |
| `git diff --check` | 0 | completed |
| CLI `--version` and help for all entry points | 0 | `lldp-runner 0.40.1` |
| Website build with `--check` | 0 | 0 broken links |
| Upgrade from 0.40.0 in Ubuntu 26.04 | 0 | the steps of the guide, as printed |
| Full pytest in that installation, without git | 0 | 1093 passed, 6 skipped, 0 failed |
| `uv build` | 0 | sdist and wheel |

A separate reviewer read the changes before the release, and its findings are
fixed. 0.40.0 has completed a full production discovery. No live discovery was
run with 0.40.1. In the containers, the systemd commands ran against a stand-in.
The wait for a running discovery was tested against real systemd, with a test
unit of the same type.

## Tool environment

```text
Ubuntu 26.04.1 LTS (Linux 7.0.0-56-generic)
Python 3.15.3
uv 0.14.0
git 2.53.0
pytest 9.2.0
cryptography 51.0.1
pysnmp 7.1.38
gufo-snmp 0.14.0
ruff 0.17.8
ty 1.5.0
```

## Operator-side qualification

An installation on 0.40.0 needs no configuration change. From an earlier
release, follow "Maintaining the shared installation" in
[`docs/INSTALL.md`](docs/INSTALL.md), which includes the move to Python 3.15.
