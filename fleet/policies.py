"""Online FCFS and a price-aware, preemptive slack rule."""

from dataclasses import dataclass

from fleet.data import AC, DC, SLOTS, Night, Van, band
from fleet.physics import EFFICIENCY, charge, grid_needed, slots_needed


@dataclass(frozen=True, slots=True)
class Booking:
    """A metered assignment for one van on one connector in one slot."""

    slot: int
    van: str
    port: str
    wh: int


@dataclass(frozen=True, slots=True)
class Plan:
    bookings: tuple[Booking, ...]
    status: str = "Rule"
    solves: tuple[str, ...] = ()


def _allowance(night: Night, t: int, state: dict[str, int], margin: int) -> int:
    """Buy expensive energy only for demand unlikely to fit cheaper intervals.

    Margin is the usable percentage of future nameplate capacity. Reserve
    headroom for taper, late arrivals and partly filled final slots.
    """
    if band(t) == "Off-peak" or t >= 56:
        return night.budget
    rate = night.tariff.rate(t)
    future = sum(
        min(night.budget, sum(p.kw * 250 for p in night.ports if p.online(s)))
        for s in range(t + 1, 56)
        if night.tariff.rate(s) < rate
    )
    need = sum(grid_needed(v.target - state[v.name]) for v in night.vans if v.departure > t)
    return min(night.budget, max(0, need - future * margin // 100))


def _priority(v: Van, state: int, t: int) -> tuple[int, int, str]:
    """Prefer small AC slack, breaking ties by departure and fleet ID."""
    return v.departure - t - slots_needed(v, state, AC), v.departure, v.name


def dispatch(
    night: Night, *, immediate: bool = False, margin: int = 86, peak_pct: int = 90
) -> Plan:
    """Allocate the residual site budget in priority order each interval.

    FCFS holds queue position until the target is reached. Under the slack
    rule, a van within two slots of its fastest possible start overrides
    both price deferral and the soft peak target.
    """
    state = {v.name: v.initial for v in night.vans}
    bookings = []
    for t in range(SLOTS):
        waiting = [
            v for v in night.vans if v.arrival <= t < v.departure and state[v.name] < v.target
        ]
        if not waiting:
            continue
        ports = sorted((p for p in night.ports if p.online(t)), key=lambda p: (-p.kw, p.name))
        allowance = night.budget
        urgent: set[str] = set()
        if immediate:
            waiting.sort(key=lambda v: (v.arrival, v.name))
        else:
            allowance = _allowance(night, t, state, margin)
            urgent = {
                v.name for v in waiting if v.departure - t <= slots_needed(v, state[v.name], DC) + 2
            }
            waiting.sort(key=lambda v: (v.name not in urgent, *_priority(v, state[v.name], t)))
        used = 0
        target = night.budget if immediate else night.budget * peak_pct // 100
        for v, port in zip(waiting, ports):
            if v.name in urgent:
                # Urgent work may consume the reserve, within the physical site cap.
                limit = night.budget - used
            else:
                limit = min(target - used, allowance)
            if limit < 2:
                break
            wh, state[v.name] = charge(v, state[v.name], port.kw, limit)
            if wh:
                bookings.append(Booking(t, v.name, port.name, wh))
                used += wh
                allowance = max(0, allowance - wh)
    return Plan(tuple(bookings))


def retain_ports(night: Night, plan: Plan) -> Plan:
    """Keep consecutive assignments on the same plug within a charger class.

    Only connector IDs change. Reserve continuing sessions before assigning
    new ones so a fresh arrival cannot displace an existing cable.
    """
    power = {p.name: p.kw for p in night.ports}
    by_slot: list[list[Booking]] = [[] for _ in range(SLOTS)]
    for booking in plan.bookings:
        by_slot[booking.slot].append(booking)
    prior: dict[str, str] = {}
    rows = []
    for t, assignments in enumerate(by_slot):
        free = {p.name: p.kw for p in night.ports if p.online(t)}
        current: dict[str, str] = {}
        for b in assignments:
            old = prior.get(b.van)
            if old and free.get(old) == power[b.port]:
                current[b.van] = old
                del free[old]
        for b in assignments:
            if b.van not in current:
                chosen = next(name for name, kw in free.items() if kw == power[b.port])
                current[b.van] = chosen
                del free[chosen]
            rows.append(Booking(t, b.van, current[b.van], b.wh))
        prior = current
    return Plan(tuple(rows), plan.status, plan.solves)


def heuristic(night: Night) -> Plan:
    """Release the peak target if it would strand an additional route."""
    shaved = dispatch(night)

    def misses(plan: Plan) -> int:
        state = {v.name: v.initial for v in night.vans}
        for b in plan.bookings:
            state[b.van] += b.wh * EFFICIENCY // 100
        return sum(state[v.name] < v.target for v in night.vans)

    at_risk = misses(shaved)
    if at_risk:
        unconstrained = dispatch(night, peak_pct=100)
        if misses(unconstrained) < at_risk:
            return unconstrained
    return shaved
