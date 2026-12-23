"""Run the matched-night experiment and refresh the two Markdown views."""

import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import median

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fleet.data import DAYS, SEED, clock, scenario
from fleet.physics import grid_needed
from fleet.simulator import POLICIES, Result, simulate

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- results:start -->"
END = "<!-- results:end -->"
BASE = (12, 180)
SETTINGS = ((10, 180), BASE, (14, 180), (12, 144), (12, 216))
Experiment = dict[tuple[int, int], dict[str, tuple[Result, ...]]]


@dataclass(frozen=True)
class Summary:
    ready: int
    count: int
    energy: int
    demand: int
    peak: float
    leads: tuple[int, ...]
    deficit: int

    @property
    def readiness(self) -> float:
        return self.ready / self.count

    @property
    def lead(self) -> str:
        return f"{median(self.leads):g}" if self.leads else "—"

    def savings(self, baseline: "Summary") -> float:
        return 1 - self.energy / baseline.energy


def summarize(runs: tuple[Result, ...]) -> Summary:
    """Weight departures equally and add daily costs before taking ratios."""
    trips = [d for r in runs for d in r.departures]
    return Summary(
        sum(d.ready for d in trips),
        len(trips),
        sum(r.bill.energy for r in runs),
        sum(r.bill.demand for r in runs),
        max(r.peak_kw for r in runs),
        tuple(a.lead_minutes for r in runs for a in r.alerts),
        sum(d.deficit for d in trips),
    )


def evaluate() -> Experiment:
    """Vary one infrastructure input at a time, holding all trips fixed."""
    results = {}
    for ports, cap in SETTINGS:
        nights = [scenario(day, ports=ports, cap_kw=cap) for day in DAYS]
        results[ports, cap] = {
            policy: tuple(simulate(n, policy) for n in nights) for policy in POLICIES
        }
    return results


def money(amount: int) -> str:
    return f"${amount / 100_000:,.2f}"


def targets(row: Summary, baseline: Summary) -> str:
    """Use unrounded ratios for both decisions."""
    readiness = "met" if 100 * row.ready >= 98 * row.count else "MISSED"
    savings = "met" if 10 * row.energy <= 9 * baseline.energy else "MISSED"
    return f"{readiness} / {savings}"


def comparison(runs: dict[str, tuple[Result, ...]], window: slice) -> str:
    """Render a compact comparison and explicit pass/fail decisions."""
    baseline = summarize(runs["Immediate"][window])
    lines = [
        "| Policy | Ready | Energy | Saved | Demand | Total | Peak kW | Alerts | Lead min | Targets |",
        "|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|",
    ]
    for policy in POLICIES:
        r = summarize(runs[policy][window])
        decision = targets(r, baseline)
        if policy == "Immediate":
            decision = decision.split(" / ")[0] + " / base"
        lines.append(
            f"| {policy} | {r.ready}/{r.count} ({r.readiness:.2%}) | {money(r.energy)} "
            f"| {r.savings(baseline):.2%} | {money(r.demand)} | {money(r.demand + r.energy)} "
            f"| {r.peak:.1f} | {len(r.leads)} | {r.lead} | {decision} |"
        )
    return "\n".join(lines)


def headline(data: Experiment) -> str:
    runs = data[BASE]
    return "\n\n".join(
        [
            "### Seven normal nights plus two stress cases",
            comparison(runs, slice(None)),
            "Targets are **98% ready / 10% energy savings** versus immediate dispatch. "
            "Savings exclude demand charges. Lead is the median minutes from check-in alert "
            "to departure among flagged vans. A dash means no alerts.",
            "### Seven normal nights only",
            comparison(runs, slice(7)),
            "### Late returns only",
            comparison(runs, slice(8, 9)),
        ]
    )


def sensitivity(data: Experiment) -> str:
    lines = [
        "| Ports | Cap kW | Policy | Ready | Energy | Saved | Demand | Total | Peak kW | Short kWh | Targets |",
        "|--:|--:|:--|--:|--:|--:|--:|--:|--:|--:|:--|",
    ]
    for (ports, cap), runs in data.items():
        baseline = summarize(runs["Immediate"])
        for policy in POLICIES[1:]:
            r = summarize(runs[policy])
            lines.append(
                f"| {ports} | {cap} | {policy} | {r.readiness:.2%} | {money(r.energy)} "
                f"| {r.savings(baseline):.2%} | {money(r.demand)} | {money(r.energy + r.demand)} | {r.peak:.1f} | {r.deficit / 1000:.2f} "
                f"| {targets(r, baseline)} |"
            )
    return "\n".join(lines)


def peak_evidence(data: Experiment) -> str:
    """Bound the total cost of a lower peak without assuming a particular schedule."""
    lines = [
        "| Night | First optimized peak | Peak kW | Minimum grid kWh | Bill floor at ≤162 kW | Optimized bill |",
        "|:--|:--|--:|--:|--:|--:|",
    ]
    for run in data[BASE]["Optimized"][:7]:
        grid = sum(grid_needed(v.target - v.initial) for v in run.night.vans)
        prices = run.night.tariff
        floor = grid * prices.mid - 162 * 7000 * (prices.mid - prices.off_peak)
        floor += 162 * 1000 * prices.demand
        t = run.load.index(max(run.load))
        lines.append(
            f"| {run.night.name} | {clock(t)}–{clock(t + 1)} | {run.peak_kw:.1f} "
            f"| {grid / 1000:.2f} | {money(floor)} | {money(run.bill.total)} |"
        )
    return "\n".join(lines)


def detail(data: Experiment) -> str:
    """Keep solver status and unmet energy visible beside the bill."""
    lines = [
        "| Night | Policy | Ready | Grid kWh | Short kWh | Energy | Demand | Peak kW | Alerts | Lead min | Search |",
        "|:--|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|",
    ]
    for i, day in enumerate(DAYS):
        for policy in POLICIES:
            run = data[BASE][policy][i]
            r = summarize((run,))
            lines.append(
                f"| {day} | {policy} | {r.ready}/{r.count} | {sum(run.load) / 1000:.2f} "
                f"| {r.deficit / 1000:.2f} | {money(r.energy)} | {money(r.demand)} "
                f"| {r.peak:.1f} | {len(r.leads)} | {r.lead} | {run.plan.status} |"
            )
    return "\n".join(lines)


def solve_audit(data: Experiment) -> str:
    """Count proven CP-SAT decisions separately from independent enumeration."""
    outcomes = [
        outcome for runs in data.values() for r in runs["Optimized"] for outcome in r.plan.solves
    ]
    proved = outcomes.count("OPTIMAL")
    fallback = outcomes.count("EXACT_FALLBACK")
    if proved + fallback != len(outcomes):
        raise ValueError("Uncertified result in dispatch")
    return (
        f"Across {sum(len(r['Optimized']) for r in data.values())} optimized nights, "
        f"CP-SAT proved {proved} of {len(outcomes)} path subproblems optimal. "
        f"Exact fallback count = {fallback}. No partial solution enters the schedule. "
        "Ties use a unique integer rank. Power allocation uses exact integer flow "
        "with a separate tie-break over the full reservation sequence."
    )


def render(data: Experiment) -> str:
    """Build the full benchmark with no timestamp or host-specific fields."""
    alerts = [
        f"- {r.night.name}, {a.lead_minutes} min lead. {a.message} {a.action}"
        for r in data[BASE]["Optimized"]
        for a in r.alerts
    ]
    return (
        "\n\n".join(
            [
                "# ChargeDesk · dispatch evaluation",
                f"Seed {SEED}. Each policy sees identical routes, arrivals, tariffs and outages. "
                "Wednesday is replayed once with two DC ports offline and once with 14 late returns. "
                "The pooled result weights those two stress cases as full nights. It does not "
                "estimate how often disruptions occur in a real fleet.",
                headline(data),
                "### DC outage only",
                comparison(data[BASE], slice(7, 8)),
                "## Is the 180 kW peak necessary?",
                "No. The heuristic serves all normal departures at 162 kW. The optimizer "
                "uses more power because seven cheap hours can save up to $0.63 per extra "
                "kW (7 × $0.09), against a $0.45 demand fee. No single interval forces "
                "all policies to reach the cap.",
                "For full readiness let E be the minimum grid kWh after conversion losses "
                "and P the nightly peak in kW. At most 7P kWh can cost $0.10. All other "
                "energy costs at least $0.19. Including demand, every feasible bill is "
                "at least 0.19E − 0.18P dollars. The table evaluates this lower bound at "
                "162 kW, which also bounds any lower peak. This comparison explains the "
                "choice over 162 kW without claiming that 180 kW is globally optimal.",
                peak_evidence(data),
                "During the outage and late returns, fewer vans or ports can use the "
                "cheap intervals. The fleet-wide power adjustment can trade energy cost "
                "for a smaller peak while keeping each planned departure charge fixed.",
                "## Infrastructure sensitivity",
                "Each row covers all nine nights. Savings use immediate charging at that row’s "
                "capacity. Port changes keep three DC units. Short kWh is the total unmet "
                "battery energy, which matters when comparing cheaper incomplete schedules.",
                sensitivity(data),
                "## Solver audit",
                solve_audit(data),
                "## Night ledger",
                detail(data),
                "Each restricted path selection is exact at its turn. The two sweeps "
                "and subsequent power adjustment do not certify a global optimum. "
                "Rule denotes a direct policy.",
                "## Optimized check-in alerts",
                "\n".join(alerts) or "None.",
                "## Accounting",
                "A departure counts once if battery Wh meet route plus reserve. Metered Wh "
                "include conversion losses. Energy is summed before rounding to cents. "
                "Demand is charged on each night’s largest 15-minute average. The reported "
                "peak is the maximum across nights. Forecasts use the published plan and "
                "perfect arrival information. Lead time measures the response window, "
                "not predictive accuracy. See the [dispatch assumptions](../README.md).",
            ]
        )
        + "\n"
    )


def update_readme(text: str, block: str) -> str:
    """Refuse missing, repeated or inverted boundaries before writing."""
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("Expected one ordered results block")
    return text.split(START)[0] + START + "\n\n" + block + "\n\n" + END + text.split(END)[1]


def write(data: Experiment, root: Path = ROOT) -> None:
    readme = root / "README.md"
    refreshed = update_readme(readme.read_text(encoding="utf-8"), headline(data))
    report = render(data)
    (root / "evaluation/report.md").write_text(report, encoding="utf-8", newline="\n")
    readme.write_text(refreshed, encoding="utf-8", newline="\n")


def main() -> None:
    data = evaluate()
    write(data)
    print(headline(data))


if __name__ == "__main__":
    main()
