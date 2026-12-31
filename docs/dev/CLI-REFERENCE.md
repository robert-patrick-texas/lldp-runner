# Commands and Scripts for Contributors

The operator-facing command reference is [`../CLI.md`](../CLI.md). This file
focuses on where command behavior is implemented and what contributors must
update.

## Main Python command families

- `lldp-runner run`: coordinator-driven recursive or seed-only discovery.
- `lldp-runner get-neighbors`: active one-device probe.
- `lldp-runner show-neighbors`: read-only discovery query.
- `lldp-runner diff`: compatibility and graph-aware cross-run comparison.
- `lldp-runner watch`, `status`, `pause`: running-state control and display.
- `lldp-runner clean`, `purge`: retention maintenance.
- `lldp-runner validate-config`, `paths`, `explain-target`: configuration and
  runtime-location diagnostics.

## Script launchers

- `lrun-run`, `lrun-seedrun`: common discovery launch patterns.
- `lrun-get`, `lrun-show`, `lrun-diff`, `lrun-watch`: short operator wrappers.
- `lrun-checkconfig`, `lrun-paths`, `lrun-explain`, `lrun-dryrun`:
  configuration review.
- `lrun-clean`, `lrun-purge`: retention actions.
- `lrun-compare`, `lrun-device`: reports on two saved runs, for troubleshooting.
  Both are small commands on top of `scripts/lrun_report.py`, which uses only
  the Python standard library.
- `lrun-bundle-diff`: selects two runs, creates a JSON diff, makes coherent
  SQLite backups, excludes WAL/SHM sidecars, and builds one review tar archive.
- `bootstrap.sh`, `shared-setup.sh`, `svc-setup.sh`, `svc-remove.sh`: deployment
  helpers.
- `check.sh`: local project checks.
- `tools/flat_graph_compare.py`: derives a flat host list from a
  `discovery.json` topology graph and compares it with `hosts[]`. It reports
  systems the graph merges or splits, host-field and neighbor differences, and
  host data that only the flat view carries. It reads files only and needs only
  the Python standard library; exit status 0 means the views agree.
- `tools/release_loc.py`: prints the Lines of Code table for a release tag's
  GitHub notes. It runs cloc on `git archive` of the tag, so only tracked
  first-party files are counted, and needs only the standard library.
- `tools/md2html/`: builds the documentation website and checks its links. See
  [`RELEASES.md`](RELEASES.md#documentation-site).
- `md-to-html.sh`: converts the documentation to flat HTML pages with pandoc,
  for a local web server.

## Change checklist

When a command or option changes, update:

1. `cli.py` parser and validation;
2. defaults/config/config-generation text where applicable;
3. launcher scripts;
4. operator help and [`docs/CLI.md`](../CLI.md);
5. README examples;
6. tests for parsing, behavior, and packaging; and
7. [`CHANGELOG.md`](../../CHANGELOG.md).
