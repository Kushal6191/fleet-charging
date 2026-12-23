"""Check experimental controls, stress interventions and civil-time boundaries."""

from dataclasses import replace

import pytest

from fleet.data import DAYS, Night, Van, band, clock, scenario


def test_repeatable() -> None:
    assert scenario("Wednesday") == scenario("Wednesday")


def test_seeds_diverge() -> None:
    assert scenario("Monday", seed=42).vans != scenario("Monday", seed=43).vans


def test_fleet_hardware_persists() -> None:
    packs = {tuple((v.name, v.capacity) for v in scenario(day).vans) for day in DAYS}
    assert len(packs) == 1


def test_experiment_shape() -> None:
    n = scenario("Monday")
    assert len(n.vans) == 40
    assert [p.kw for p in n.ports] == [50] * 3 + [11] * 9
    assert len(DAYS) == 9
    assert n.budget == 45000


def test_realistic_spread() -> None:
    vans = [v for day in DAYS[:7] for v in scenario(day).vans]
    assert min(v.departure for v in vans) <= 50
    assert max(v.arrival for v in vans) >= 40
    assert all(
        0 < v.initial < v.capacity and v.route + v.reserve == v.target <= v.capacity for v in vans
    )


def test_capacity_change_is_paired() -> None:
    assert scenario("Friday", ports=14, cap_kw=216).vans == scenario("Friday", ports=10).vans


def test_outage_only_changes_ports() -> None:
    reference = scenario("Wednesday")
    stress = scenario("DC outage")
    assert reference.vans == stress.vans
    assert [sum(p.online(t) for p in stress.ports) for t in (23, 24, 55, 56)] == [12, 10, 10, 12]


def test_late_returns_only_change_windows() -> None:
    reference, stress = scenario("Wednesday"), scenario("Late returns")
    changed = [(a, b) for a, b in zip(reference.vans, stress.vans) if a != b]
    assert len(changed) == 14
    for a, b in changed:
        assert replace(a, arrival=b.arrival) == b
        assert 2 <= b.departure - b.arrival <= 10
        assert b.arrival > a.arrival


@pytest.mark.parametrize(
    "slot, expected", [(0, "16:00"), (31, "23:45"), (32, "00:00"), (72, "10:00")]
)
def test_clock(slot: int, expected: str) -> None:
    assert clock(slot) == expected


def test_tariff_boundaries() -> None:
    assert list(map(band, [19, 20, 27, 28, 55, 56])) == [
        "Peak",
        "Mid",
        "Mid",
        "Off-peak",
        "Off-peak",
        "Mid",
    ]


def test_bad_window(van: Van) -> None:
    with pytest.raises(ValueError, match="window"):
        replace(van, arrival=van.departure)


def test_excessive_route(van: Van) -> None:
    with pytest.raises(ValueError, match="battery"):
        replace(van, route=van.capacity)


def test_duplicate_ids(small: Night) -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        replace(small, vans=small.vans * 2)


def test_unknown_day() -> None:
    with pytest.raises(ValueError):
        scenario("Holiday")
