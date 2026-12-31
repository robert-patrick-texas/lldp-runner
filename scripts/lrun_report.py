"""Reports behind ``lrun-compare`` and ``lrun-device``.

Both read the saved ``discovery.json`` files of finished runs. They need only the
Python standard library, so they work with the operating system's Python.
``lrun-device`` also queries the device once, through ``lrun-get``.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
TABLES = ("system", "entity", "interfaces", "lldp", "lldpv2", "cdp")
# The first request to a device is small, so a timeout there is not about size.
FIRST_REQUEST = "SYSTEM-MIB"
# In every other state, such as "timeout", the table returned nothing.
NOTHING_LOST = {"complete", "partial", "not_attempted", "unsupported"}
# A live error has other words than a saved run for a table that a device does not have.
UNSUPPORTED = {"unsupported_oid": "unsupported", "no_such_object": "unsupported"}
# Discovery queried these devices. A live query of any other could leave its scope.
QUERIED = {"complete", "failed"}


class ReportError(Exception):
    """A problem to show the operator without a traceback."""


@dataclass(frozen=True)
class Run:
    """One finished run in the outputs directory."""

    run_id: str
    completed: datetime
    path: Path
    resumed: bool


def clean(value: object) -> str:
    """Return device text without characters that could control the terminal."""

    return "".join(c if c.isprintable() else "?" for c in str(value))


def launcher_json(name: str, *args: str) -> dict[str, Any]:
    """Run a launcher beside this file and return the JSON document it prints.

    Args:
        name: Launcher file name, such as ``lrun-paths``.
        *args: Arguments for the launcher.

    Raises:
        ReportError: If the launcher is missing or prints no document.
    """

    try:
        result = subprocess.run(
            [str(SCRIPTS / name), *args], capture_output=True, text=True, check=False
        )
        # lrun-get prints a notice before the document.
        return json.loads(result.stdout[result.stdout.index("{") :])
    except OSError as exc:
        raise ReportError(f"cannot run {name}: {exc}") from exc
    except ValueError as exc:
        # The usage text comes before "error:", and only the error helps here.
        reason = " ".join(result.stderr.split()).split("error: ", 1)[-1]
        reason = reason or f"no result, exit status {result.returncode}"
        raise ReportError(f"{name} failed: {clean(reason)}") from exc


def run_manifest(folder: Path) -> Any:
    """Return ``run.json`` of one run."""

    return json.loads((folder / "run.json").read_bytes())


def metadata_start(folder: Path) -> Any:
    """Return the metadata at the start of ``discovery.json``, without reading the hosts."""

    with (folder / "discovery.json").open(encoding="utf-8") as handle:
        head = handle.read(1_000_000)
    return json.JSONDecoder().raw_decode(head, head.index("{", head.index('"discovery"')))[0]


def finished_run(folder: Path) -> Run | None:
    """Return the run in one folder, or ``None`` if it has not finished."""

    path = folder / "discovery.json"
    # An older run can lack a usable run.json.
    for read in (run_manifest, metadata_start):
        try:
            data = read(folder)
            completed = datetime.fromisoformat(data["completed"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if completed.tzinfo is not None and path.is_file():
            return Run(folder.name, completed, path, len(data.get("invocations") or []) > 1)
    return None


def finished_runs(outputs: Path) -> list[Run]:
    """Return finished runs by completion time, oldest first, as ``lrun-diff`` orders them."""

    try:
        folders = [entry for entry in outputs.iterdir() if not entry.is_symlink()]
    except OSError as exc:
        raise ReportError(f"cannot read the outputs directory: {exc}") from exc
    runs = [run for run in map(finished_run, folders) if run is not None]
    return sorted(runs, key=lambda run: (run.completed, run.run_id))


def select_runs(outputs: Path, wanted: Sequence[str]) -> tuple[Run, Run]:
    """Return the two runs to compare, older first.

    Args:
        outputs: Directory with one folder for each run.
        wanted: No run ID for the two newest runs, one to compare with the
            newest run, or two.

    Raises:
        ReportError: If there are not two different runs.
    """

    runs = finished_runs(outputs)
    by_id = {run.run_id: run for run in runs}
    missing = [name for name in wanted if name not in by_id]
    if missing:
        raise ReportError(f"no finished run {missing[0]} in {outputs}")
    if len(runs) < 2:
        raise ReportError(f"fewer than two finished runs in {outputs}")
    picked = {by_id[name] for name in wanted}
    if len(wanted) < 2:
        picked |= set(runs[-2:] if not wanted else runs[-1:])
    if len(picked) != 2:
        raise ReportError("choose two different runs")
    older, newer = sorted(picked, key=lambda run: (run.completed, run.run_id))
    return older, newer


def load(run: Run) -> dict[str, Any]:
    """Read one saved discovery."""

    try:
        with run.path.open(encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError) as exc:
        raise ReportError(f"cannot read {run.path}: {exc}") from exc


def print_table(rows: Iterable[Sequence[object]], *, indent: str = "") -> None:
    """Print rows in aligned columns. The first row is the heading."""

    text = [[clean(cell) for cell in row] for row in rows]
    widths = [max(len(row[i]) for row in text) for i in range(len(text[0]))]
    text.insert(1, ["-" * width for width in widths])
    for row in text:
        line = "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        print(f"{indent}{line}".rstrip())


def duration(seconds: float, *, sign: bool = False) -> str:
    """Return a time span such as ``4:23``, or ``-16:17`` for a change."""

    minutes, rest = divmod(round(abs(seconds)), 60)
    mark = ("-" if seconds < 0 else "+") if sign else ""
    return f"{mark}{minutes}:{rest:02d}"


def platform(host: dict[str, Any]) -> str:
    """Return the manufacturer, model, and version of one saved host."""

    system = host.get("system") or {}
    return " ".join(str(system[k]) for k in ("manufacturer", "model", "version") if system.get(k))


def sessions(host: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the SNMP sessions recorded for one host."""

    return (host.get("snmp") or {}).get("adaptive_sessions") or []


def timeouts(host: dict[str, Any]) -> list[tuple[str, str]]:
    """Return the table and the retry result of each timeout on one host."""

    return [
        (event["table_name"], event["final_outcome"] or "unknown")
        for session in sessions(host)
        for event in session["events"]
        if event["category"] == "timeout"
    ]


def missing_tables(host: dict[str, Any]) -> list[str]:
    """Return the tables whose collection ended without data, or with an error now."""

    coverage = (host.get("snmp") or {}).get("collection_coverage") or {}
    status = {table: item["status"] for table, item in coverage.items()}
    status.update(host.get("live_failed") or {})
    return [
        f"{table} {status[table]}"
        for table in TABLES
        if status.get(table, "complete") not in NOTHING_LOST
    ]


def state_of(host: dict[str, Any]) -> str:
    """Return the state of one saved or live record in lower case."""

    return str(host.get("state") or "unknown").lower()


def is_address(text: str) -> bool:
    """Return whether the text is an IP address."""

    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


@dataclass
class Neighbor:
    """One neighbor of a device, with the positions of the records that have it."""

    name: str
    chassis: str
    text: str
    found: set[int]


def neighbor_rows(hosts: Sequence[dict[str, Any] | None]) -> list[tuple[str, Neighbor]]:
    """Return each neighbor of the given records with its local interface.

    On one local interface, the chassis ID tells whether two entries are the same
    neighbor. When one of them has none, the advertised name without its domain does.
    So a neighbor stays the same when only LLDP or only CDP saw it.

    Args:
        hosts: Records of one device; ``None`` where a run does not have it.
    """

    entries: list[tuple[str, Neighbor]] = []
    for position, host in enumerate(hosts):
        for item in (host or {}).get("learned_neighbors") or []:
            name = str(item.get("observed_name") or "")
            chassis = str((item.get("details") or {}).get("chassis_id") or "")
            if not name and not chassis:
                name = min(item.get("observed_addresses") or ["unknown"])
            short = name if is_address(name) else name.split(".")[0]
            entry = Neighbor(short.casefold(), chassis.casefold(), name or chassis, {position})
            entries.append((str(item.get("local_interface") or "?"), entry))

    known: dict[str, list[Neighbor]] = defaultdict(list)
    # Entries with both marks come first: they connect those that have only one.
    for local, entry in sorted(entries, key=lambda e: not (e[1].name and e[1].chassis)):
        for other in known[local]:
            if entry.chassis and other.chassis:
                same = entry.chassis == other.chassis
            else:
                same = bool(entry.name) and entry.name == other.name
            if same:
                other.found |= entry.found
                break
        else:
            known[local].append(entry)
    return [
        (local, entry)
        for local, found in sorted(known.items())
        for entry in sorted(found, key=lambda entry: entry.text)
    ]


def counted(items: Iterable[str]) -> str:
    """Join equal items with a count, such as ``lldp failed x2, cdp succeeded``."""

    return ", ".join(
        name + (f" x{count}" if count > 1 else "") for name, count in Counter(items).items()
    )


# --------------------------------------------------------------------------- compare


@dataclass
class Device:
    """What ``lrun-compare`` keeps of one queried device."""

    name: str
    address: str
    network: str
    model: str
    answered: bool
    has_model: bool
    start: int
    neighbors: int
    small: int
    large: list[tuple[str, str]]
    missing: list[str]
    seconds: float | None


@dataclass
class Summary:
    """What ``lrun-compare`` keeps of one run."""

    run_id: str
    completed: str
    seconds: float
    resumed: bool
    starts: Counter[int]
    devices: list[Device]


def paired(older: Summary, newer: Summary) -> list[dict[tuple[str, str], Device]]:
    """Return the devices of both runs under keys that are equal for the same device.

    A device is known by its name. Where two devices of a run share one, the address
    tells them apart in both runs.
    """

    names = [Counter(device.name.casefold() for device in run.devices) for run in (older, newer)]

    def key(device: Device) -> tuple[str, str]:
        name = device.name.casefold()
        return (name, device.address if max(count[name] for count in names) > 1 else "")

    return [{key(device): device for device in run.devices} for run in (older, newer)]


def network_of(address: str, prefix: int) -> str:
    """Return the network of one address: ``prefix`` for IPv4, /48 for IPv6."""

    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return "unknown"
    size = prefix if ip.version == 4 else 48
    return str(ipaddress.ip_network((ip, size), strict=False))


def query_seconds(host: dict[str, Any]) -> float | None:
    """Return the time from the first ping to the last saved neighbor.

    A device without neighbors has no recorded end, so it has no value.
    """

    begin = [probe["timestamp"] for probe in host.get("icmp") or [] if probe.get("timestamp")]
    learned = host.get("learned_neighbors") or []
    end = [item["last_seen"] for item in learned if item.get("last_seen")]
    if not begin or not end:
        return None
    first = min(map(datetime.fromisoformat, begin))
    return (max(map(datetime.fromisoformat, end)) - first).total_seconds()


def summarize(document: dict[str, Any], prefix: int, *, resumed: bool = False) -> Summary:
    """Reduce one saved discovery to the values that ``lrun-compare`` prints."""

    run = document["discovery"]
    started, completed = (datetime.fromisoformat(run[key]) for key in ("started", "completed"))
    hosts = [host for host in document["hosts"] if state_of(host) in QUERIED]
    starts: Counter[int] = Counter()
    devices = []
    for host in hosts:
        used = sessions(host)
        starts.update(session["initial_max_repetitions"] for session in used)
        events = timeouts(host)
        address = str(used[-1]["target"] if used else host.get("queried_as") or "")
        system = host.get("system") or {}
        device = Device(
            name=str(host["preferred_name"]),
            address=address,
            network=network_of(address, prefix),
            model=system.get("model") or system.get("manufacturer") or "unknown",
            answered=bool(system),
            has_model=bool(system.get("model")),
            start=min((session["initial_max_repetitions"] for session in used), default=0),
            neighbors=len(neighbor_rows([host])),
            small=sum(table == FIRST_REQUEST for table, _ in events),
            large=[event for event in events if event[0] != FIRST_REQUEST],
            missing=missing_tables(host) if system else [],
            seconds=query_seconds(host),
        )
        devices.append(device)
    return Summary(
        run_id=run["run_id"],
        completed=completed.strftime("%Y-%m-%d %H:%M"),
        seconds=(completed - started).total_seconds(),
        resumed=resumed,
        starts=starts,
        devices=devices,
    )


def print_totals(older: Summary, newer: Summary) -> None:
    """Print the totals of both runs and the change between them."""

    def count(test: Callable[[Device], int]) -> tuple[int, int]:
        return (
            sum(test(device) for device in older.devices),
            sum(test(device) for device in newer.devices),
        )

    rows: list[tuple[str, int, int]] = [
        ("Devices that answered", *count(lambda d: d.answered)),
        ("Devices that did not answer", *count(lambda d: not d.answered)),
        ("Devices without a model", *count(lambda d: d.answered and not d.has_model)),
        ("Devices missing table data", *count(lambda d: bool(d.missing))),
        ("Timeouts, first small request", *count(lambda d: d.small)),
        ("Timeouts, larger requests", *count(lambda d: len(d.large))),
    ]
    rows += [
        (f"Sessions starting at {size} values", older.starts[size], newer.starts[size])
        for size in sorted(older.starts | newer.starts, reverse=True)
    ]
    print_table(
        [
            ("", older.run_id, newer.run_id, "Change"),
            ("Completed", older.completed, newer.completed, ""),
            (
                "Run time",
                *(duration(s.seconds) + (" resumed" if s.resumed else "") for s in (older, newer)),
                duration(newer.seconds - older.seconds, sign=True),
            ),
            *((name, a, b, f"{b - a:+d}" if a != b else "") for name, a, b in rows),
        ]
    )


def print_limited(title: str, rows: list[tuple[object, ...]], top: int) -> None:
    """Print a section: its title, a table of at most ``top`` rows, and the rest as a count.

    Args:
        title: Section title.
        rows: Heading row followed by the data rows, most important first.
        top: Largest number of data rows to print.
    """

    if len(rows) == 1:
        return
    print(f"\n{title}")
    print_table(rows[: top + 1], indent="  ")
    if len(rows) > top + 1:
        print(f"  ... and {len(rows) - top - 1} more (use --top)")


def print_comparison(older: Summary, newer: Summary, top: int) -> None:
    """Print everything that ``lrun-compare`` shows for two runs."""

    print_totals(older, newer)

    size = Counter(device.network for device in newer.devices)
    before = Counter(device.network for device in older.devices if device.large)
    after = Counter(device.network for device in newer.devices if device.large)
    starts: dict[str, set[int]] = defaultdict(set)
    for device in newer.devices:
        starts[device.network].add(device.start)
    networks = sorted(before | after, key=lambda n: (-after[n], -before[n], n))
    print_limited(
        "Networks with timeouts on larger requests (devices)",
        [
            ("Network", "Devices", "Start values", older.run_id, newer.run_id),
            *(
                (n, size[n], ",".join(map(str, sorted(starts[n]))), before[n], after[n])
                for n in networks
            ),
        ],
        top,
    )

    old, new = paired(older, newer)
    both = [(old[key], new[key]) for key in old.keys() & new.keys()]
    silent = sorted((b for a, b in both if a.answered and not b.answered), key=lambda d: d.name)
    print_limited(
        "Devices that stopped answering",
        [("Device", "Address"), *((device.name, device.address) for device in silent)],
        top,
    )

    answered = [device for device in newer.devices if device.answered]
    troubled = [device for device in answered if device.missing or device.large]
    troubled.sort(key=lambda device: (-len(device.missing), -len(device.large), device.name))
    print_limited(
        f"Devices with missing data or timeouts on larger requests in {newer.run_id}",
        [
            ("Device", "Address", "Model", "Start", "Missing", "Timeouts and retry result"),
            *(
                (
                    device.name,
                    device.address,
                    device.model,
                    device.start,
                    ", ".join(device.missing) or "-",
                    counted(f"{table} {outcome}" for table, outcome in device.large) or "-",
                )
                for device in troubled
            ),
        ],
        top,
    )

    fewer = [(a, b) for a, b in both if b.answered and b.neighbors < a.neighbors]
    fewer.sort(key=lambda pair: (pair[1].neighbors - pair[0].neighbors, pair[1].name))
    print_limited(
        "Devices with fewer neighbors",
        [
            ("Device", "Model", older.run_id, newer.run_id),
            *((b.name, b.model, a.neighbors, b.neighbors) for a, b in fewer),
        ],
        top,
    )

    for title, here, there in (
        (f"Devices only in {older.run_id}", old, new),
        (f"Devices only in {newer.run_id}", new, old),
    ):
        only = sorted((here[key] for key in here.keys() - there), key=lambda device: device.name)
        print_limited(
            title,
            [("Device", "Address", "Model"), *((d.name, d.address, d.model) for d in only)],
            top,
        )

    times: dict[str, tuple[list[float], list[float]]] = defaultdict(lambda: ([], []))
    for side, summary in enumerate((older, newer)):
        for device in summary.devices:
            if device.seconds is not None:
                times[device.model][side].append(device.seconds)
    slowest = sorted(times.items(), key=lambda item: -max(map(sum, item[1])))
    print_limited(
        "Models that take the most time (median seconds for one device)",
        [
            ("Model", "Devices", older.run_id, newer.run_id),
            *(
                (model, max(len(a), len(b)), *(round(median(v)) if v else "-" for v in (a, b)))
                for model, (a, b) in slowest
            ),
        ],
        top,
    )


# ---------------------------------------------------------------------------- device


def matching(
    document: dict[str, Any], wanted: str
) -> tuple[tuple[bool, bool], list[dict[str, Any]]]:
    """Return the hosts that a name or an address matches best, and how well.

    A whole name, with or without its domain, is better than the start of one. Then a
    device that discovery queried is better than a neighbor that shares its name. An
    address must match exactly.

    Args:
        document: Saved discovery.
        wanted: Device name, the start of one, or an address.

    Returns:
        Whether only the start of a name matched, and whether discovery left the hosts
        unqueried, so a smaller value is a better match; and the hosts.
    """

    matches: dict[tuple[bool, bool, bool], list[dict[str, Any]]] = defaultdict(list)
    text = str(ipaddress.ip_address(wanted)) if is_address(wanted) else wanted.casefold()
    for host in document["hosts"]:
        name = str(host["preferred_name"]).casefold()
        names = {name, *(str(other).casefold() for other in host.get("names") or [])}
        if is_address(wanted):
            listed = [a for group in (host.get("addresses") or {}).values() for a in group]
            listed += [str(host.get("queried_as") or ""), *names]
            names = {str(ipaddress.ip_address(a)) for a in listed if is_address(a)}
            exact, short, start = text in names, False, False
        else:
            exact = text in names
            short = any(other.split(".")[0] == text for other in names)
            start = name.startswith(text)
        if exact or short or start:
            only_start = not (exact or short)
            matches[only_start, state_of(host) not in QUERIED, not exact].append(host)
    best = min(matches, default=(True, True, True))
    return best[:2], matches[best]


def likeness(host: dict[str, Any], other: dict[str, Any]) -> int:
    """Return 0 for two different devices, or more for an equal queried address and name."""

    same_name = str(host["preferred_name"]).casefold() == str(other["preferred_name"]).casefold()
    address = host.get("queried_as")
    return 2 * same_name + (bool(address) and address == other.get("queried_as"))


def same_device(document: dict[str, Any], known: dict[str, Any]) -> dict[str, Any] | None:
    """Return the host of another run that is the same device as ``known``."""

    related = [host for host in document["hosts"] if likeness(host, known)]
    if not related:
        return None
    return max(related, key=lambda host: (state_of(host) in QUERIED, likeness(host, known)))


def pick_device(older: Run, newer: Run, wanted: str) -> list[dict[str, Any] | None]:
    """Return one device from both runs, older first.

    The best match of both runs counts. So a device that is gone from the newer run is
    not replaced by another one with a similar name.

    Raises:
        ReportError: If the text matches no device, or more than one.
    """

    # One document at a time: a large file needs much memory.
    rank, latest = matching(load(newer), wanted)
    document = load(older)
    old_rank, before = matching(document, wanted)
    if old_rank < rank:
        latest = []
    elif old_rank > rank:
        before = []
    gone = [host for host in before if not any(likeness(host, other) for other in latest)]
    found = latest + gone
    if not found:
        raise ReportError(f"no device matches {wanted!r} in these runs")
    if len(found) > 1:
        names = sorted(
            clean(f"{host['preferred_name']} ({host.get('queried_as') or 'no address'})")
            for host in found
        )
        raise ReportError(f"{len(found)} devices match {wanted!r}: {', '.join(names[:8])}")
    known = found[0]
    if any(host is known for host in latest):
        return [same_device(document, known), known]
    del document
    return [known, same_device(load(newer), known)]


def live_device(target: str) -> dict[str, Any]:
    """Query one device now and return it in the shape of a saved host."""

    document = launcher_json("lrun-get", "--json", target)
    try:
        host = document["host"]
        host["live_errors"] = [str(error.get("message")) for error in document["errors"]]
        host["live_failed"] = {
            error.get("operation"): UNSUPPORTED.get(error.get("category"), error.get("category"))
            for error in document["errors"]
        }
        # A refused or unanswered query can come back without an error entry.
        if state_of(host) != "complete":
            host["live_errors"].insert(0, f"state {state_of(host)}")
        host["live_seconds"] = (document["inspection"]["timings_ms"]["query"] or 0) / 1000
    except (KeyError, TypeError) as exc:
        raise ReportError("lrun-get did not return a device record") from exc
    return host


def device_rows(host: dict[str, Any] | None) -> dict[str, str]:
    """Return the values that ``lrun-device`` prints for one record of a device."""

    if host is None:
        return {"State": "not in this run"}
    system = host.get("system") or {}
    used = sessions(host)
    coverage = (host.get("snmp") or {}).get("collection_coverage") or {}
    metrics = (host.get("snmp") or {}).get("collection_metrics") or {}
    failed = host.get("live_failed") or {}
    rows = {
        # The name that the device reports shows when an address moved to another device.
        "Name": str(host.get("snmp_sysname") or host["preferred_name"]),
        "State": state_of(host),
        "Address": str(host.get("queried_as") or "-"),
        "Platform": platform(host) or "-",
        "Serial": str(system.get("serial_number") or "-"),
        "Stack members": str(len(system.get("stack_members") or [])),
    }
    ticks = system.get("sys_uptime_ticks")
    rows["Uptime"] = f"{ticks // 8_640_000} days" if ticks is not None else "-"
    seconds = host["live_seconds"] if "live_seconds" in host else query_seconds(host)
    rows["Query time"] = f"{seconds:.0f} s" if seconds is not None else "-"
    # Saved runs also keep sessions of other addresses or credentials; the last one worked.
    if used:
        first, last = used[-1]["initial_max_repetitions"], used[-1]["effective_max_repetitions"]
        rows["Values per request"] = f"{first}" if first == last else f"{first}, then {last}"
    rows["Timeouts"] = counted(f"{table} {outcome}" for table, outcome in timeouts(host)) or "none"
    rows["Neighbors"] = str(len(neighbor_rows([host])))
    for table in TABLES:
        if table in coverage:
            rows[f"Table {table}"] = coverage[table]["status"]
        elif table in metrics or table in failed:
            values = f"{metrics[table]['objects']} values" if table in metrics else ""
            rows[f"Table {table}"] = ", ".join(filter(None, (values, failed.get(table))))
    return rows


def print_device(columns: list[tuple[str, dict[str, Any] | None]]) -> None:
    """Print one device as it was in each run and as it is now.

    Args:
        columns: Heading and record for each run, oldest first.
    """

    records = [device_rows(host) for _, host in columns]
    used = {name for record in records for name in record}
    tables = [name for name in (f"Table {table}" for table in TABLES) if name in used]
    names = [name for name in dict.fromkeys(n for r in records for n in r) if name not in tables]
    print_table(
        [
            ("", *(heading for heading, _ in columns)),
            *((name, *(record.get(name, "-") for record in records)) for name in names + tables),
        ]
    )

    # Without an answer, the neighbors are unknown, not gone.
    answered = [
        (heading, host) for heading, host in columns if host is not None and host.get("system")
    ]
    if len(answered) < 2:
        return
    rows = neighbor_rows([host for _, host in answered])
    changed = [row for row in rows if len(row[1].found) < len(answered)]
    print(f"\nNeighbors that are the same in every answer: {len(rows) - len(changed)}")
    if changed:
        print("\nNeighbors that differ")
        print_table(
            [
                ("Local interface", "Neighbor", *(heading for heading, _ in answered)),
                *(
                    (local, n.text, *("yes" if i in n.found else "-" for i in range(len(answered))))
                    for local, n in changed
                ),
            ],
            indent="  ",
        )
        for heading, host in answered:
            missing = [item for item in missing_tables(host) if item.startswith(("lldp", "cdp"))]
            if missing:
                print(f"  {heading} can lack neighbors: {', '.join(missing)}")


# --------------------------------------------------------------------- command lines


OUTPUTS_HELP = (
    "outputs directory of the runs (default: LLDP_RUNNER_OUTPUTS_DIR, or the configured one)"
)


def outputs_directory(option: str | None) -> Path:
    """Return the outputs directory: the option, the environment, or ``lrun-paths``."""

    chosen = option or os.environ.get("LLDP_RUNNER_OUTPUTS_DIR")
    if not chosen:
        chosen = launcher_json("lrun-paths", "--json")["outputs_dir"]
    return Path(chosen)


def run_report(report: Callable[[], None]) -> int:
    """Run a report and turn an expected problem into a message and exit status 2."""

    try:
        report()
        sys.stdout.flush()
    except ReportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        # The reader, such as "head", closed the pipe. Keep Python from reporting it again.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except KeyboardInterrupt:
        print("Stopped.", file=sys.stderr)
        return 130
    return 0


def compare_main(argv: Sequence[str] | None = None) -> int:
    """Run ``lrun-compare``.

    Args:
        argv: Command-line arguments, or ``None`` for those of the process.

    Returns:
        0 after a report, or 2 when it could not be made.
    """

    parser = argparse.ArgumentParser(
        prog="lrun-compare",
        description="Compare the key results of two discovery runs, such as before and after "
        "a change to the settings. Without a run ID, it compares the two newest runs.",
    )
    parser.add_argument(
        "runs", metavar="RUNID", nargs="*", help="one run to compare with the newest, or two runs"
    )
    parser.add_argument("--top", type=int, default=10, help="rows in each list (default: 10)")
    parser.add_argument(
        "--prefix",
        type=int,
        default=22,
        choices=range(8, 33),
        metavar="8-32",
        help="IPv4 prefix length that groups devices into networks (default: 22)",
    )
    parser.add_argument("--outputs", metavar="DIR", help=OUTPUTS_HELP)
    args = parser.parse_args(argv)
    if len(args.runs) > 2:
        parser.error("name at most two runs")
    if args.top < 1:
        parser.error("--top must be at least 1")

    def report() -> None:
        # Reduce each run before the next is read: a large file needs much memory.
        older, newer = (
            summarize(load(run), args.prefix, resumed=run.resumed)
            for run in select_runs(outputs_directory(args.outputs), args.runs)
        )
        print_comparison(older, newer, args.top)

    return run_report(report)


def device_main(argv: Sequence[str] | None = None) -> int:
    """Run ``lrun-device``.

    Args:
        argv: Command-line arguments, or ``None`` for those of the process.

    Returns:
        0 after a report, or 2 when it could not be made.
    """

    parser = argparse.ArgumentParser(
        prog="lrun-device",
        description="Show one device in two discovery runs and as it answers now. Without a "
        "run ID, it uses the two newest runs.",
    )
    parser.add_argument("device", metavar="DEVICE", help="name, start of a name, or address")
    parser.add_argument(
        "runs", metavar="RUNID", nargs="*", help="one run to compare with the newest, or two runs"
    )
    parser.add_argument(
        "--saved-only", action="store_true", help="do not query the device; use only saved runs"
    )
    parser.add_argument("--outputs", metavar="DIR", help=OUTPUTS_HELP)
    args = parser.parse_args(argv)
    if len(args.runs) > 2:
        parser.error("name at most two runs")

    def report() -> None:
        runs = select_runs(outputs_directory(args.outputs), args.runs)
        saved = pick_device(*runs, args.device)
        known = [host for host in saved if host is not None]
        columns = [(run.run_id, host) for run, host in zip(runs, saved, strict=True)]
        newest = known[-1]
        print(f"Device: {clean(newest['preferred_name'])}\n", flush=True)
        problem = ""
        if args.saved_only:
            pass
        elif state_of(newest) not in QUERIED:
            problem = f"not queried, because discovery did not query it ({state_of(newest)})"
        else:
            addresses = [host["queried_as"] for host in known if host.get("queried_as")]
            target = addresses[-1] if addresses else newest["preferred_name"]
            print(f"Querying {clean(target)} (Ctrl-C to skip) ...", file=sys.stderr)
            try:
                live = live_device(target)
                columns.append(("now", live))
                # One cause is often reported once for each table.
                problem = "; ".join(dict.fromkeys(live["live_errors"]))
            except ReportError as exc:
                problem = str(exc)
            except KeyboardInterrupt:
                problem = "stopped before the device answered"
        print_device(columns)
        if problem:
            print(f"\nQuery now: {clean(problem)}")

    return run_report(report)
