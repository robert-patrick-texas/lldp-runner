"""The ``lrun-compare`` and ``lrun-device`` reports on saved runs."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from lldp_runner.config import AppConfig
from lldp_runner.inspection import InspectionResult, inspection_json
from lldp_runner.models import DeviceResult, NeighborObservation, SystemDetails, WorkerError

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _neighbor(
    name: str | None,
    local: str,
    *,
    chassis: str | None = None,
    protocols: tuple[str, ...] = ("lldp",),
) -> dict[str, Any]:
    """Return one saved neighbor. Discovery saves "unknown" when none was advertised."""

    return {
        "name": name or "unknown",
        "observed_name": name,
        "observed_addresses": [],
        "local_interface": local,
        "protocols": list(protocols),
        "details": {"chassis_id": chassis} if chassis else {},
        "last_seen": "2026-01-01T10:00:30+00:00",
    }


def _host(
    name: str,
    address: str,
    *,
    model: str | None = "C9300-48P",
    start: int = 20,
    neighbors: list[dict[str, Any]] | None = None,
    events: list[tuple[str, str]] | None = None,
    missing: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return one saved host with the fields that the reports read."""

    coverage = {
        table: {"status": "complete"} for table in ("system", "entity", "interfaces", "lldp")
    } | {table: {"status": status} for table, status in (missing or {}).items()}
    return {
        "preferred_name": name,
        "names": [name],
        "queried_as": address,
        "addresses": {"ipv4": [address], "ipv6": []},
        "state": "complete",
        "icmp": [{"timestamp": "2026-01-01T10:00:00+00:00"}],
        "system": {
            "manufacturer": "Cisco",
            "model": model,
            "version": "17.1",
            "serial_number": "SER1",
            "sys_uptime_ticks": 8_640_000 * 3,
            "stack_members": [],
        },
        "snmp": {
            "collection_coverage": coverage,
            "adaptive_sessions": [
                {
                    "target": address,
                    "initial_max_repetitions": start,
                    "effective_max_repetitions": start,
                    "events": [
                        {"table_name": table, "final_outcome": outcome, "category": "timeout"}
                        for table, outcome in events or []
                    ],
                }
            ],
        },
        "learned_neighbors": neighbors or [],
    }


def _failed(name: str, address: str) -> dict[str, Any]:
    """Return a host that never answered: discovery saves its sessions and timeouts."""

    host = _host(name, address, events=[("SYSTEM-MIB", "failed")], missing={"lldp": "failed"})
    return {**host, "state": "failed", "system": {}}


def _save(
    outputs: Path, run_id: str, hour: int, hosts: list[dict[str, Any]], *, status: str = "COMPLETED"
) -> None:
    """Write one run that took five minutes and ended at ``hour``."""

    folder = outputs / run_id
    folder.mkdir(parents=True)
    # A run that has not finished has no completion time.
    completed = f"2026-01-01T{hour:02d}:05:00+00:00" if status.startswith("COMPLETED") else None
    run = {"run_id": run_id, "status": status, "completed": completed}
    (folder / "run.json").write_text(json.dumps(run))
    document = {
        "discovery": {**run, "started": f"2026-01-01T{hour:02d}:00:00+00:00"},
        "hosts": hosts,
    }
    (folder / "discovery.json").write_text(json.dumps(document))


@pytest.fixture
def outputs(tmp_path: Path) -> Path:
    """Two finished runs, an unfinished one, and the ``latest`` link."""

    root = tmp_path / "outputs"
    core = [_neighbor("dist1.example.com", "Te1/1"), _neighbor("dist2.example.com", "Te1/2")]
    # The run ID that sorts last is the older run: only the completion time counts.
    _save(
        root,
        "run-z",
        10,
        [
            _host("core1.example.com", "192.0.2.1", neighbors=core),
            _host("gw1.example.com", "198.51.100.1", model=None),
            _host("old1.example.com", "192.0.2.9"),
        ],
    )
    _save(
        root,
        "run-a",
        12,
        [
            _host(
                "core1.example.com",
                "192.0.2.1",
                neighbors=[_neighbor("dist1.example.com", "Te1/1")],
                events=[("lldp", "failed"), ("lldp", "failed"), ("SYSTEM-MIB", "succeeded")],
                missing={"lldp": "timeout"},
            ),
            _host("gw1.example.com", "198.51.100.1", model="VG202XM", start=4),
            _failed("dead1.example.com", "192.0.2.8"),
        ],
    )
    _save(root, "running", 14, [], status="RUNNING")
    (root / "latest").symlink_to("run-a")
    return root


def _run(name: str, *args: object, scripts: Path = SCRIPTS) -> subprocess.CompletedProcess[str]:
    """Run one command as an operator does, without the project's packages."""

    env = {key: value for key, value in os.environ.items() if not key.startswith("LLDP_RUNNER")}
    return subprocess.run(
        [sys.executable, "-S", str(scripts / name), *map(str, args)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _cells(output: str, label: str) -> list[str]:
    """Return the columns after the first line that starts with ``label``."""

    line = next(line for line in output.splitlines() if line.strip().startswith(label))
    return line.strip()[len(label) :].split()


def test_compare_reports_the_two_newest_finished_runs(outputs: Path) -> None:
    result = _run("lrun-compare", "--outputs", outputs)

    assert (result.returncode, result.stderr) == (0, "")
    text = result.stdout
    assert text.split()[:3] == ["run-z", "run-a", "Change"]
    assert _cells(text, "Run time") == ["5:00", "5:00", "+0:00"]
    assert _cells(text, "Devices that answered") == ["3", "2", "-1"]
    assert _cells(text, "Devices that did not answer") == ["0", "1", "+1"]
    assert _cells(text, "Devices without a model") == ["1", "0", "-1"]
    assert _cells(text, "Devices missing table data") == ["0", "1", "+1"]
    # The device that never answered counts here and in the sessions.
    assert _cells(text, "Timeouts, first small request") == ["0", "2", "+2"]
    assert _cells(text, "Timeouts, larger requests") == ["0", "2", "+2"]
    assert _cells(text, "Sessions starting at 20 values") == ["3", "2", "-1"]
    assert _cells(text, "Sessions starting at 4 values") == ["0", "1", "+1"]
    assert "192.0.0.0/22" in text  # the network of the only device with a large timeout
    assert "lldp timeout" in text and "lldp failed x2" in text
    fewer = text.split("Devices with fewer neighbors")[1]
    assert _cells(fewer, "core1.example.com") == ["C9300-48P", "2", "1"]
    assert "old1.example.com" in text.split("Devices only in run-z")[1]


def test_compare_accepts_run_ids_in_any_order(outputs: Path) -> None:
    _save(outputs, "run-m", 11, [])

    assert _run("lrun-compare", "--outputs", outputs).stdout.split()[:2] == ["run-m", "run-a"]
    for runs in (["run-z"], ["run-a", "run-z"], ["run-z", "run-a"]):
        result = _run("lrun-compare", "--outputs", outputs, *runs)
        assert result.stdout.split()[:2] == ["run-z", "run-a"], runs


@pytest.mark.parametrize(
    ("runs", "message"),
    [
        (["nothing"], "no finished run nothing"),
        (["running"], "no finished run running"),
        (["run-a"], "choose two different runs"),
        (["run-a", "run-a"], "choose two different runs"),
        (["run-a", "run-z", "run-a"], "at most two runs"),
    ],
)
def test_compare_explains_a_wrong_choice(outputs: Path, runs: list[str], message: str) -> None:
    result = _run("lrun-compare", "--outputs", outputs, *runs)

    assert result.returncode == 2
    assert message in result.stderr
    assert "Traceback" not in result.stderr


def test_compare_uses_the_runs_that_diff_uses(outputs: Path) -> None:
    """A run at its device limit is finished, and an older run can lack run.json."""

    _save(outputs, "limit", 13, [], status="COMPLETED_LIMIT")
    for run_id, hour in (("bare", 14), ("odd", 15)):
        _save(outputs, run_id, hour, [])
    (outputs / "bare" / "run.json").unlink()
    (outputs / "odd" / "run.json").write_text('{"completed": "2026-01-01T15:05:00"}')  # no zone

    assert _run("lrun-compare", "--outputs", outputs).stdout.split()[:2] == ["bare", "odd"]
    text = _run("lrun-compare", "--outputs", outputs, "limit", "odd").stdout
    assert text.split()[:2] == ["limit", "odd"]


def test_compare_marks_a_resumed_run(outputs: Path) -> None:
    path = outputs / "run-a" / "run.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "invocations": [{}, {}]}))

    text = _run("lrun-compare", "--outputs", outputs).stdout

    assert _cells(text, "Run time") == ["5:00", "5:00", "resumed", "+0:00"]


def test_compare_names_a_device_that_stopped_answering(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    _save(root, "a", 10, [_host("core1.example.com", "192.0.2.1", neighbors=[_neighbor("x", "1")])])
    _save(root, "b", 11, [_failed("core1.example.com", "192.0.2.1")])

    text = _run("lrun-compare", "--outputs", root).stdout

    assert "core1.example.com" in text.split("Devices that stopped answering")[1]
    # Its neighbors are unknown, not gone.
    assert "Devices with fewer neighbors" not in text


def test_compare_pairs_devices_that_share_a_name(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    twins = [_host("sw1", "192.0.2.1"), _host("sw1", "192.0.2.2")]
    _save(root, "a", 10, twins)
    _save(root, "b", 11, twins[::-1])
    _save(root, "c", 12, twins[:1])

    assert "Devices only in" not in _run("lrun-compare", "--outputs", root, "a", "b").stdout
    text = _run("lrun-compare", "--outputs", root).stdout
    assert "Devices only in b" in text and "Devices only in c" not in text


def test_compare_limits_long_lists(outputs: Path) -> None:
    _save(outputs, "run-m", 13, [_host(f"sw{n}.example.com", f"192.0.2.{n}") for n in range(9)])

    text = _run("lrun-compare", "--outputs", outputs, "--top", 3).stdout

    assert "... and 6 more (use --top)" in text


def test_device_compares_saved_runs(outputs: Path) -> None:
    result = _run("lrun-device", "--outputs", outputs, "--saved-only", "CORE1")

    assert (result.returncode, result.stderr) == (0, "")
    text = result.stdout
    assert text.startswith("Device: core1.example.com\n")
    assert _cells(text, "Table lldp") == ["complete", "timeout"]
    assert _cells(text, "Neighbors") == ["2", "1"]
    assert "Neighbors that are the same in every answer: 1" in text
    assert _cells(text, "Te1/2") == ["dist2.example.com", "yes", "-"]


def _observed(
    name: str | None, local: str, *, chassis: str | None = None, protocol: str = "lldp"
) -> NeighborObservation:
    return NeighborObservation(
        protocol=protocol,
        local_interface=local,
        local_interface_raw=local,
        remote_name=name,
        remote_interface="Gi0/1",
        remote_interface_raw="Gi0/1",
        chassis_id=chassis,
    )


def _live(
    config: AppConfig,
    status: str,
    neighbors: list[NeighborObservation],
    *,
    errors: list[WorkerError] | None = None,
) -> str:
    """Return what ``lrun-get --json`` prints, built by the code that prints it."""

    answered = status in {"success", "partial"}
    device = DeviceResult(host_id=0, status="success" if answered else "failed")
    device.query_target = "192.0.2.1"
    if answered:
        device.system = SystemDetails(
            sys_name="core1", manufacturer="Cisco", model="C9300-48P", version="17.1"
        )
        device.neighbors = neighbors
        device.errors = errors or []
    result = InspectionResult(
        input_target="192.0.2.1",
        preferred_name="core1.example.com",
        names=["core1.example.com"],
        addresses=["192.0.2.1"],
        forward_dns=[],
        reverse_dns=[],
        dns_errors=[],
        policies=[],
        dry_run=False,
        status=status,
        device=device if status != "denied" else None,
        query_duration_ms=7400.0,
    )
    return json.dumps(inspection_json(config, result))


@pytest.fixture
def launchers(tmp_path: Path) -> Path:
    """A scripts folder whose launchers answer from ``answer.json``."""

    folder = tmp_path / "scripts"
    folder.mkdir()
    for name in ("lrun-compare", "lrun-device", "lrun_report.py"):
        shutil.copy(SCRIPTS / name, folder / name)
    (folder / "lrun-get").write_text(
        f'#!/bin/sh\necho "$@" > {tmp_path}/called\n'
        f"echo '### Checking a device'\ncat {tmp_path}/answer.json\n"
    )
    (folder / "lrun-paths").write_text(
        f'#!/bin/sh\necho \'{{"outputs_dir": "{tmp_path}/outputs"}}\'\n'
    )
    for name in ("lrun-get", "lrun-paths"):
        (folder / name).chmod(0o755)
    return folder


def test_device_adds_the_state_of_now(
    outputs: Path, launchers: Path, tmp_path: Path, config: AppConfig
) -> None:
    neighbors = [_observed("dist2", "Te1/2"), _observed("new1\x1b[2J", "Te1/3")]
    (tmp_path / "answer.json").write_text(_live(config, "success", neighbors))

    result = _run("lrun-device", "192.0.2.1", scripts=launchers)

    assert result.returncode == 0, result.stderr
    # The address that answered in the newest run is queried, not the typed text.
    assert (tmp_path / "called").read_text() == "--json 192.0.2.1\n"
    text = result.stdout
    assert text.splitlines()[2].split() == ["run-z", "run-a", "now"]
    assert _cells(text, "Name")[-1] == "core1"
    assert _cells(text, "Query time")[-2:] == ["7", "s"]
    assert _cells(text, "Neighbors") == ["2", "1", "2"]
    # A run can lack the domain of a neighbor; it is the same neighbor.
    assert _cells(text, "Te1/2")[-3:] == ["yes", "-", "yes"]
    assert "new1?[2J" in text and "\x1b" not in text
    assert "Query now" not in text
    assert not list(launchers.glob("__pycache__"))


def test_neighbors_match_by_name_or_chassis(
    tmp_path: Path, launchers: Path, config: AppConfig
) -> None:
    root = tmp_path / "outputs"
    both = ("cdp", "lldp")
    older = [
        _neighbor("dist1.example.com", "Te1/1", chassis="aa:01", protocols=both),
        _neighbor("dist2.example.com", "Te1/2", chassis="aa:02", protocols=both),
        _neighbor(None, "Te1/3", chassis="aa:03"),
        _neighbor("10.1.1.1", "Te1/4"),
    ]
    newer = [
        _neighbor("dist1", "Te1/1", protocols=("cdp",)),  # LLDP failed
        _neighbor(None, "Te1/2", chassis="AA:02"),  # CDP failed, and LLDP sent no name
        _neighbor(None, "Te1/3", chassis="aa:03"),
        _neighbor("10.2.2.2", "Te1/4"),
    ]
    _save(root, "a", 10, [_host("core1.example.com", "192.0.2.1", neighbors=older)])
    _save(root, "b", 11, [_host("core1.example.com", "192.0.2.1", neighbors=newer)])
    # A live record names a neighbor without a name by its chassis ID.
    now = [
        _observed("dist1.example.com", "Te1/1", chassis="aa:01"),
        _observed("dist2.example.com", "Te1/2", chassis="aa:02"),
        _observed(None, "Te1/3", chassis="aa:03"),
        _observed("10.2.2.2", "Te1/4"),
    ]
    (tmp_path / "answer.json").write_text(_live(config, "success", now))

    text = _run("lrun-device", "core1", scripts=launchers).stdout

    assert "Neighbors that are the same in every answer: 3" in text
    differ = [line.split() for line in text.split("Neighbors that differ")[1].splitlines()[3:]]
    assert differ == [
        ["Te1/4", "10.1.1.1", "yes", "-", "-"],
        ["Te1/4", "10.2.2.2", "-", "yes", "yes"],
    ]


@pytest.mark.parametrize("status", ["failed", "denied", "unresolved"])
def test_a_query_without_an_answer_does_not_look_like_lost_neighbors(
    outputs: Path, launchers: Path, tmp_path: Path, config: AppConfig, status: str
) -> None:
    (tmp_path / "answer.json").write_text(_live(config, status, []))

    text = _run("lrun-device", "core1", scripts=launchers).stdout

    assert f"Query now: state {status}" in text
    # Only the two saved runs are compared.
    assert _cells(text.split("Neighbors that differ")[1], "Local interface") == [
        *("Neighbor", "run-z", "run-a")
    ]


def test_a_table_that_fails_now_is_named_with_the_neighbors(
    outputs: Path, launchers: Path, tmp_path: Path, config: AppConfig
) -> None:
    errors = [
        WorkerError(table, category, "no data", "2026-01-01T12:00:00+00:00")
        for table, category in (("lldp", "timeout"), ("cdp", "unsupported_oid"))
    ]
    (tmp_path / "answer.json").write_text(_live(config, "success", [], errors=errors))

    text = _run("lrun-device", "core1", scripts=launchers).stdout

    assert _cells(text, "Table lldp")[-1] == "timeout"
    # A table that the device does not have loses nothing.
    assert _cells(text, "Table cdp")[-1] == "unsupported"
    assert "now can lack neighbors: lldp timeout\n" in text


def test_neighbors_with_one_name_and_two_chassis_stay_apart(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    twins = [_neighbor("ap", "Te1/1", chassis="aa:01"), _neighbor("ap", "Te1/1", chassis="aa:02")]
    _save(root, "a", 10, [_host("core1", "192.0.2.1", neighbors=twins)])
    _save(root, "b", 11, [_host("core1", "192.0.2.1", neighbors=twins[:1])])

    text = _run("lrun-device", "--outputs", root, "--saved-only", "core1").stdout

    assert _cells(text, "Neighbors") == ["2", "1"]
    assert _cells(text, "Te1/1") == ["ap", "yes", "-"]


def test_an_entry_with_name_and_chassis_connects_the_others(
    tmp_path: Path, launchers: Path, config: AppConfig
) -> None:
    root = tmp_path / "outputs"
    only_name, only_chassis = _neighbor("ap", "Te1/1"), _neighbor(None, "Te1/1", chassis="aa:01")
    _save(root, "a", 10, [_host("core1", "192.0.2.1", neighbors=[only_name])])
    _save(root, "b", 11, [_host("core1", "192.0.2.1", neighbors=[only_chassis])])
    now = [_observed("ap", "Te1/1", chassis="aa:01")]
    (tmp_path / "answer.json").write_text(_live(config, "success", now))

    text = _run("lrun-device", "core1", scripts=launchers).stdout

    assert "Neighbors that are the same in every answer: 1" in text
    assert "Neighbors that differ" not in text


def test_device_reports_a_failed_query(outputs: Path, launchers: Path) -> None:
    (launchers / "lrun-get").write_text(
        "#!/bin/sh\necho '### Checking'\n"
        "echo 'usage: x [-h]\nx: error: no SNMP credentials' >&2\nexit 2\n"
    )

    result = _run("lrun-device", "core1", scripts=launchers)

    assert result.returncode == 0
    assert "Query now: lrun-get failed: no SNMP credentials" in result.stdout
    assert _cells(result.stdout, "Neighbors") == ["2", "1"]


def test_ctrl_c_during_the_query_keeps_the_saved_report(outputs: Path, launchers: Path) -> None:
    (launchers / "lrun-get").write_text('#!/bin/sh\ntouch "$0.started"\nexec sleep 30\n')
    command = [sys.executable, "-S", str(launchers / "lrun-device"), "core1"]
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
        # A test run in the background ignores Ctrl-C, and its children would too.
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    deadline = time.monotonic() + 20
    while not (launchers / "lrun-get.started").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    os.killpg(process.pid, signal.SIGINT)  # as a terminal does
    stdout, stderr = process.communicate(timeout=20)

    assert process.returncode == 0
    assert "Query now: stopped before the device answered" in stdout
    assert _cells(stdout, "Neighbors") == ["2", "1"]
    assert "Traceback" not in stderr


def test_a_device_that_discovery_did_not_query_is_not_queried(
    outputs: Path, launchers: Path, tmp_path: Path
) -> None:
    host = _host("isp1.example.com", "203.0.113.1")
    _save(outputs, "run-m", 13, [host])  # An older run did query it.
    _save(outputs, "run-n", 14, [{**host, "state": "out_of_scope", "system": {}}])

    text = _run("lrun-device", "isp1", scripts=launchers).stdout

    assert "Query now: not queried, because discovery did not query it (out_of_scope)" in text
    assert not (tmp_path / "called").exists()


def test_a_device_gone_from_the_newer_run_is_not_replaced(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    core1, other = _host("core1.example.com", "192.0.2.1"), _host("core1b.example.com", "192.0.2.2")
    _save(root, "a", 10, [core1, other])
    _save(root, "b", 11, [other])

    # The short name fits core1 better than core1b, though only core1b is in the newer run.
    text = _run("lrun-device", "--outputs", root, "--saved-only", "core1").stdout

    assert text.startswith("Device: core1.example.com\n")
    assert _cells(text, "State") == ["complete", "not", "in", "this", "run"]
    assert "core1b" not in text


def test_a_device_wins_over_a_neighbor_with_its_short_name(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    core1 = _host("core1.example.com", "192.0.2.1")
    neighbor = {**_host("core1", ""), "state": "no_query", "system": {}}
    # The whole name of a neighbor is still better than the start of a device name.
    isp1 = {**_host("isp1.example.com", ""), "state": "out_of_scope", "system": {}}
    isp10 = _host("isp10.example.com", "192.0.2.10")
    _save(root, "a", 10, [neighbor, core1, isp10, isp1])
    _save(root, "b", 11, [core1, isp10, isp1])

    for wanted, state in (("core1", "complete"), ("isp1", "out_of_scope")):
        text = _run("lrun-device", "--outputs", root, "--saved-only", wanted).stdout
        assert text.startswith(f"Device: {wanted}.example.com\n")
        assert _cells(text, "State") == [state, state]


def test_a_device_that_changed_name_and_address_is_not_guessed(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    _save(root, "a", 10, [_failed("core1", "192.0.2.1")])
    _save(root, "b", 11, [_host("core1.example.com", "192.0.2.5")])

    result = _run("lrun-device", "--outputs", root, "--saved-only", "core1")

    assert (
        "2 devices match 'core1': core1 (192.0.2.1), core1.example.com (192.0.2.5)" in result.stderr
    )


def test_a_name_that_fits_another_device_in_each_run_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    _save(root, "a", 10, [_host("core1.example.com", "192.0.2.1")])
    _save(root, "b", 11, [_host("core2.example.com", "192.0.2.2")])

    result = _run("lrun-device", "--outputs", root, "--saved-only", "core")

    assert result.returncode == 2
    message = "2 devices match 'core': core1.example.com (192.0.2.1), core2.example.com (192.0.2.2)"
    assert message in result.stderr


def test_a_renamed_device_is_found_by_its_address(tmp_path: Path) -> None:
    root = tmp_path / "outputs"
    _save(root, "a", 10, [_host("old-name.example.com", "192.0.2.1")])
    _save(root, "b", 11, [_host("core1.example.com", "192.0.2.1")])

    text = _run("lrun-device", "--outputs", root, "--saved-only", "core1").stdout

    assert _cells(text, "State") == ["complete", "complete"]
    assert _cells(text, "Name") == ["old-name.example.com", "core1.example.com"]


@pytest.mark.parametrize(
    ("wanted", "found"),
    [("192.0.2.1", False), ("192.0.2.10", True), ("2001:DB8:0::1", True), ("192.0.2.77", True)],
)
def test_an_address_matches_only_itself(tmp_path: Path, wanted: str, found: bool) -> None:
    root = tmp_path / "outputs"
    host = _host("192.0.2.10", "192.0.2.10")
    host["addresses"]["ipv6"] = ["2001:db8::1"]
    # A neighbor can be known by an address that is only its name.
    named = {**_host("192.0.2.77", ""), "state": "unmanaged", "addresses": {}}
    _save(root, "a", 10, [host, named])
    _save(root, "b", 11, [host, named])

    result = _run("lrun-device", "--outputs", root, "--saved-only", wanted)

    assert (result.returncode == 0) is found
    assert ("no device matches" in result.stderr) is not found


@pytest.mark.parametrize(
    ("device", "message"),
    [("nothing", "no device matches 'nothing'"), ("sw", "2 devices match 'sw'")],
)
def test_device_explains_a_wrong_name(outputs: Path, device: str, message: str) -> None:
    hosts = [_host(f"sw{n}.example.com", f"192.0.2.{n}") for n in (1, 2)]
    _save(outputs, "run-m", 13, hosts)

    result = _run("lrun-device", "--outputs", outputs, "--saved-only", device)

    assert result.returncode == 2
    assert message in result.stderr
