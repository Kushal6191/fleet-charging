"""Arrival-time risk reviews using the published night plan."""

from dataclasses import dataclass

from fleet.data import MINUTES, Night, Van, clock
from fleet.physics import EFFICIENCY, charge, slots_needed
from fleet.policies import Plan


@dataclass(frozen=True, slots=True)
class Alert:
    van: str
    issued: int
    departure: int
    message: str
    action: str
    unavoidable: bool

    @property
    def lead_minutes(self) -> int:
        return (self.departure - self.issued) * MINUTES


def review(night: Night, van: Van, projected: int) -> Alert | None:
    """Check the planned departure state at check-in, before any charge.

    An exclusive fastest-port replay is an upper bound, independent of
    dispatch priority. Delay estimates assume a dedicated port after departure.
    """
    if projected >= van.target:
        return None
    best = van.initial
    for t in range(van.arrival, van.departure):
        power = max((p.kw for p in night.ports if p.online(t)), default=0)
        if power:
            _, best = charge(van, best, power, night.budget)
    unavoidable = best < van.target
    fastest = max(p.kw for p in night.ports)
    kw = min(fastest, night.cap_kw)
    delay = MINUTES * slots_needed(van, projected, kw)
    if unavoidable:
        action = "Even exclusive charging falls short. Swap the route to a ready spare"
    else:
        action = f"Review competing bookings and prioritize this van on a {fastest} kW port"
    action += f" or delay by at least {delay} min with {kw} kW reserved after departure."
    message = (
        f"{van.name} projected {projected / van.capacity:.1%} at "
        f"{clock(van.departure)} vs {van.target / van.capacity:.1%} required "
        f"({(van.target - projected) / 1000:.2f} kWh short)."
    )
    return Alert(van.name, van.arrival, van.departure, message, action, unavoidable)


def forecast(night: Night, plan: Plan) -> tuple[Alert, ...]:
    """At arrival, project from reserved meter quantities alone.

    No departure measurements are inputs. A separate feasibility replay
    checks that the connector can deliver each reservation as written.
    """
    expected = {v.name: v.initial for v in night.vans}
    for row in plan.bookings:
        if row.van not in expected:
            raise ValueError("Unknown asset")
        expected[row.van] += row.wh * EFFICIENCY // 100
    alerts = []
    for van in sorted(night.vans, key=lambda v: v.departure):
        warning = review(night, van, expected[van.name])
        if warning:
            alerts.append(warning)
    return tuple(alerts)
