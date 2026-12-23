"""Independent constraint validation, physical replay and depot accounting."""

from dataclasses import dataclass

from fleet.alerts import Alert, forecast
from fleet.data import SLOTS, Night, Van
from fleet.optimizer import optimize
from fleet.physics import charge
from fleet.policies import Plan, dispatch, heuristic, retain_ports

POLICIES = ("Immediate", "Heuristic", "Optimized")


@dataclass(frozen=True, slots=True)
class Departure:
    van: Van
    final: int

    @property
    def ready(self) -> bool:
        return self.final >= self.van.target

    @property
    def deficit(self) -> int:
        return max(0, self.van.target - self.final)


@dataclass(frozen=True, slots=True)
class Bill:
    """Integer thousandths of a cent avoid aggregation drift."""

    energy: int
    demand: int

    @property
    def total(self) -> int:
        return self.energy + self.demand


def cost(night: Night, load: tuple[int, ...]) -> Bill:
    """Bill grid Wh at time of use and the daily peak at 4 Wh-to-W."""
    if len(load) != SLOTS or min(load) < 0:
        raise ValueError("Expected a full night of nonnegative grid readings")
    energy = sum(wh * night.tariff.rate(t) for t, wh in enumerate(load))
    return Bill(energy, max(load) * 4 * night.tariff.demand)


@dataclass(frozen=True, slots=True)
class Result:
    night: Night
    policy: str
    plan: Plan
    departures: tuple[Departure, ...]
    alerts: tuple[Alert, ...]
    load: tuple[int, ...]
    bill: Bill

    @property
    def peak_kw(self) -> float:
        return max(self.load) / 250

    @property
    def readiness(self) -> float:
        return sum(d.ready for d in self.departures) / len(self.departures)


def replay(night: Night, policy: str, plan: Plan) -> Result:
    """Reject infeasible schedules instead of silently clipping violations."""
    alerts = forecast(night, plan)
    vans = {v.name: v for v in night.vans}
    ports = {p.name: p for p in night.ports}
    state = {v.name: v.initial for v in night.vans}
    load = [0] * SLOTS
    plugged: set[tuple[int, str]] = set()
    occupied: set[tuple[int, str]] = set()
    for b in sorted(plan.bookings, key=lambda row: row.slot):
        if b.van not in vans or b.port not in ports:
            raise ValueError("Unknown asset")
        v, p, t = vans[b.van], ports[b.port], b.slot
        if not v.arrival <= t < v.departure or not p.online(t):
            raise ValueError("Outside availability")
        if (t, b.van) in plugged or (t, b.port) in occupied:
            raise ValueError("Double booking")
        if b.wh <= 0 or load[t] + b.wh > night.budget:
            raise ValueError("Invalid site draw")
        actual, after = charge(v, state[v.name], p.kw, b.wh)
        if actual != b.wh:
            raise ValueError("Infeasible battery or connector draw")
        plugged.add((t, b.van))
        occupied.add((t, b.port))
        state[b.van] = after
        load[t] += actual
    departures = tuple(Departure(v, state[v.name]) for v in night.vans)
    readings = tuple(load)
    return Result(night, policy, plan, departures, alerts, readings, cost(night, readings))


def simulate(night: Night, policy: str) -> Result:
    """Publish one plan and independently replay its metered assignments."""
    if policy not in POLICIES:
        raise ValueError(f"Unknown policy {policy!r}")
    if policy == "Optimized":
        plan = optimize(night)
    elif policy == "Immediate":
        plan = dispatch(night, immediate=True)
    else:
        plan = heuristic(night)
    return replay(night, policy, retain_ports(night, plan))
