"""Inspect the complete matched runs and inject malformed plans into replay."""

from dataclasses import replace

import pytest

from evaluation.report import BASE, Experiment
from fleet.alerts import forecast, review
from fleet.data import DAYS, Night, Port, Van, scenario
from fleet.optimizer import optimize
from fleet.policies import Booking, Plan, dispatch, retain_ports
from fleet.simulator import POLICIES, replay, simulate


@pytest.mark.parametrize("policy", POLICIES)
def test_site_budget(experiment: Experiment, policy: str) -> None:
    for settings, runs in experiment.items():
        for r in runs[policy]:
            assert len(r.load) == 72
            assert max(r.load) <= settings[1] * 250
            assert min(r.load) >= 0
            assert sum(r.load) == sum(b.wh for b in r.plan.bookings)


@pytest.mark.parametrize("policy", POLICIES)
def test_port_access(experiment: Experiment, policy: str) -> None:
    for runs in experiment.values():
        for r in runs[policy]:
            ports = {p.name: p for p in r.night.ports}
            rows = r.plan.bookings
            assert len({(b.port, b.slot) for b in rows}) == len(rows)
            for b in rows:
                assert ports[b.port].online(b.slot)
                assert 0 < b.wh <= 250 * ports[b.port].kw


@pytest.mark.parametrize("policy", POLICIES)
def test_vehicle_access(experiment: Experiment, policy: str) -> None:
    for runs in experiment.values():
        for r in runs[policy]:
            vans = {v.name: v for v in r.night.vans}
            rows = r.plan.bookings
            assert len({(b.van, b.slot) for b in rows}) == len(rows)
            assert all(vans[b.van].arrival <= b.slot < vans[b.van].departure for b in rows)


@pytest.mark.parametrize("policy", POLICIES)
def test_energy_balance(experiment: Experiment, policy: str) -> None:
    for runs in experiment.values():
        for r in runs[policy]:
            for d in r.departures:
                gain = sum(b.wh * 92 // 100 for b in r.plan.bookings if b.van == d.van.name)
                assert d.final == d.van.initial + gain
                assert d.final <= max(d.van.initial, d.van.target)


@pytest.mark.parametrize("policy", POLICIES)
def test_forecast_matches_frozen_replay(experiment: Experiment, policy: str) -> None:
    for runs in experiment.values():
        for r in runs[policy]:
            assert {a.van for a in r.alerts} == {d.van.name for d in r.departures if not d.ready}
            assert all(a.lead_minutes > 0 for a in r.alerts)


def test_first_in_queue(small: Night, van: Van) -> None:
    earlier = replace(van, name="B")
    later = replace(van, arrival=1, departure=3)
    n = replace(small, vans=(later, earlier), ports=small.ports[:1])
    plan = dispatch(n, immediate=True)
    assert all(b.van == "B" for b in plan.bookings)


def test_price_shift_when_slack(small: Night, van: Van) -> None:
    n = replace(small, vans=(replace(van, initial=79000),))
    assert dispatch(n).bookings[0].slot == 28
    assert dispatch(n, immediate=True).bookings[0].slot == 0


def test_urgent_departure_beats_tariff(small: Night, van: Van) -> None:
    n = replace(small, vans=(replace(van, departure=2),))
    assert dispatch(n).bookings[0].slot == 0


def test_unknown_policy(small: Night) -> None:
    with pytest.raises(ValueError, match="Unknown policy"):
        simulate(small, "Random")


def test_solver_repeatability(experiment: Experiment) -> None:
    for day in ("Thursday", "DC outage", "Late returns"):
        assert (
            retain_ports(scenario(day), optimize(scenario(day)))
            == experiment[BASE]["Optimized"][DAYS.index(day)].plan
        )


def test_cp_sat_actually_retimes(experiment: Experiment) -> None:
    n = scenario("Thursday")
    seed_costs = [replay(n, "Seed", dispatch(n, margin=m)).bill.total for m in (86, 100, 110, 115)]
    solved = experiment[BASE]["Optimized"][3]
    assert solved.readiness == 1
    assert solved.bill.total < min(seed_costs)


def test_zero_demand_plan(small: Night, van: Van) -> None:
    n = replace(small, vans=(replace(van, initial=van.target),))
    assert not optimize(n).bookings


def test_reject_double_port(small: Night, van: Van) -> None:
    n = replace(small, vans=(van, replace(van, name="B")))
    with pytest.raises(ValueError, match="Double"):
        replay(n, "Bad", Plan((Booking(0, "A", "AC", 100), Booking(0, "B", "AC", 100))))


def test_reject_double_van(small: Night) -> None:
    with pytest.raises(ValueError, match="Double"):
        replay(small, "Bad", Plan((Booking(0, "A", "AC", 100), Booking(0, "A", "DC", 100))))


def test_reject_site_excess(small: Night) -> None:
    with pytest.raises(ValueError, match="site"):
        replay(replace(small, cap_kw=1), "Bad", Plan((Booking(0, "A", "AC", 251),)))


def test_reject_closed_port(small: Night) -> None:
    n = replace(small, ports=(Port("AC", 11, (0, 1)),))
    with pytest.raises(ValueError, match="availability"):
        replay(n, "Bad", Plan((Booking(0, "A", "AC", 200),)))


def test_reject_slot_at_departure(small: Night) -> None:
    with pytest.raises(ValueError, match="availability"):
        replay(small, "Bad", Plan((Booking(50, "A", "AC", 200),)))


def test_reject_excess_draw(small: Night) -> None:
    with pytest.raises(ValueError, match="connector"):
        replay(small, "Bad", Plan((Booking(0, "A", "AC", 2751),)))


def test_ready_has_no_warning(small: Night, van: Van) -> None:
    assert review(small, van, van.target) is None


def test_recoverable_warning(small: Night) -> None:
    (warning,) = forecast(small, Plan(()))
    assert not warning.unavoidable
    assert "prioritize" in warning.action
    assert warning.lead_minutes == 750


def test_unavoidable_warning(small: Night, van: Van) -> None:
    tight = replace(van, arrival=49)
    alert = review(small, tight, 80000)
    assert alert and alert.unavoidable
    assert "30 min" in alert.action
    assert "80.0%" in alert.message and "90.0%" in alert.message
    assert alert.lead_minutes == 15


@pytest.mark.parametrize("policy", POLICIES)
def test_plug_continuity(experiment: Experiment, policy: str) -> None:
    for r in experiment[BASE][policy]:
        ports = {p.name: p for p in r.night.ports}
        assignment = {(b.slot, b.van): b.port for b in r.plan.bookings}
        for (t, van), name in assignment.items():
            prev = assignment.get((t - 1, van))
            if prev and ports[prev].online(t) and ports[prev].kw == ports[name].kw:
                assert name == prev


def test_deadline_trade_can_rescue_a_route(van: Van) -> None:
    # Two slots and a single DC plug. Only the second arrival in ID order
    # has to leave immediately after the first slot.
    a = replace(van, initial=10000, route=15000, reserve=5000, departure=2)
    b = replace(a, name="B", departure=1)
    n = Night("Tight", (a, b), (Port("DC", 50),), 50)
    assert simulate(n, "Immediate").readiness == 0.5
    assert simulate(n, "Optimized").readiness == 1.0


def test_every_night_beats_or_matches_heuristic_bill(experiment: Experiment) -> None:
    """Compare unrounded full bills separately for all 45 paired cases."""
    for settings, runs in experiment.items():
        for opt, rule in zip(runs["Optimized"], runs["Heuristic"], strict=True):
            assert opt.night == rule.night
            assert opt.bill.total <= rule.bill.total, (settings, opt.night.name)
            assert opt.readiness >= rule.readiness, (settings, opt.night.name)


def test_demand_uses_the_metered_peak(experiment: Experiment) -> None:
    """Rebuild the peak from bookings, independent of the KPI and bill logic."""
    below_cap = set()
    for policies in experiment.values():
        for runs in policies.values():
            for run in runs:
                meter = [0] * 72
                for row in run.plan.bookings:
                    meter[row.slot] += row.wh
                peak_watts = max(meter) * 4
                if peak_watts < run.night.cap_kw * 1000:
                    below_cap.add(run.policy)
                assert run.peak_kw == peak_watts / 1000
                assert run.bill.demand == peak_watts * run.night.tariff.demand
    assert {"Heuristic", "Optimized"} <= below_cap


def test_price_of_demand_changes_the_optimum(van: Van) -> None:
    """An extra mid-price slot costs less than a high demand fee."""
    from fleet.data import Tariff
    from fleet.shaping import shape

    v = replace(van, arrival=55, departure=57, initial=10000, route=16500, reserve=5000)
    low = Night("Two slots", (v,), (Port("DC", 50),), 50, Tariff(demand=0))
    high = replace(low, tariff=Tariff(demand=45))
    seed = dispatch(low, immediate=True)
    cheap = replay(low, "Fixed", shape(low, seed))
    balanced = replay(high, "Fixed", shape(high, seed))
    assert cheap.peak_kw == 50 and balanced.peak_kw == 25
    assert balanced.bill.energy > cheap.bill.energy
    assert balanced.bill.total < replay(high, "Unshaved", seed).bill.total
    assert balanced.departures == cheap.departures


def test_heuristic_releases_reserve_for_deadlines(experiment: Experiment) -> None:
    rules = experiment[BASE]["Heuristic"]
    assert all(r.peak_kw <= 162 for r in rules[:7])
    assert 162 < rules[-1].peak_kw <= 180
