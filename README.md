# ChargeDesk

**Overnight charging decisions for a delivery depot** · Python 3.11–3.13 · OR-Tools CP-SAT · Streamlit

Forty electric vans share twelve charging ports. A van back at 17:00 can wait for a cheaper tariff. A van returning at 05:15 with a 06:00 route might need a replacement vehicle even if a fast charger is free.

ChargeDesk gives **depot dispatchers** a 15-minute port schedule and a check-in review for each route. **Fleet operations managers** can compare energy spend, peak demand and service failures under the same workload, then test a change in connector count or contracted power.

## Quickstart

Use a fresh virtual environment from the repository root. The requirements file loads the pinned constraints automatically.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
python -m streamlit run app/dashboard.py
```

In Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1` instead. The dashboard opens at [localhost:8501](http://localhost:8501). No account, external API or data import is needed.

### Try a dispatch decision

1. Start with **Late returns** and **Optimized**. Expand the alert for VAN-12. With 45 minutes on site, the van falls short even if it has an exclusive DC port. Check the suggested delay before swapping the route.
2. Highlight that van in **Port assignments**. Hover over a block for its meter draw. Filter the readiness table to see the other vans that need decisions. Export the full schedule or the filtered departure list as CSV.
3. Switch to **DC outage** and compare **Immediate** against **Heuristic**. Two fast ports are offline overnight. Lower the site limit to 144 kW to see how much high-price charging the depot needs to protect departures.

## Measured results

The benchmark uses seed 6191. Seven normal nights represent a week. Two additional nights replay Wednesday under stress. The pooled comparison gives each of the nine nights equal weight. All costs are simulated USD.

<!-- results:start -->

### Seven normal nights plus two stress cases

| Policy | Ready | Energy | Saved | Demand | Total | Peak kW | Alerts | Lead min | Targets |
|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|
| Immediate | 355/360 (98.61%) | $3,240.19 | 0.00% | $729.00 | $3,969.19 | 180.0 | 5 | 45 | met / base |
| Heuristic | 355/360 (98.61%) | $2,206.43 | 31.90% | $657.03 | $2,863.45 | 164.1 | 5 | 45 | met / met |
| Optimized | 355/360 (98.61%) | $1,749.57 | 46.00% | $711.32 | $2,460.88 | 180.0 | 5 | 45 | met / met |

Targets are **98% ready / 10% energy savings** versus immediate dispatch. Savings exclude demand charges. Lead is the median minutes from check-in alert to departure among flagged vans. A dash means no alerts.

### Seven normal nights only

| Policy | Ready | Energy | Saved | Demand | Total | Peak kW | Alerts | Lead min | Targets |
|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|
| Immediate | 280/280 (100.00%) | $2,525.01 | 0.00% | $567.00 | $3,092.01 | 180.0 | 0 | — | met / base |
| Heuristic | 280/280 (100.00%) | $1,595.83 | 36.80% | $510.30 | $2,106.13 | 162.0 | 0 | — | met / met |
| Optimized | 280/280 (100.00%) | $1,292.16 | 48.83% | $567.00 | $1,859.16 | 180.0 | 0 | — | met / met |

### Late returns only

| Policy | Ready | Energy | Saved | Demand | Total | Peak kW | Alerts | Lead min | Targets |
|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|
| Immediate | 35/40 (87.50%) | $345.13 | 0.00% | $81.00 | $426.13 | 180.0 | 5 | 45 | MISSED / base |
| Heuristic | 35/40 (87.50%) | $284.32 | 17.62% | $73.83 | $358.15 | 164.1 | 5 | 45 | MISSED / met |
| Optimized | 35/40 (87.50%) | $202.53 | 41.32% | $76.55 | $279.08 | 170.1 | 5 | 45 | MISSED / met |

<!-- results:end -->

**Dispatch takeaway.** The heuristic holds all seven normal peaks to 162 kW. The optimized plan uses the full 180 kW on those nights because extra off-peak energy can save more than the added demand charge. On the two stress nights it reduces the peak while meeting the same number of departures. Late returns drive every base-case miss. The [full evaluation](evaluation/report.md) breaks down the outage, infrastructure sensitivity, shortfall in battery kWh and individual alerts.

## MVP and boundaries

The MVP accepts a synthetic shift manifest, allocates AC and DC connectors, projects route readiness and prices the resulting meter trace. A dispatcher can review alternatives and export a plan. Live charger control, telematics, driver messaging, route optimization and automatic vehicle swaps are outside scope.

```mermaid
flowchart TD
    A["Fleet, tariff and outages"] --> B{"Dispatch policy"}
    B --> C["First come"]
    B --> D["Least slack"]
    B --> E["CP-SAT"]
    D -->|Candidate plans| E
    C --> F["Port schedule"]
    D --> F
    E --> F
    F --> G["Check-in forecast"]
    F --> H["Physical replay and metering"]
    G --> I["Dispatch results"]
    H --> I
    I --> J["Streamlit and CSV"]
    I --> K["Benchmark and README"]
```

## Dispatch assumptions

| Input | Model |
|:--|:--|
| Clock | 72 local intervals of 15 minutes from 16:00 to 10:00. Departure is an exclusive boundary. |
| Vans | Fixed 68, 75, 89 or 98 kWh packs. Arrival charge spans 13–47%. Route km × 235–280 Wh/km plus a 12.5% pack reserve sets the target. |
| Ports | Nine 11 kW AC and three 50 kW DC. Every van accepts either type. The default site limit is 180 kW averaged over each interval. |
| Battery | 92% conversion efficiency. Full rate until 80% state of charge, then half rate. A slot crossing 80% splits time between both rates. Battery gains round down to whole Wh. |
| Energy | Peak 16:00–21:00 at 34¢/kWh, off-peak 23:00–06:00 at 10¢/kWh, remaining hours at 19¢/kWh. |
| Demand | $0.45 per kW of nightly peak, a daily proxy for capacity cost. A 180 kW peak costs $81 for the night. |
| Stress | Two DC ports offline 22:00–06:00, or 14 vans returning only 30–150 minutes before their departures. Each intervention runs separately. |

### How the policies differ

- **Immediate** ranks checked-in vans by arrival, then vehicle ID. The queue gets the fastest available connectors first. The head of the queue retains priority until it reaches its target.
- **Heuristic** ranks by remaining time minus the AC time needed, breaking ties by departure and ID. It defers energy that fits within 86% of cheaper future capacity through 06:00. A soft target reserves 10% of the site cap. Vans within two slots of their latest uninterrupted DC start override price and the target. Dispatch releases the reserve for the night if that prevents additional misses.
- **Optimized** starts with the best of immediate and four slack rules, each slack rule tried with and without peak shaving. The capacity factors 86%, 100%, 110% and 115% include aggressive deferral options that can spill into the morning. It adds shifted paths, partial moves to lower-price intervals and continuous AC or DC runs. CP-SAT chooses exactly one path per van while enforcing connector counts and metered site energy in every interval.

A missed departure costs more in the objective than the upper bound on all other costs combined. Among schedules with the same number of misses, the solver minimizes energy plus demand plus a $1 penalty per unmet battery kWh. The penalty guides scheduling and is excluded from the bill.

### Reproducible optimization

CP-SAT revisits at most five vans together. One sweep mixes departure times and the next groups nearby departures. After filtering paths against fixed bookings, groups with over 8,192 combinations split again. Each combination has a unique mixed-radix rank. The primary integer cost is multiplied by the number of combinations before adding this rank, so tie-breaking cannot reverse a cost difference.

Each solve uses one worker, seed 6191, integer search without LP relaxation and a 0.25 deterministic time budget. Only proven optimal schedules are read. On a time limit, exact enumeration over the same bounded combinations reproduces the same optimum and tie order. The [solver audit](evaluation/report.md#solver-audit) counts fallbacks across all five settings.

A final fleet-wide flow model minimizes **energy plus nightly demand**. Each van can defer 25 Wh blocks along its time-ordered reservations and available later slots. The original charge curve bounds each draw and every van retains its planned departure energy. The search checks each relevant peak remainder modulo 25 Wh. With the remainder fixed, the minimum flow cost is convex in the block limit, so bisection finds its minimum. Equal bills favor the lower peak. OR-Tools supplies the optimal cost, then NetworkX reconstructs a unique schedule with arbitrary-precision integer ranks and checks the cost again. The [cost comparison](evaluation/report.md#is-the-180-kw-peak-necessary) explains the trade-off. Exact subproblems do not imply a globally optimal fleet schedule.

### What an alert means

At check-in, the forecast adds the planned battery gains to arrival charge. If that projection misses route plus reserve, the engine tries an optimistic exclusive-port replay to distinguish a scheduling conflict from an impossible turnaround. A delay assumes dedicated charging after the original departure. A dispatcher must confirm the port and any replacement van.

All policies retain the same plug across consecutive reservations of the same power class when it remains online. Independent replay rejects double bookings, offline ports, infeasible taper, out-of-window draws and excess site load. The model allows instant handoffs between intervals. Real cable changes, temperatures, battery aging and building loads could change the plan.

## Verification and limitations

```bash
python -m pytest -q
python evaluation/report.py
git diff --exit-code
```

The last command applies in a Git checkout. Both report entry points run 135 policy-nights across five infrastructure settings. Only the marked results block in this file and the full evaluation are refreshed. The test suite checks the committed numbers against a fresh run, exercises the dashboard controls and rejects malformed plans.

This is a simulation with known arrivals and outages. Each shift has its own arrival charge, with no battery carryover between nights. Forecasts use the same frozen plan as replay, so lead time measures the intervention window. The experiment cannot establish real-world alert accuracy or expected savings under a utility's monthly billing rules.

[Kushal Swaraj Ankush](https://github.com/Kushal6191) · [MIT license](LICENSE)
