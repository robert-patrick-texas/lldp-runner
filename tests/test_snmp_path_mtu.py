"""Per-network SNMP path MTU: configuration, matching, and request limits."""

from __future__ import annotations

import re
import tomllib
from itertools import pairwise
from pathlib import Path

import pytest
from pyasn1.codec.ber import encoder
from pysnmp.proto.api import v2c

from lldp_runner.config import AppConfig, ConfigError, load_config
from lldp_runner.snmp import create_adaptive_snmp_state
from lldp_runner.snmp.resilience import AdaptiveSnmpState, values_per_message

SNMP_GUIDE = Path(__file__).resolve().parents[1] / "docs" / "SNMP.md"


def _load(config_file: Path, snmp_toml: str) -> AppConfig:
    """Load the shared test configuration plus one fragment of SNMP settings."""

    fragment = config_file.parent / "conf.d" / "mtu.toml"
    fragment.parent.mkdir(exist_ok=True)
    fragment.write_text(snmp_toml, encoding="utf-8")
    return load_config(config_file)


def _limits(config: AppConfig, address: str) -> tuple[int, int | None]:
    """Return the walk and GET limits used for one device address."""

    state: AdaptiveSnmpState = create_adaptive_snmp_state(config, address)
    return state.max_repetitions, state.max_get_oids


def _guide_section() -> str:
    """Return the path MTU section of the SNMP guide."""

    text = SNMP_GUIDE.read_text(encoding="utf-8")
    return text.split("## Paths with a small MTU", 1)[1].split("\n## ", 1)[0]


def test_default_mtu_is_1500_and_adds_no_limit(config_file: Path) -> None:
    config = load_config(config_file)

    assert config.snmp.mtu == 1500
    assert config.snmp.path_rules == []
    assert _limits(config, "192.0.2.10") == (config.snmp.max_repetitions, None)


@pytest.mark.parametrize(
    ("mtu", "values"),
    [(576, 1), (1280, 3), (1400, 4), (1499, 4), (1500, None), (9000, None)],
)
def test_values_per_message(mtu: int, values: int | None) -> None:
    assert values_per_message(mtu) == values


@pytest.mark.parametrize("mtu", [576, 1000, 1280, 1384, 1400, 1450, 1499])
def test_largest_v2c_reply_fits_the_mtu_over_ipv6(mtu: int) -> None:
    """The worst case is a full reply of 255-byte texts with long identifiers."""

    values = values_per_message(mtu)
    assert values is not None
    # lldpV2RemSysDesc with the largest time mark, interface, and remote index.
    oid = (1, 3, 111, 2, 802, 1, 1, 13, 1, 4, 1, 1, 11, 2**32 - 1, 2**31 - 1, 4096, 2**31 - 1)
    pdu = v2c.GetResponsePDU()
    v2c.apiPDU.set_defaults(pdu)
    v2c.apiPDU.set_varbinds(pdu, [(oid, v2c.OctetString("x" * 255))] * values)
    message = v2c.Message()
    v2c.apiMessage.set_defaults(message)
    v2c.apiMessage.set_community(message, "c" * 32)
    v2c.apiMessage.set_pdu(message, pdu)

    assert len(encoder.encode(message)) + 48 <= mtu


def test_low_default_with_full_size_networks(config_file: Path) -> None:
    """The administrator lowers the default and exempts networks on the LAN."""

    config = _load(
        config_file,
        "[snmp]\nmtu = 1400\n\n"
        '[[snmp.path_rules]]\nnetworks = ["192.0.2.0/24", "2001:db8:10::/48"]\nmtu = 1500\n',
    )
    full = config.snmp.max_repetitions

    assert _limits(config, "192.0.2.10") == (full, None)
    assert _limits(config, "2001:db8:10::1") == (full, None)
    assert _limits(config, "198.51.100.10") == (4, 4)
    assert _limits(config, "2001:db8:20::1") == (4, 4)


def test_full_size_default_with_low_mtu_networks(config_file: Path) -> None:
    """The administrator keeps the default and names the networks behind tunnels."""

    config = _load(
        config_file,
        '[[snmp.path_rules]]\nnetworks = ["198.51.100.0/24", "203.0.113.0/24"]\nmtu = 1400\n',
    )
    full = config.snmp.max_repetitions

    assert _limits(config, "198.51.100.10") == (4, 4)
    assert _limits(config, "203.0.113.10") == (4, 4)
    assert _limits(config, "192.0.2.10") == (full, None)
    assert _limits(config, "2001:db8::1") == (full, None)


def test_guide_shows_both_examples_and_they_work(config_file: Path) -> None:
    examples = re.findall(r"```toml\n(.*?)```", _guide_section(), re.DOTALL)

    assert [tomllib.loads(text)["snmp"]["mtu"] for text in examples] == [1500, 1400]
    named_low = _load(config_file, examples[0])
    assert _limits(named_low, "198.51.100.10") == (4, 4)
    assert _limits(named_low, "192.0.2.10")[1] is None
    named_full = _load(config_file, examples[1])
    assert _limits(named_full, "192.0.2.10")[1] is None
    assert _limits(named_full, "198.51.100.10") == (4, 4)


@pytest.mark.parametrize("wide_first", [True, False])
def test_most_specific_network_wins_in_any_order(config_file: Path, wide_first: bool) -> None:
    rules = [
        '[[snmp.path_rules]]\nnetwork = "198.51.100.0/24"\nmtu = 1400\n',
        '[[snmp.path_rules]]\nnetwork = "198.51.100.128/25"\nmtu = 1300\n',
    ]
    config = _load(config_file, "\n".join(rules if wide_first else rules[::-1]))

    assert _limits(config, "198.51.100.10") == (4, 4)
    assert _limits(config, "198.51.100.200") == (3, 3)


def test_first_rule_wins_for_the_same_network(config_file: Path) -> None:
    """A conf.d rule loads before the primary file's rule for the same network."""

    rule = '[[snmp.path_rules]]\nnetwork = "198.51.100.0/24"\nmtu = {}\n'
    config_file.write_text(
        config_file.read_text(encoding="utf-8") + "\n" + rule.format(1300), encoding="utf-8"
    )

    config = _load(config_file, rule.format(1400))

    assert [item.mtu for item in config.snmp.path_rules] == [1400, 1300]
    assert _limits(config, "198.51.100.10") == (4, 4)


def test_guide_table_matches_the_limits_at_every_boundary() -> None:
    rows = re.findall(r"^\| (\d+) to (\d+) \| (\d+) \|$", _guide_section(), re.MULTILINE)

    assert (int(rows[0][1]), int(rows[-1][0])) == (1499, 576)
    for low, high, values in rows:
        assert values_per_message(int(low)) == values_per_message(int(high)) == int(values)
    for upper, lower in pairwise(rows):
        assert int(lower[1]) == int(upper[0]) - 1


def test_smaller_configured_repetitions_still_win(config_file: Path) -> None:
    config = _load(config_file, "[snmp]\nmtu = 1400\n")
    config.snmp.max_repetitions = 2

    assert _limits(config, "192.0.2.10") == (2, 4)


def test_retry_floor_above_the_limit_is_lowered(config_file: Path) -> None:
    config = _load(config_file, "[snmp]\nmtu = 1400\nretry_min_max_repetitions = 10\n")

    state = create_adaptive_snmp_state(config, "192.0.2.10")

    assert (state.max_repetitions, state.min_max_repetitions) == (4, 4)


@pytest.mark.parametrize(
    ("snmp_toml", "message"),
    [
        ("[snmp]\nmtu = 575\n", "snmp.mtu must be an integer from 576 to 9216"),
        ("[snmp]\nmtu = 14000\n", "snmp.mtu must be an integer from 576 to 9216"),
        ("[snmp]\nmtu = true\n", "snmp.mtu must be an integer from 576 to 9216"),
        ('[snmp]\nmtu = "1400"\n', "snmp.mtu must be an integer from 576 to 9216"),
        (
            '[[snmp.path_rules]]\nnetwork = "198.51.100.0/24"\nmtu = 100\n',
            "snmp path rule mtu must be an integer from 576 to 9216",
        ),
        ("[[snmp.path_rules]]\nmtu = 1400\n", "snmp path rule must define network or networks"),
        (
            '[[snmp.path_rules]]\nnetwork = "198.51.100.0/33"\nmtu = 1400\n',
            "snmp path rule network",
        ),
        (
            '[[snmp.path_rules]]\nnetwork = "198.51.100.0/24"\nmtu = 1400\nspeed = 1\n',
            "Unknown settings for SnmpPathRule: speed",
        ),
        ('[[snmp.path_rules]]\nnetwork = "198.51.100.0/24"\n', "mtu"),
    ],
)
def test_invalid_path_settings_are_rejected(
    config_file: Path, snmp_toml: str, message: str
) -> None:
    with pytest.raises(ConfigError, match=re.escape(message)):
        _load(config_file, snmp_toml)
