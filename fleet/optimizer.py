"""CP-SAT set partitioning over replayable, tapered vehicle trajectories."""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import product
from math import prod

from ortools.sat.python import cp_model

from fleet.data import AC, DC, SEED, SLOTS, Night, Van
from fleet.physics import EFFICIENCY, charge
from fleet.policies import Booking, Plan, dispatch
from fleet.shaping import shape

SEARCH_BUDGET = 0.25
MAX_COMBINATIONS = 8_192

# Each pulse is (slot, charger kW, grid Wh). Identical connectors are pooled.
Pulse = tuple[int, int, int]
Path = tuple[Pulse, ...]


@dataclass(frozen=True)
class Option:
    path: Path
    shortfall: int
    energy: int  # thousandths of a cent


def _option(night: Night, van: Van, path: Path) -> Option:
    gain = sum(wh * EFFICIENCY // 100 for _, _, wh in path)
    bill = sum(wh * night.tariff.rate(t) for t, _, wh in path)
    return Option(path, max(0, van.target - van.initial - gain), bill)


def _continuous(van: Van, start: int, kw: int, budget: int) -> Path:
    state = van.initial
    path = []
    for t in range(start, van.departure):
        if state >= van.target:
            break
        wh, state = charge(van, state, kw, budget)
        path.append((t, kw, wh))
    return tuple(path)


def _score(night: Night, plan: Plan) -> tuple[int, int]:
    """Rank feasible hints by the same priorities used in the model."""
    load = [0] * SLOTS
    remaining = {v.name: v.target - v.initial for v in night.vans}
    for b in plan.bookings:
        load[b.slot] += b.wh
        remaining[b.van] -= b.wh * EFFICIENCY // 100
    missing = [wh for wh in remaining.values() if wh > 0]
    bill = sum(wh * night.tariff.rate(t) for t, wh in enumerate(load))
    return len(missing), bill + max(load) * 4 * night.tariff.demand + 100 * sum(missing)


def _retime(night: Night, van: Van, path: Path, spare: list[int]) -> Iterator[Path]:
    """Bid for low-price gaps, preserving all unrelated reservations.

    Transfer multiples of 25 Wh to avoid extra rounding losses at 92%.
    Replay candidates because a move can change the time of taper onset.
    """
    occupied = {t for t, _, _ in path}
    gaps = sorted(
        (t for t in range(van.arrival, van.departure) if t not in occupied and spare[t] >= 25),
        key=lambda t: -spare[t],
    )
    for i, (t, kw, wh) in enumerate(path):
        if night.tariff.rate(t) == night.tariff.off_peak:
            continue
        for dest in gaps:
            if night.tariff.rate(dest) >= night.tariff.rate(t):
                continue
            for kind in (AC, DC):
                shift = min(spare[dest], wh, kind * 250) // 25 * 25
                if not shift or wh - shift == 1:
                    continue
                rows = list(path)
                rows.pop(i)
                if shift < wh:
                    rows.append((t, kw, wh - shift))
                rows.append((dest, kind, shift))
                rows.sort()
                state = van.initial
                for _, power, requested in rows:
                    actual, state = charge(van, state, power, requested)
                    if actual != requested:
                        break
                else:
                    yield tuple(rows)
        break


def _choices(night: Night) -> dict[str, list[Option]]:
    """Keep complete rule schedules as feasible incumbents, plus alternatives."""
    power = {p.name: p.kw for p in night.ports}
    paths: dict[str, dict[Path, None]] = {v.name: {} for v in night.vans}
    seeds = [
        dispatch(night, immediate=m == 0, margin=m, peak_pct=target)
        for m in (100, 110, 115, 86, 0)
        for target in ((100, 90) if m else (100,))
    ]
    for plan in sorted(seeds, key=lambda p: _score(night, p)):
        grouped: dict[str, list[Pulse]] = defaultdict(list)
        for b in plan.bookings:
            grouped[b.van].append((b.slot, power[b.port], b.wh))
        for van in night.vans:
            paths[van.name][tuple(grouped[van.name])] = None

    spare = [night.budget] * SLOTS
    for pool in paths.values():
        for t, _, wh in next(iter(pool)):
            spare[t] -= wh
    result = {}
    for van in night.vans:
        pool = paths[van.name]
        first = next(iter(pool))
        for path in _retime(night, van, first, spare):
            pool[path] = None
        # Time shifts preserve the state trajectory and hence the taper.
        for shift in (-4, -1, 1, 2, 4, 8):
            if (
                first
                and van.arrival <= first[0][0] + shift
                and first[-1][0] + shift < van.departure
            ):
                pool[tuple((t + shift, k, w) for t, k, w in first)] = None
        for kw in (AC, DC):
            early = _continuous(van, van.arrival, kw, night.budget)
            last = van.departure - len(early)
            for start in sorted({van.arrival, last, min(last, max(van.arrival, 28))}):
                pool[_continuous(van, start, kw, night.budget)] = None
        result[van.name] = [_option(night, van, path) for path in pool]
    return result


def _bind(night: Night, paths: list[Path], status: str) -> Plan:
    """Map class counts to available port IDs in stable fleet order."""
    free: dict[tuple[int, int], list[str]] = defaultdict(list)
    for t in range(SLOTS):
        for port in reversed(night.ports):
            if port.online(t):
                free[t, port.kw].append(port.name)
    rows = [
        Booking(t, van.name, free[t, kw].pop(), wh)
        for van, path in zip(night.vans, paths, strict=True)
        for t, kw, wh in path
    ]
    return Plan(tuple(sorted(rows, key=lambda b: (b.slot, b.port))), status)


def _cost(item: Option, penalty: int) -> int:
    return item.energy + 100 * item.shortfall + penalty * bool(item.shortfall)


def _enumerate(
    pools: list[list[Option]],
    base: list[int],
    free: dict[tuple[int, int], int],
    budget: int,
    demand: int,
    penalty: int,
) -> tuple[Option, ...]:
    """Exact independent fallback. Product order is the CP model's tie order."""
    best = None
    chosen = None
    for paths in product(*pools):
        load, ports = base.copy(), free.copy()
        for item in paths:
            for t, kw, wh in item.path:
                ports[t, kw] -= 1
                load[t] += wh
                if ports[t, kw] < 0 or load[t] > budget:
                    break
            else:
                continue
            break
        else:
            cost = sum(_cost(item, penalty) for item in paths) + demand * max(load)
            if best is None or cost < best:
                best, chosen = cost, paths
    if chosen is None:
        raise RuntimeError("Missing feasible incumbent")
    return chosen


def _solve(
    night: Night,
    pools: list[list[Option]],
    base: list[int],
    free: dict[tuple[int, int], int],
) -> tuple[tuple[Option, ...], str]:
    """Minimize missed trips, bill plus deficit cost, then ordered path IDs."""
    model = cp_model.CpModel()
    demand = 4 * night.tariff.demand
    penalty = 1 + night.budget * (sum(night.tariff.rate(t) for t in range(SLOTS)) + demand)
    penalty += 100 * sum(v.capacity for v in night.vans)
    flags = []
    used = defaultdict(list)
    loads = defaultdict(list)
    costs = []
    rank = 0
    scale = prod(len(pool) for pool in pools)
    for choices in pools:
        row = [model.new_bool_var("") for _ in choices]
        flags.append(row)
        model.add_exactly_one(row)
        # Each digit has its own radix. The full rank lies in [0, scale).
        rank = rank * len(row) + sum(i * x for i, x in enumerate(row))
        for x, item in zip(row, choices, strict=True):
            costs.append(x * _cost(item, penalty))
            for t, kw, wh in item.path:
                used[t, kw].append(x)
                loads[t].append(wh * x)
    for key, terms in used.items():
        model.add(sum(terms) <= free[key])
    peak = model.new_int_var(max(base), night.budget, "peak")
    model.add_max_equality(peak, [max(base)] + [base[t] + sum(terms) for t, terms in loads.items()])
    model.minimize((sum(costs) + demand * peak) * scale + rank)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = SEED
    solver.parameters.linearization_level = 0
    solver.parameters.max_deterministic_time = SEARCH_BUDGET
    status = solver.solve(model)
    if status in (cp_model.FEASIBLE, cp_model.UNKNOWN):
        return _enumerate(pools, base, free, night.budget, demand, penalty), "EXACT_FALLBACK"
    if status != cp_model.OPTIMAL:
        raise RuntimeError(f"Invalid path model: {solver.status_name(status)}")
    selected = tuple(
        pool[next(i for i, x in enumerate(row) if solver.value(x))]
        for pool, row in zip(pools, flags, strict=True)
    )
    return selected, "OPTIMAL"


def optimize(night: Night) -> Plan:
    """Solve small coupled path selections, then reshape the fleet's power."""
    options = _choices(night)
    incumbent = {name: pool[0] for name, pool in options.items()}
    order = [v.name for v in sorted(night.vans, key=lambda v: v.departure)]
    groups = (len(order) + 4) // 5
    capacity = {
        (t, kw): sum(p.kw == kw and p.online(t) for p in night.ports)
        for t in range(SLOTS)
        for kw in (AC, DC)
    }
    outcomes = []

    def improve(batch: list[str]) -> None:
        load, free = [0] * SLOTS, capacity.copy()
        for name, chosen in incumbent.items():
            if name not in batch:
                for t, kw, wh in chosen.path:
                    load[t] += wh
                    free[t, kw] -= 1
        pools = []
        for name in batch:
            pools.append(
                [
                    opt
                    for opt in options[name]
                    if all(free[t, k] and load[t] + w <= night.budget for t, k, w in opt.path)
                ]
            )
        # Bound the exact fallback and keep the mixed-radix objective in int64.
        if prod(len(p) for p in pools) > MAX_COMBINATIONS:
            if len(batch) == 1:
                raise ValueError("Too many alternatives for a single van")
            mid = len(batch) // 2
            improve(batch[:mid])
            improve(batch[mid:])
            return
        if all(len(p) == 1 for p in pools):
            return
        selected, status = _solve(night, pools, load, free)
        outcomes.append(status)
        incumbent.update(zip(batch, selected, strict=True))

    for i in range(groups):
        improve(order[i::groups])
    if groups > 1:
        for i in range(0, len(order), 5):
            improve(order[i : i + 5])
    plan = _bind(night, [item.path for item in incumbent.values()], "Local optimum")
    return shape(night, replace(plan, solves=tuple(outcomes)))
