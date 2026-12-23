# ChargeDesk · dispatch evaluation

Seed 6191. Each policy sees identical routes, arrivals, tariffs and outages. Wednesday is replayed once with two DC ports offline and once with 14 late returns. The pooled result weights those two stress cases as full nights. It does not estimate how often disruptions occur in a real fleet.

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

### DC outage only

| Policy | Ready | Energy | Saved | Demand | Total | Peak kW | Alerts | Lead min | Targets |
|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|
| Immediate | 40/40 (100.00%) | $370.05 | 0.00% | $81.00 | $451.05 | 180.0 | 0 | — | met / base |
| Heuristic | 40/40 (100.00%) | $326.28 | 11.83% | $72.90 | $399.18 | 162.0 | 0 | — | met / met |
| Optimized | 40/40 (100.00%) | $254.88 | 31.12% | $67.77 | $322.65 | 150.6 | 0 | — | met / met |

## Is the 180 kW peak necessary?

No. The heuristic serves all normal departures at 162 kW. The optimizer uses more power because seven cheap hours can save up to $0.63 per extra kW (7 × $0.09), against a $0.45 demand fee. No single interval forces all policies to reach the cap.

For full readiness let E be the minimum grid kWh after conversion losses and P the nightly peak in kW. At most 7P kWh can cost $0.10. All other energy costs at least $0.19. Including demand, every feasible bill is at least 0.19E − 0.18P dollars. The table evaluates this lower bound at 162 kW, which also bounds any lower peak. This comparison explains the choice over 162 kW without claiming that 180 kW is globally optimal.

| Night | First optimized peak | Peak kW | Minimum grid kWh | Bill floor at ≤162 kW | Optimized bill |
|:--|:--|--:|--:|--:|--:|
| Monday | 23:00–23:15 | 180.0 | 1567.59 | $268.68 | $265.44 |
| Tuesday | 23:00–23:15 | 180.0 | 1425.97 | $241.77 | $238.54 |
| Wednesday | 23:00–23:15 | 180.0 | 1716.77 | $297.03 | $293.79 |
| Thursday | 23:00–23:15 | 180.0 | 1442.67 | $244.95 | $241.71 |
| Friday | 23:00–23:15 | 180.0 | 1525.75 | $260.73 | $257.50 |
| Saturday | 23:00–23:15 | 180.0 | 1646.97 | $283.76 | $280.53 |
| Sunday | 23:00–23:15 | 180.0 | 1652.84 | $284.88 | $281.65 |

During the outage and late returns, fewer vans or ports can use the cheap intervals. The fleet-wide power adjustment can trade energy cost for a smaller peak while keeping each planned departure charge fixed.

## Infrastructure sensitivity

Each row covers all nine nights. Savings use immediate charging at that row’s capacity. Port changes keep three DC units. Short kWh is the total unmet battery energy, which matters when comparing cheaper incomplete schedules.

| Ports | Cap kW | Policy | Ready | Energy | Saved | Demand | Total | Peak kW | Short kWh | Targets |
|--:|--:|:--|--:|--:|--:|--:|--:|--:|--:|:--|
| 10 | 180 | Heuristic | 98.61% | $2,240.34 | 30.38% | $657.03 | $2,897.37 | 164.1 | 79.92 | met / met |
| 10 | 180 | Optimized | 98.61% | $1,790.16 | 44.37% | $718.15 | $2,508.31 | 180.0 | 79.92 | met / met |
| 12 | 180 | Heuristic | 98.61% | $2,206.43 | 31.90% | $657.03 | $2,863.45 | 164.1 | 79.92 | met / met |
| 12 | 180 | Optimized | 98.61% | $1,749.57 | 46.00% | $711.32 | $2,460.88 | 180.0 | 79.92 | met / met |
| 14 | 180 | Heuristic | 98.61% | $2,166.30 | 33.34% | $657.03 | $2,823.33 | 164.1 | 79.92 | met / met |
| 14 | 180 | Optimized | 98.61% | $1,714.18 | 47.25% | $721.44 | $2,435.62 | 180.0 | 79.92 | met / met |
| 12 | 144 | Heuristic | 98.33% | $2,675.76 | 10.62% | $531.36 | $3,207.12 | 144.0 | 82.70 | met / met |
| 12 | 144 | Optimized | 98.61% | $2,003.71 | 33.07% | $581.31 | $2,585.02 | 144.0 | 99.24 | met / met |
| 12 | 216 | Heuristic | 98.61% | $1,827.56 | 46.04% | $787.32 | $2,614.88 | 194.4 | 79.92 | met / met |
| 12 | 216 | Optimized | 98.61% | $1,617.08 | 52.26% | $818.24 | $2,435.32 | 216.0 | 79.92 | met / met |

## Solver audit

Across 45 optimized nights, CP-SAT proved 909 of 909 path subproblems optimal. Exact fallback count = 0. No partial solution enters the schedule. Ties use a unique integer rank. Power allocation uses exact integer flow with a separate tie-break over the full reservation sequence.

## Night ledger

| Night | Policy | Ready | Grid kWh | Short kWh | Energy | Demand | Peak kW | Alerts | Lead min | Search |
|:--|:--|--:|--:|--:|--:|--:|--:|--:|--:|:--|
| Monday | Immediate | 40/40 | 1567.60 | 0.00 | $352.00 | $81.00 | 180.0 | 0 | — | Rule |
| Monday | Heuristic | 40/40 | 1567.60 | 0.00 | $228.82 | $72.90 | 162.0 | 0 | — | Rule |
| Monday | Optimized | 40/40 | 1567.60 | 0.00 | $184.44 | $81.00 | 180.0 | 0 | — | Local optimum |
| Tuesday | Immediate | 40/40 | 1425.97 | 0.00 | $345.12 | $81.00 | 180.0 | 0 | — | Rule |
| Tuesday | Heuristic | 40/40 | 1425.98 | 0.00 | $178.33 | $72.90 | 162.0 | 0 | — | Rule |
| Tuesday | Optimized | 40/40 | 1425.98 | 0.00 | $157.54 | $81.00 | 180.0 | 0 | — | Local optimum |
| Wednesday | Immediate | 40/40 | 1716.78 | 0.00 | $373.93 | $81.00 | 180.0 | 0 | — | Rule |
| Wednesday | Heuristic | 40/40 | 1716.78 | 0.00 | $278.00 | $72.90 | 162.0 | 0 | — | Rule |
| Wednesday | Optimized | 40/40 | 1716.78 | 0.00 | $212.79 | $81.00 | 180.0 | 0 | — | Local optimum |
| Thursday | Immediate | 40/40 | 1442.68 | 0.00 | $347.41 | $81.00 | 180.0 | 0 | — | Rule |
| Thursday | Heuristic | 40/40 | 1442.68 | 0.00 | $184.47 | $72.90 | 162.0 | 0 | — | Rule |
| Thursday | Optimized | 40/40 | 1442.68 | 0.00 | $160.71 | $81.00 | 180.0 | 0 | — | Local optimum |
| Friday | Immediate | 40/40 | 1525.75 | 0.00 | $364.17 | $81.00 | 180.0 | 0 | — | Rule |
| Friday | Heuristic | 40/40 | 1525.76 | 0.00 | $213.70 | $72.90 | 162.0 | 0 | — | Rule |
| Friday | Optimized | 40/40 | 1525.76 | 0.00 | $176.50 | $81.00 | 180.0 | 0 | — | Local optimum |
| Saturday | Immediate | 40/40 | 1646.98 | 0.00 | $365.45 | $81.00 | 180.0 | 0 | — | Rule |
| Saturday | Heuristic | 40/40 | 1646.98 | 0.00 | $256.80 | $72.90 | 162.0 | 0 | — | Rule |
| Saturday | Optimized | 40/40 | 1646.98 | 0.00 | $199.53 | $81.00 | 180.0 | 0 | — | Local optimum |
| Sunday | Immediate | 40/40 | 1652.85 | 0.00 | $376.93 | $81.00 | 180.0 | 0 | — | Rule |
| Sunday | Heuristic | 40/40 | 1652.86 | 0.00 | $255.71 | $72.90 | 162.0 | 0 | — | Rule |
| Sunday | Optimized | 40/40 | 1652.85 | 0.00 | $200.65 | $81.00 | 180.0 | 0 | — | Local optimum |
| DC outage | Immediate | 40/40 | 1716.78 | 0.00 | $370.05 | $81.00 | 180.0 | 0 | — | Rule |
| DC outage | Heuristic | 40/40 | 1716.77 | 0.00 | $326.28 | $72.90 | 162.0 | 0 | — | Rule |
| DC outage | Optimized | 40/40 | 1716.78 | 0.00 | $254.88 | $67.77 | 150.6 | 0 | — | Local optimum |
| Late returns | Immediate | 35/40 | 1610.40 | 97.86 | $345.13 | $81.00 | 180.0 | 5 | 45 | Rule |
| Late returns | Heuristic | 35/40 | 1629.90 | 79.92 | $284.32 | $73.83 | 164.1 | 5 | 45 | Rule |
| Late returns | Optimized | 35/40 | 1629.90 | 79.92 | $202.53 | $76.55 | 170.1 | 5 | 45 | Local optimum |

Each restricted path selection is exact at its turn. The two sweeps and subsequent power adjustment do not certify a global optimum. Rule denotes a direct policy.

## Optimized check-in alerts

- Late returns, 60 min lead. VAN-04 projected 68.7% at 04:15 vs 76.7% required (7.12 kWh short). Even exclusive charging falls short. Swap the route to a ready spare or delay by at least 15 min with 50 kW reserved after departure.
- Late returns, 45 min lead. VAN-19 projected 62.2% at 05:15 vs 79.1% required (16.53 kWh short). Even exclusive charging falls short. Swap the route to a ready spare or delay by at least 30 min with 50 kW reserved after departure.
- Late returns, 45 min lead. VAN-12 projected 53.8% at 06:00 vs 86.7% required (29.32 kWh short). Even exclusive charging falls short. Swap the route to a ready spare or delay by at least 60 min with 50 kW reserved after departure.
- Late returns, 30 min lead. VAN-10 projected 62.8% at 06:30 vs 68.3% required (3.70 kWh short). Even exclusive charging falls short. Swap the route to a ready spare or delay by at least 15 min with 50 kW reserved after departure.
- Late returns, 45 min lead. VAN-15 projected 64.8% at 07:30 vs 90.9% required (23.26 kWh short). Even exclusive charging falls short. Swap the route to a ready spare or delay by at least 45 min with 50 kW reserved after departure.

## Accounting

A departure counts once if battery Wh meet route plus reserve. Metered Wh include conversion losses. Energy is summed before rounding to cents. Demand is charged on each night’s largest 15-minute average. The reported peak is the maximum across nights. Forecasts use the published plan and perfect arrival information. Lead time measures the response window, not predictive accuracy. See the [dispatch assumptions](../README.md).
