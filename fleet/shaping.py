"""Fleet-wide integer flow optimization at fixed departure energy."""

from collections import defaultdict
from dataclasses import replace
from functools import lru_cache

import networkx as nx
from ortools.graph.python import min_cost_flow

from fleet.data import SLOTS, Night
from fleet.physics import EFFICIENCY, port_limit
from fleet.policies import Booking, Plan

BLOCK = 25  # 25 grid Wh always give exactly 23 battery Wh
SINK = SLOTS


def _windows(night: Night, plan: Plan) -> dict[str, list[Booking]]:
    """Add optional idle plugs after each van's final reservation.

    Give the most constrained departures first pick. Rotate within that
    order so one van cannot take every spare interval.
    """
    sessions: dict[str, list[Booking]] = defaultdict(list)
    occupied = set()
    for b in sorted(plan.bookings, key=lambda b: b.slot):
        sessions[b.van].append(b)
        occupied.add((b.slot, b.port))
    active = [v for v in night.vans if sessions[v.name]]
    end = {v.name: sessions[v.name][-1].slot for v in active}
    extras = defaultdict(int)
    for t in range(SLOTS):
        free = [p for p in night.ports if p.online(t) and (t, p.name) not in occupied]
        eligible = [v for v in active if end[v.name] < t < v.departure]
        eligible.sort(key=lambda v: (extras[v.name], v.departure, v.name))
        for v, p in zip(eligible, free):
            sessions[v.name].append(Booking(t, v.name, p.name, 0))
            extras[v.name] += 1
    return sessions


def _best_peak(graph: nx.DiGraph, fixed: list[int], night: Night) -> tuple[int, int]:
    """Find the least-cost peak in whole meter Wh, breaking ties downward.

    For P = 25q + r, each slot's block capacity is q plus a constant.
    At fixed r the minimum flow cost is convex in q (the dual is a
    maximum of affine functions). Network integrality makes this exact
    for integer q. Search every distinct residue, including zero.
    """
    engine = min_cost_flow.SimpleMinCostFlow()
    for node, supply in graph.nodes(data="demand", default=0):
        engine.set_node_supply(node, -supply)
    for u, v, data in graph.edges(data=True):
        if v != SINK:
            engine.add_arc_with_capacity_and_unit_cost(u, v, data["capacity"], data["weight"])
    arcs = [engine.add_arc_with_capacity_and_unit_cost(t, SINK, 0, 0) for t in range(SLOTS)]
    demand = night.tariff.demand * 4

    @lru_cache(maxsize=None)
    def bill(peak: int) -> int | None:
        for arc, base in zip(arcs, fixed, strict=True):
            engine.set_arc_capacity(arc, (peak - base) // BLOCK)
        status = engine.solve()
        if status == engine.INFEASIBLE:
            return None
        if status != engine.OPTIMAL:
            raise RuntimeError(f"Energy flow solve failed: {status}")
        return engine.optimal_cost() + demand * peak

    best = None
    guess = night.budget // BLOCK
    # Only residues at which at least one capacity increases can improve cost.
    for r in sorted({w % BLOCK for w in fixed}):
        lo = (max(fixed) - r + BLOCK - 1) // BLOCK
        hi = (night.budget - r) // BLOCK
        if lo > hi or bill(hi * BLOCK + r) is None:
            continue
        # Adjacent residues usually share a minimizer. A local bracket
        # certifies it by convexity. Otherwise continue with bisection.
        pivot = min(hi, max(lo, guess))
        value = bill(pivot * BLOCK + r)
        if value is None:
            lo = pivot + 1
        else:
            left = bill((pivot - 1) * BLOCK + r) if pivot > lo else None
            right = bill((pivot + 1) * BLOCK + r) if pivot < hi else None
            if left is not None and left <= value:
                hi = pivot - 1
            elif right is not None and right < value:
                lo = pivot + 1
            else:
                lo = hi = pivot
        while lo < hi:
            mid = (lo + hi) // 2
            here = bill(mid * BLOCK + r)
            after = bill((mid + 1) * BLOCK + r)
            if here is None or (after is not None and here > after):
                lo = mid + 1
            else:
                hi = mid
        guess = lo
        peak = lo * BLOCK + r
        cost = bill(peak)
        if cost is not None and (best is None or (cost, peak) < best):
            best = (cost, peak)
    if best is None:
        raise RuntimeError("Reference reservations must admit a feasible flow")
    return best


def shape(night: Night, plan: Plan) -> Plan:
    """Defer charge along a van's time chain, settling all blocks by departure.

    Each reservation supplies its movable blocks. Each can flow to that
    slot or forward, never backward, so the reference taper is conservative.
    Fixed remainders preserve every van's meter and battery energy exactly.
    """
    power = {p.name: p.kw for p in night.ports}
    windows = _windows(night, plan)
    graph = nx.DiGraph()
    fixed = [0] * SLOTS
    total = 0
    rows = []
    for v in night.vans:
        state = v.initial
        previous = None
        for b in windows[v.name]:
            movable = (b.wh - 2) // BLOCK if b.wh else 0
            floor = b.wh - BLOCK * movable
            fixed[b.slot] += floor
            upper = port_limit(v, state, power[b.port])
            state += b.wh * EFFICIENCY // 100
            capacity = (upper - floor) // BLOCK
            node = SINK + 1 + len(rows)
            graph.add_node(node, demand=-movable)
            if previous is not None:
                graph.add_edge(previous, node, capacity=v.capacity, weight=0)
            graph.add_edge(
                node, b.slot, capacity=capacity, weight=BLOCK * night.tariff.rate(b.slot)
            )
            rows.append((node, b, floor))
            previous = node
            total += movable
    if not total:
        return plan
    graph.add_node(SINK, demand=total)
    cost, peak = _best_peak(graph, fixed, night)
    for t, base in enumerate(fixed):
        graph.add_edge(t, SINK, capacity=(peak - base) // BLOCK, weight=0)

    # Native flow supplies only the optimal price. Reconstruct exactly once
    # using arbitrary-precision integers and a unique mixed-radix flow rank.
    scale = 1
    for node, b, _ in reversed(rows):
        edge = graph[node][b.slot]
        edge["rank"] = scale
        scale *= edge["capacity"] + 1
    for node, b, _ in rows:
        edge = graph[node][b.slot]
        edge["weight"] = edge["weight"] * scale + edge["rank"]
    objective, flow = nx.network_simplex(graph)
    if objective // scale + 4 * night.tariff.demand * peak != cost:
        raise RuntimeError("Ranked reconstruction changed the primary optimum")
    booked = []
    for node, b, floor in rows:
        wh = floor + BLOCK * flow[node][b.slot]
        if wh:
            booked.append(replace(b, wh=wh))
    return replace(plan, bookings=tuple(sorted(booked, key=lambda b: (b.slot, b.port))))
