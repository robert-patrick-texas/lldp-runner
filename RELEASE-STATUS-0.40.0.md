# LLDP-Runner 0.40.0 Release Status

**Release date:** 2026-12-30

**Release state:** Feature and fix release complete. Stacked and Aruba CX
switches now show their platform, SNMP can work inside a small path MTU, and the
release set moves to Python 3.15. `./scripts/check.sh` passes end to end.

## Source provenance

- Base release tag: `v0.39.1`
- Base commit: `8b220c7`
- Changes: `a2287f0`, `ff559f3`, `d4abb07`, `8220269`, `7f74a82`, `015076a`,
  `e9dfea2`, `b34328f`, `34416e9`, `a358f8b`, and the release commit
- Final release tag: `v0.40.0`
- Repository: <https://github.com/robert-patrick-texas/lldp-runner>

## 0.40.0 acceptance contract

### 1. Platform model of stacked switches — complete

In ENTITY-MIB mode `auto` or `brief`, a stack row without a model no longer
leaves the platform model blank. The model comes from the lowest-numbered member
that reports one. A model from `sysDescr` or the stack row still wins. Mode
`full` does the same when the chassis row it selects has no model. The top-level
serial number stays blank on purpose.

A replay of stored discovery data through the collector filled every missing
model and changed no other device.

### 2. Aruba CX recognition — complete

Aruba CX switches get manufacturer `HPE ANW`, their release from `sysDescr`, and
the revision fields in `auto` mode. A neighbor that describes itself as
`HPE ANW` matches the built-in `managed_manufacturers` list.

This changes what is queried: a site on the built-in list now queries every
`HPE ANW` neighbor that reports a bridge, router, or switch capability, except
access points.

### 3. SNMP path MTU — complete

`snmp.mtu` and `[[snmp.path_rules]]` limit table walks and GET requests on paths
below 1500 bytes. The default, 1500, adds no limit.

In a lab, a relay between LLDP-Runner and a net-snmp 5.9.4 agent dropped every
packet above 1400 bytes. At `mtu = 1400`, all walks and GET requests completed
with both backends, in SNMPv2c and SNMPv3. Without the setting they timed out.
IPv6 was checked by encoded size only.

### 4. Documentation build — complete

`scripts/md-to-html.sh` leaves out Markdown that git ignores, and stops when git
cannot answer.

### 5. Release metadata — complete

The application version is `0.40.0`. The constraints manifest moved to
`constraints/release-0.40.0.txt`, and the release test now rejects a leftover
`release-0.39.1.txt`.

## Machine-readable schema versions

Unchanged from 0.39.1:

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

The exact manifest is `constraints/release-0.40.0.txt`. Every pin is the newest
stable release on the release date. Nothing is held back.

## Known limitation

With SNMPv3, Gufo SNMP 0.13.0 and 0.14.0 can return part of a table and report
no error when replies are large. PySNMP, the default backend, reports an error.
See "Gufo and large SNMPv3 replies" in [`docs/SNMP.md`](docs/SNMP.md).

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
| CLI `--version` and help for all entry points | 0 | `lldp-runner 0.40.0` |
| SNMP lab, both backends | 0 | see section 3 |
| Shared install in Ubuntu 26.04, Python 3.15.3 | 0 | sync, config, and paths |
| Install with `UV_PYTHON=3.13` in Ubuntu 26.04 | 0 | lock, sync, run, launcher |
| `uv build` | 0 | sdist and wheel |

Not run: a live network discovery with this release, a real tunnel or IPv6 SNMP
request, and the service, operator-group, and permission steps of the Ubuntu
installation. No launcher or setup script changed since 0.39.1.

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

Install a managed Python 3.15 first, as [`docs/INSTALL.md`](docs/INSTALL.md)
describes, then run `uv lock` and `uv sync --all-groups --locked` with
`constraints/release-0.40.0.txt`. Existing configuration files stay valid.

- A site with its own `managed_manufacturers` list must add `HPE ANW` to have
  Aruba CX neighbors recognized by it.
- Check filters and `cdp_manufacturers` entries that name `Aruba`.
- For paths that drop large packets, set `snmp.mtu` or `[[snmp.path_rules]]`.
- The first `diff` against an older discovery reports the new manufacturer,
  model, version, and revision values as changes.
