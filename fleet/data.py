"""Deterministic depot nights. Slot zero is 16:00 on the return date."""

from dataclasses import dataclass, replace
from random import Random

SLOTS = 72
MINUTES = 15
DAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
    "DC outage",
    "Late returns",
)
SEED = 6191
AC, DC = 11, 50


def clock(slot: int) -> str:
    """Format a slot in the depot's local civil time."""
    hours, minutes = divmod(16 * 60 + MINUTES * slot, 60)
    return f"{hours % 24:02d}:{minutes:02d}"


def band(slot: int) -> str:
    """Return the tariff band at the beginning of a slot."""
    if slot < 20:
        return "Peak"
    if 28 <= slot < 56:
        return "Off-peak"
    return "Mid"


@dataclass(frozen=True, slots=True)
class Tariff:
    """Energy in cents per kWh and a daily demand allowance in cents per kW."""

    peak: int = 34
    mid: int = 19
    off_peak: int = 10
    demand: int = 45

    def rate(self, slot: int) -> int:
        return {"Peak": self.peak, "Mid": self.mid, "Off-peak": self.off_peak}[band(slot)]


@dataclass(frozen=True, slots=True)
class Van:
    """Battery quantities are whole Wh. Departure is exclusive."""

    name: str
    capacity: int
    initial: int
    route: int
    reserve: int
    arrival: int
    departure: int

    def __post_init__(self) -> None:
        if not (0 <= self.arrival < self.departure <= SLOTS):
            raise ValueError("Invalid depot window")
        if not (0 <= self.initial <= self.capacity and 0 < self.target <= self.capacity):
            raise ValueError("Invalid battery state")
        if self.route < 0 or self.reserve < 0:
            raise ValueError("Negative route or reserve")

    @property
    def target(self) -> int:
        return self.route + self.reserve


@dataclass(frozen=True, slots=True)
class Port:
    """An optional half-open maintenance window takes the connector offline."""

    name: str
    kw: int
    outage: tuple[int, int] | None = None

    def online(self, slot: int) -> bool:
        return self.outage is None or not self.outage[0] <= slot < self.outage[1]


@dataclass(frozen=True, slots=True)
class Night:
    """Immutable simulation inputs shared by all dispatchers."""

    name: str
    vans: tuple[Van, ...]
    ports: tuple[Port, ...]
    cap_kw: int
    tariff: Tariff = Tariff()

    def __post_init__(self) -> None:
        if self.cap_kw <= 0 or not self.vans or not self.ports:
            raise ValueError("A positive cap, vans and ports are required")
        if any(p.kw not in (AC, DC) for p in self.ports):
            raise ValueError("Unknown charger class")
        for group in (self.ports, self.vans):
            if len({x.name for x in group}) != len(group):
                raise ValueError("Duplicate identifier")

    @property
    def budget(self) -> int:
        """Maximum metered Wh per quarter hour."""
        return self.cap_kw * 250


def scenario(day: str, *, seed: int = SEED, ports: int = 12, cap_kw: int = 180) -> Night:
    """Use separate streams for vehicle hardware and daily operations.

    Stress nights replay Wednesday's work with one intervention each.
    Port sensitivity adds or removes AC connectors only.
    """
    if day not in DAYS or ports < 3:
        raise ValueError("Choose a known day and at least three ports")
    hardware = Random(seed)
    rng = Random(seed * 101 + (DAYS.index(day) if day in DAYS[:7] else 2))
    vans = []
    for i in range(1, 41):
        capacity = hardware.choice((68, 75, 89, 98)) * 1000
        initial = capacity * rng.randint(13, 47) // 100
        # A distance draw and consumption estimate set the next shift's energy.
        distance = rng.randint(capacity // 500, capacity // 350)
        route = distance * rng.randint(235, 280)
        arrival = rng.randint(0, 12) + rng.randint(0, 12)
        departure = rng.randint(53, 61) + rng.randint(0, 6)
        if rng.random() < 0.14:
            arrival = rng.randint(25, 43)
        if rng.random() < 0.12:
            departure = rng.randint(48, 52)
        vans.append(
            Van(f"VAN-{i:02d}", capacity, initial, route, capacity // 8, arrival, departure)
        )
    if day == "Late returns":
        for i in rng.sample(range(len(vans)), 14):
            van = vans[i]
            vans[i] = replace(van, arrival=max(van.arrival + 1, van.departure - rng.randint(2, 10)))
    connectors = [
        Port(f"DC-{i}", DC, (24, 56) if day == "DC outage" and i <= 2 else None)
        for i in range(1, 4)
    ]
    connectors.extend(Port(f"AC-{i:02d}", AC) for i in range(1, ports - 2))
    return Night(day, tuple(vans), tuple(connectors), cap_kw)
