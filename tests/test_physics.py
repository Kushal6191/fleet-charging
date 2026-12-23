"""Independent arithmetic examples for the meter, pack and tariff."""

import pytest

from fleet.data import Night, Van
from fleet.physics import charge, grid_needed, slots_needed
from fleet.simulator import Bill, Departure, cost


def test_ac_efficiency(van: Van) -> None:
    assert charge(van, 10000, 11, 9000) == (2750, 12530)


def test_dc_power(van: Van) -> None:
    assert charge(van, 10000, 50, 20000) == (12500, 21500)


def test_site_share_binds(van: Van) -> None:
    assert charge(van, 10000, 50, 500) == (500, 10460)


def test_half_rate_at_knee(van: Van) -> None:
    assert charge(van, 80000, 50, 12500) == (6250, 85750)


def test_crossing_knee(van: Van) -> None:
    # 5 kWh at full power to reach 80%, then 3.75 kWh for the rest.
    assert charge(van, 75400, 50, 12500) == (8750, 83450)


def test_stop_at_goal(van: Van) -> None:
    assert charge(van, 89999, 50, 10000) == (2, 90000)


def test_no_unneeded_energy(van: Van) -> None:
    assert charge(van, 93000, 11, 2000) == (0, 93000)


def test_one_wh_cannot_add_a_wh(van: Van) -> None:
    assert charge(van, 50000, 11, 1) == (0, 50000)


def test_invalid_budget(van: Van) -> None:
    with pytest.raises(ValueError):
        charge(van, 1000, 50, -1)


def test_inverse_rounding() -> None:
    for delta in range(1, 1001):
        grid = grid_needed(delta)
        assert grid * 92 // 100 == delta
        assert (grid - 1) * 92 // 100 < delta


def test_duration_includes_taper(van: Van) -> None:
    assert slots_needed(van, 80000, 50) == 2
    assert slots_needed(van, 90000, 50) == 0


def test_ready_is_inclusive(van: Van) -> None:
    assert Departure(van, van.target).ready
    assert not Departure(van, van.target - 1).ready
    assert Departure(van, van.target + 1).deficit == 0


def test_time_of_use_and_demand(small: Night) -> None:
    meter = [0] * 72
    meter[0], meter[20], meter[28] = 1000, 2000, 3000
    bill = cost(small, tuple(meter))
    assert bill.energy == 102000
    assert bill.demand == 540000
    assert bill.total == 642000


def test_peak_billed_once(small: Night) -> None:
    assert cost(small, (1000,) * 72).demand == 180000


def test_no_use(small: Night) -> None:
    assert cost(small, (0,) * 72) == Bill(0, 0)


def test_incomplete_meter(small: Night) -> None:
    with pytest.raises(ValueError):
        cost(small, (0,) * 71)
