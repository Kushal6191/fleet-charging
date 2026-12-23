"""Single-slot energy balance with an integrated two-stage charge curve."""

from functools import lru_cache

from fleet.data import Van

EFFICIENCY = 92


def grid_needed(battery_wh: int) -> int:
    """Round the meter up so conversion never creates energy."""
    return (max(0, battery_wh) * 100 + EFFICIENCY - 1) // EFFICIENCY


def port_limit(van: Van, state: int, kw: int) -> int:
    """Meter Wh possible in a slot before applying the route target."""
    full = kw * 250
    knee = van.capacity * 4 // 5
    below = min(full, grid_needed(knee - state))
    return below + (full - below) // 2


def charge(van: Van, state: int, kw: int, limit: int) -> tuple[int, int]:
    """Return metered Wh and ending battery Wh for a 15-minute assignment.

    Full power to 80%, then half. A crossing spends x/full of the slot
    below the knee, leaving (full - x)/2 grid Wh above it. The site limit
    is a share of the interval energy budget, independent of taper.
    """
    if limit < 0 or kw <= 0 or not 0 <= state <= van.capacity:
        raise ValueError("Invalid charge inputs")
    available = min(limit, port_limit(van, state, kw), grid_needed(van.target - state))
    gain = available * EFFICIENCY // 100
    if gain == 0:
        return 0, state
    return available, state + gain


@lru_cache(maxsize=32768)
def slots_needed(van: Van, state: int, kw: int) -> int:
    """Optimistic uninterrupted duration at the specified connector."""
    count = 0
    while state < van.target:
        _, state = charge(van, state, kw, kw * 250)
        count += 1
    return count
