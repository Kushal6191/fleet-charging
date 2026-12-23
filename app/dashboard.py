"""Interactive shift review for the simulation and its counterfactuals."""

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fleet.data import DAYS, SLOTS, band, clock, scenario
from fleet.simulator import POLICIES, Result, simulate

GREEN = "#007565"
BLUE = "#3865a8"
RUST = "#bd432d"
MUTED = "#98a9b8"


@st.cache_data(show_spinner=False, max_entries=100)
def run_night(day: str, policy: str, ports: int, cap: int) -> Result:
    """Keep selector changes responsive without sharing mutable plot objects."""
    return simulate(scenario(day, ports=ports, cap_kw=cap), policy)


def frame(height: int) -> go.Figure:
    """Use one local-time axis across both charts, including midnight."""
    fig = go.Figure()
    ticks = list(range(0, SLOTS + 1, 8))
    fig.update_layout(
        height=height,
        margin=dict(l=0, r=12, b=12, t=8),
        showlegend=False,
        plot_bgcolor="#f6f9fa",
        paper_bgcolor="white",
        font_color="#35516a",
        xaxis=dict(
            range=[0, SLOTS],
            tickvals=ticks,
            ticktext=[clock(t) for t in ticks],
            gridcolor="#dce5ea",
            fixedrange=True,
        ),
        yaxis=dict(fixedrange=True),
    )
    return fig


def timeline(run: Result, focus: str) -> go.Figure:
    """Draw one bar per reservation and stripe unavailable connector hours."""
    fig = frame(370)
    risk = {a.van for a in run.alerts}
    rows = run.plan.bookings
    colors, labels = [], []
    for b in rows:
        color = RUST if b.van in risk else (GREEN if b.port.startswith("AC") else BLUE)
        colors.append(color if focus in ("All vans", b.van) else "#d8e1e6")
        labels.append(
            f"{b.van} · {b.port}<br>{clock(b.slot)}–{clock(b.slot + 1)}"
            f"<br>{b.wh / 1000:.2f} kWh · {b.wh / 250:.1f} kW"
        )
    fig.add_bar(
        orientation="h",
        y=[b.port for b in rows],
        x=[1] * len(rows),
        base=[b.slot for b in rows],
        width=0.76,
        marker_color=colors,
        marker_line=dict(color="white", width=0.6),
        text=labels,
        textposition="none",
        hovertemplate="%{text}<extra></extra>",
    )
    for port in run.night.ports:
        if port.outage:
            start, end = port.outage
            fig.add_bar(
                orientation="h",
                y=[port.name],
                x=[end - start],
                base=[start],
                width=0.76,
                marker_color=MUTED,
                marker_pattern_shape="/",
                hovertemplate=f"{port.name} offline · {clock(start)}–{clock(end)}<extra></extra>",
            )
    fig.update_layout(barmode="overlay")
    fig.update_yaxes(
        categoryorder="array",
        categoryarray=[p.name for p in run.night.ports],
        autorange="reversed",
        tickmode="array",
        tickvals=[p.name for p in run.night.ports],
        type="category",
    )
    return fig


def load_chart(run: Result) -> go.Figure:
    fig = frame(225)
    for start, end, color in ((0, 20, "#fff2e7"), (28, 56, "#e1f4ee")):
        fig.add_vrect(x0=start, x1=end, fillcolor=color, line_width=0, layer="below")
    values = [wh / 250 for wh in run.load]
    notes = [f"{clock(t)} · {band(t)} · {run.night.tariff.rate(t)}¢/kWh" for t in range(SLOTS)]
    fig.add_scatter(
        x=list(range(SLOTS + 1)),
        y=values + [values[-1]],
        mode="lines",
        line=dict(shape="hv", color=GREEN, width=2),
        fill="tozeroy",
        fillcolor="rgba(0,117,101,0.12)",
        text=notes + ["End of shift"],
        hovertemplate="%{text}<br>%{y:.1f} kW<extra></extra>",
    )
    fig.add_hline(
        y=run.night.cap_kw,
        line_color=RUST,
        line_dash="dot",
        annotation_text=f"{run.night.cap_kw} kW cap",
        annotation_position="top right",
    )
    fig.update_yaxes(range=[0, run.night.cap_kw * 1.22], title="kW")
    return fig


def roster(run: Result) -> pd.DataFrame:
    """Surface late, undercharged departures first."""
    rows = []
    for d in sorted(run.departures, key=lambda item: (item.ready, item.van.departure)):
        v = d.van
        rows.append(
            {
                "Van": v.name,
                "Status": "Ready" if d.ready else "At risk",
                "Arrives": clock(v.arrival),
                "Leaves": clock(v.departure),
                "Arrival SoC": f"{v.initial / v.capacity:.1%}",
                "Projected": f"{d.final / v.capacity:.1%}",
                "Required": f"{v.target / v.capacity:.1%}",
                "Short kWh": round(d.deficit / 1000, 2),
                "Route kWh": round(v.route / 1000, 2),
                "Reserve kWh": round(v.reserve / 1000, 2),
                "Pack kWh": v.capacity / 1000,
            }
        )
    return pd.DataFrame(rows)


def schedule(run: Result) -> pd.DataFrame:
    """Expose the same slot-level meter quantities as the Gantt view."""
    return pd.DataFrame(
        [
            {
                "Slot": b.slot,
                "Start": clock(b.slot),
                "End": clock(b.slot + 1),
                "Port": b.port,
                "Van": b.van,
                "Grid Wh": b.wh,
                "Average kW": b.wh / 250,
                "Rate cents/kWh": run.night.tariff.rate(b.slot),
            }
            for b in run.plan.bookings
        ]
    )


def status_color(value: str) -> str:
    if value == "Ready":
        return "color: #005b50; background-color: #e2f5ed"
    return "color: #922f20; background-color: #ffe9df"


def exceptions(run: Result) -> None:
    st.subheader("Check-in alerts")
    if not run.alerts:
        st.success("Every scheduled departure has its route energy and reserve.")
    for a in run.alerts:
        with st.expander(
            f"{a.van} · {clock(a.departure)} departure · {a.lead_minutes} min lead",
            expanded=a == run.alerts[0],
        ):
            st.markdown(f"**{clock(a.issued)}** · {a.message}")
            st.write(a.action)
    st.caption(
        "Review at actual arrival. Suggested changes require dispatcher approval "
        "and a fresh capacity check."
    )


def main() -> None:
    st.set_page_config(page_title="ChargeDesk · Dispatch", layout="wide")
    with st.sidebar:
        st.title("ChargeDesk")
        st.caption("DEPOT OPERATIONS  /  SIMULATION")
        day = st.selectbox("Return night", DAYS, index=8)
        policy = st.radio("Dispatch policy", POLICIES, index=2)
        st.divider()
        st.subheader("Infrastructure")
        ports = st.select_slider("Charging ports", (10, 12, 14), value=12)
        cap = st.select_slider("Site cap (kW)", (144, 180, 216), value=180)
        st.caption(f"{ports - 3} × 11 kW AC  ·  3 × 50 kW DC")
        st.divider()
        st.markdown("**Energy tariff**")
        st.caption(
            "16:00–21:00   ·   Peak 34¢/kWh  \n21:00–23:00   ·   Mid 19¢/kWh  \n"
            "23:00–06:00   ·   Off-peak 10¢/kWh  \n06:00–10:00   ·   Mid 19¢/kWh"
        )
        st.caption("Demand proxy · $0.45/kW per night")
    run = run_night(day, policy, ports, cap)
    base = run_night(day, "Immediate", ports, cap)
    saving = 1 - run.bill.energy / base.bill.energy
    st.title(f"{day} · Departure board")
    st.caption(
        f"{policy}  /  {run.plan.status}  ·  40 vans  ·  16:00 to 10:00 next day  ·  Local time"
    )
    if day == "DC outage":
        st.info("DC-1 and DC-2 are offline from 22:00 to 06:00. Hatched intervals show the outage.")
    elif day == "Late returns":
        st.info(
            "14 vans return within 2½ hours of departure. Review the shortfalls before assigning routes."
        )
    a, b, c, d = st.columns(4)
    a.metric("Departure readiness", f"{run.readiness:.1%}", border=True)
    b.metric("Energy cost", f"${run.bill.energy / 100000:,.2f}", border=True)
    c.metric("Peak load", f"{run.peak_kw:g} kW", border=True)
    d.metric("Alerts", len(run.alerts), border=True)
    readiness = "Met" if run.readiness >= 0.98 else "Missed"
    price = (
        "Baseline"
        if policy == "Immediate"
        else ("Met" if 10 * run.bill.energy <= 9 * base.bill.energy else "Missed")
    )
    st.caption(
        f"{readiness} · 98% readiness target     |     {price} · 10% energy target "
        f"({saving:.2%} saved vs immediate)     |     Demand USD {run.bill.demand / 100000:,.2f}"
        f"     |     Total USD {run.bill.total / 100000:,.2f}"
    )
    load, alerts = st.columns([1.8, 1], gap="large")
    with load:
        st.subheader("Site load")
        st.plotly_chart(load_chart(run), width="stretch", theme=None)
        st.caption("Peach · peak price   /   Green · off-peak   /   Gray · mid-price")
    with alerts:
        exceptions(run)
    st.divider()
    title, select = st.columns([2, 1])
    title.subheader("Port assignments")
    title.caption("Blue · DC   /   Teal · AC   /   Rust · at risk   /   Hover for metered energy")
    focus = select.selectbox("Highlight van", ["All vans"] + [v.name for v in run.night.vans])
    st.plotly_chart(timeline(run, focus), width="stretch", theme=None)
    stem = f"{day.lower().replace(' ', '-')}-{policy.lower()}-{ports}p-{cap}kw"
    st.download_button(
        "Export full schedule",
        schedule(run).to_csv(index=False),
        file_name=f"{stem}-schedule.csv",
        mime="text/csv",
    )
    st.subheader("Van readiness")
    table = roster(run)
    if st.checkbox("Show only at-risk departures"):
        table = table[table["Status"] == "At risk"]
    st.dataframe(
        table.style.map(status_color, subset=["Status"]).format(precision=2),
        hide_index=True,
        width="stretch",
    )
    st.download_button(
        "Export visible departures",
        table.to_csv(index=False),
        file_name=f"{stem}-departures.csv",
        mime="text/csv",
    )


if __name__ == "__main__":
    main()
