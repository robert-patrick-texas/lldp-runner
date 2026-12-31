# LLDP-Runner 0.40.2 Release Status

**Release date:** 2026-12-31

**Release state:** Operator-tool release complete. Two reports help an operator
who adjusts settings: `lrun-compare` for two runs, and `lrun-device` for one
device. Discovery and outputs are unchanged from 0.40.0. `./scripts/check.sh`
passes end to end.

## Source provenance

- Base release tag: `v0.40.1`
- Base commit: `0a5e8f2`
- Changes: `e99ca1c`, and the release commit
- Final release tag: `v0.40.2`
- Repository: <https://github.com/robert-patrick-texas/lldp-runner>

## 0.40.2 acceptance contract

### 1. Comparison of two runs — complete

`scripts/lrun-compare` compares the two newest finished runs, or named ones. It
prints the totals with their change, and lists the networks with timeouts, the
devices that stopped answering, have missing data or have fewer neighbors, the
devices in only one run, and the models that take the most time.

### 2. One device in two runs and now — complete

`scripts/lrun-device` shows one device in both runs and queries it once, through
`lrun-get` with the configured credentials. `--saved-only` leaves the query out.
A device that discovery did not query is not queried here either.

### 3. Path MTU warning — complete

[`docs/SNMP.md`](docs/SNMP.md) warns that a path MTU below 1500 makes slow
devices take several times longer, and says how to tell which networks need it.

### 4. Behavior unchanged

No source module under `src/lldp_runner/` changed apart from the version. No
existing script, launcher, or example configuration changed.

### 5. Release metadata — complete

The application version is `0.40.2`. The constraints manifest moved to
`constraints/release-0.40.2.txt` with identical pins, and the release test now
rejects a leftover `release-0.40.1.txt`.

## Machine-readable schema versions

Unchanged from 0.40.1:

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

The exact manifest is `constraints/release-0.40.2.txt`. Every pin is still the
newest stable release on the release date. Nothing is held back.

## Known limitation

Unchanged from 0.40.1: with SNMPv3, Gufo SNMP 0.13.0 and 0.14.0 can return part
of a table and report no error when replies are large. See "Gufo and large
SNMPv3 replies" in [`docs/SNMP.md`](docs/SNMP.md).

## Validation results

All checks ran on the release tree in a networked Linux environment, after
`uv lock` and `uv sync --all-groups --locked`.

| Check | Exit | Result |
| --- | ---: | --- |
| `./scripts/check.sh` | 0 | Ruff, format, Ty, and pytest all pass |
| `ruff format --check .` | 0 | 159 files already formatted |
| `ty check` | 0 | all checks passed (0 diagnostics) |
| Full pytest (`-ra`), Python 3.15.3 | 0 | 1135 passed, 0 skipped, 0 failed |
| Full pytest (`-ra`), Python 3.14.4 | 0 | 1135 passed, 0 skipped, 0 failed |
| Full pytest (`-ra`), Python 3.13.18 | 0 | 1135 passed, 0 skipped, 0 failed |
| Python compilation (`src tests scripts tools`) | 0 | completed |
| Shell syntax of the Bash files in `scripts/` | 0 | completed |
| `git diff --check` | 0 | completed |
| CLI `--version` and help for all entry points | 0 | `lldp-runner 0.40.2` |
| Website build with `--check` | 0 | 0 broken links |
| Both reports on a real discovery, Python 3.12 and 3.15 | 0 | under 3 seconds each |
| Live query of `lrun-device`, net-snmp agent with LLDP neighbors | 0 | answered, and stopped |
| `uv build` | 0 | sdist and wheel |

A separate reviewer read the reports, and each later fix, before the release. 0.40.0, with the same
application code, runs in production. No live discovery was run with 0.40.2. The
upgrade steps of the installation guide are those tested for 0.40.1.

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

An installation on 0.40.0 or 0.40.1 needs no configuration change. From an
earlier release, follow "Maintaining the shared installation" in
[`docs/INSTALL.md`](docs/INSTALL.md), which includes the move to Python 3.15.
