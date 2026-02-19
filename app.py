
import math
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import streamlit as st
from datetime import date, datetime

st.set_page_config(page_title="Barts Electric | Executive Dashboard (Prototype)", layout="wide")

@st.cache_data
def load_data():
    projects = pd.read_csv("projects_sample.csv", parse_dates=["start_date","end_date"])
    pipeline = pd.read_csv("pipeline_sample.csv", parse_dates=["expected_award_date"])
    return projects, pipeline

def money(x):
    if pd.isna(x):
        return ""
    x = float(x)
    sign = "-" if x < 0 else ""
    x = abs(x)
    if x >= 1e9:
        return f"{sign}${x/1e9:.2f}B"
    if x >= 1e6:
        return f"{sign}${x/1e6:.2f}M"
    if x >= 1e3:
        return f"{sign}${x/1e3:.0f}K"
    return f"{sign}${x:,.0f}"

def pct(x):
    if pd.isna(x):
        return ""
    return f"{100*float(x):.1f}%"

def score_project(row):
    # Simple, explainable risk score (0-100)
    # Higher is worse.
    # Drivers: margin erosion, productivity, schedule slip, AR/retainage concentration, CO friction
    contract = row["updated_contract"]
    if contract <= 0:
        return 0.0
    bid_margin = 1 - row["original_estimated_cost"]/max(row["contract_value"], 1.0)
    forecast_margin = 1 - row["eac_cost"]/max(row["updated_contract"], 1.0)
    margin_erosion = max(0.0, bid_margin - forecast_margin)  # worse if forecast < bid
    prod_bad = max(0.0, 1.0 - row["prod_factor"])
    slip = max(0.0, row["schedule_slip_days"]/60.0)  # 60d = 1 unit
    ar_risk = min(1.5, row["ar_balance"]/contract)
    co_friction = 0.0
    # if approved CO is small relative to (simulated) CO potential, friction
    # here we proxy with approved CO / contract value
    co_ratio = row["approved_change_orders"]/max(row["contract_value"], 1.0)
    co_friction = max(0.0, 0.10 - co_ratio) / 0.10  # penalize below 10% in this synthetic set

    score = (
        45*min(1.0, margin_erosion/0.08) +
        25*min(1.0, prod_bad/0.12) +
        15*min(1.0, slip) +
        10*min(1.0, ar_risk) +
        5*min(1.0, co_friction)
    )
    return float(np.clip(score, 0, 100))

def ryg(value, green, yellow, higher_is_better=True):
    # Returns label and emoji for quick scanning
    if higher_is_better:
        if value >= green:
            return "Green", "🟢"
        if value >= yellow:
            return "Yellow", "🟡"
        return "Red", "🔴"
    else:
        if value <= green:
            return "Green", "🟢"
        if value <= yellow:
            return "Yellow", "🟡"
        return "Red", "🔴"

projects, pipeline = load_data()

# Sidebar controls
st.sidebar.header("Controls")
offices = ["All"] + sorted(projects["office"].unique().tolist())
segments = ["All"] + sorted(projects["segment"].unique().tolist())
office_sel = st.sidebar.selectbox("Office", offices, index=0)
segment_sel = st.sidebar.selectbox("Segment", segments, index=0)

scenario = st.sidebar.expander("Scenario toggles", expanded=True)
utilization = scenario.slider("Target field utilization", 0.70, 0.95, 0.85, 0.01)
win_rate_mult = scenario.slider("Pipeline win-rate multiplier", 0.5, 1.5, 1.0, 0.05)
productivity_shift = scenario.slider("Productivity shift (earned/actual)", -0.08, 0.08, 0.0, 0.01)

bonding = st.sidebar.expander("Bonding assumptions", expanded=False)
single_job_limit = bonding.number_input("Single job limit ($)", min_value=5_000_000, max_value=200_000_000, value=50_000_000, step=1_000_000, format="%d")
aggregate_limit = bonding.number_input("Aggregate limit ($)", min_value=50_000_000, max_value=1_000_000_000, value=250_000_000, step=5_000_000, format="%d")

# Filter
df = projects.copy()
if office_sel != "All":
    df = df[df["office"] == office_sel]
if segment_sel != "All":
    df = df[df["segment"] == segment_sel]

# Apply productivity scenario as an EAC sensitivity (simple, transparent)
df["prod_factor_scn"] = np.clip(df["prod_factor"] + productivity_shift, 0.70, 1.25)
df["eac_cost_scn"] = df["original_estimated_cost"] * (1/df["prod_factor_scn"])
df["forecast_margin_scn"] = 1 - (df["eac_cost_scn"]/df["updated_contract"].clip(lower=1.0))

# Risk score
df["risk_score"] = df.apply(score_project, axis=1)

# Enterprise metrics
total_backlog = float((df["updated_contract"] * (1 - df["pct_complete"])).sum())
revenue_to_date = float(df["revenue_to_date"].sum())
forecast_gm_pct = float((df["updated_contract"].sum() - df["eac_cost_scn"].sum()) / df["updated_contract"].sum())
bid_gm_pct = float((df["contract_value"].sum() - df["original_estimated_cost"].sum()) / df["contract_value"].sum())
margin_erosion_pp = (bid_gm_pct - forecast_gm_pct) * 100.0

# Labor capacity proxy
# assume 1 FTE = 1,800 paid hrs/yr, available = paid * utilization
fte = 300 if office_sel == "All" else 120
annual_available = fte * 1800 * utilization
# demand: remaining hours based on budgeted field hours and scenario productivity
df["remaining_budget_hours"] = (df["field_hours_budget"] * (1 - df["pct_complete"])).clip(lower=0)
demand_next_12 = float(df["remaining_budget_hours"].sum() / df["prod_factor_scn"].mean())
labor_gap = demand_next_12 - annual_available

# Cash proxy: AR + retainage outstanding
cash_tied = float((df["ar_balance"] + df["retainage"]).sum())

# Bonding utilization proxy: WIP (contract value * % complete) plus remaining backlog
wip = float((df["updated_contract"] * df["pct_complete"]).sum())
bonding_util = (wip + total_backlog) / aggregate_limit

# Pipeline (probability weighted), scenario multiplier applied
pipe = pipeline.copy()
if office_sel != "All":
    pipe = pipe[pipe["office"] == office_sel]
if segment_sel != "All":
    pipe = pipe[pipe["segment"] == segment_sel]
pipe["prob_adj"] = (pipe["stage_prob"] * win_rate_mult).clip(0, 1)
pipe["weighted_value"] = pipe["opp_value"] * pipe["prob_adj"]
pipe_6m = pipe[pipe["expected_award_date"] <= (pd.Timestamp(date.today()) + pd.Timedelta(days=180))]
weighted_pipeline_6m = float(pipe_6m["weighted_value"].sum())

st.title("Barts Electric | Executive Decision Dashboard (Prototype)")
st.caption("Illustrative prototype using synthetic data. Replace inputs with ERP + WIP + labor feeds to operationalize.")

# KPI row
k1, k2, k3, k4, k5, k6 = st.columns(6)

label, dot = ryg(forecast_gm_pct, green=0.14, yellow=0.11, higher_is_better=True)
k1.metric("Forecast GM%", pct(forecast_gm_pct), f"{dot} vs bid {pct(bid_gm_pct)}")

label2, dot2 = ryg(margin_erosion_pp, green=1.0, yellow=2.5, higher_is_better=False)  # erosion lower is better
k2.metric("Margin erosion (pp)", f"{margin_erosion_pp:.1f}pp", f"{dot2} bid→forecast")

label3, dot3 = ryg(total_backlog, green=90_000_000, yellow=60_000_000, higher_is_better=True)
k3.metric("Remaining backlog", money(total_backlog), f"{dot3} coverage proxy")

label4, dot4 = ryg(labor_gap, green=0.0, yellow=20000.0, higher_is_better=False)
k4.metric("Labor gap (hrs, 12m)", f"{labor_gap:,.0f}", f"{dot4} demand - capacity")

label5, dot5 = ryg(bonding_util, green=0.70, yellow=0.85, higher_is_better=False)
k5.metric("Bonding utilization", pct(bonding_util), f"{dot5} of aggregate limit")

label6, dot6 = ryg(cash_tied, green=25_000_000, yellow=35_000_000, higher_is_better=False)
k6.metric("Cash tied (AR+ret)", money(cash_tied), f"{dot6} working capital")

st.divider()

tab1, tab2, tab3 = st.tabs(["Enterprise Snapshot", "Operations Control", "Project Risk"])

with tab1:
    c1, c2 = st.columns([1.1, 0.9])

    # Backlog by office
    by_off = df.groupby("office").apply(lambda g: (g["updated_contract"]*(1-g["pct_complete"])).sum()).sort_values(ascending=False)
    fig = plt.figure()
    ax = fig.add_subplot(111)
    ax.bar(by_off.index, by_off.values/1e6)
    ax.set_ylabel("Remaining backlog ($M)")
    ax.set_title("Remaining backlog by office")
    ax.tick_params(axis='x', rotation=20)
    st.pyplot(fig, clear_figure=True)

    with c2:
        # Pipeline
        st.subheader("Pipeline (next 6 months)")
        st.write(f"Probability-weighted pipeline: **{money(weighted_pipeline_6m)}**")
        stage_tbl = (pipe_6m.groupby("stage")
                     .agg(opps=("opp_id","count"), value=("opp_value","sum"), weighted=("weighted_value","sum"))
                     .sort_values("weighted", ascending=False))
        stage_tbl["value"] = stage_tbl["value"].map(money)
        stage_tbl["weighted"] = stage_tbl["weighted"].map(money)
        st.dataframe(stage_tbl, use_container_width=True)

    # Margin by segment
    fig2 = plt.figure()
    ax2 = fig2.add_subplot(111)
    seg = df.groupby("segment")["forecast_margin_scn"].mean().sort_values(ascending=False)
    ax2.bar(seg.index, seg.values*100)
    ax2.set_ylabel("Forecast GM% (avg)")
    ax2.set_title("Forecast GM% by segment (avg)")
    ax2.tick_params(axis='x', rotation=20)
    st.pyplot(fig2, clear_figure=True)

with tab2:
    c1, c2 = st.columns(2)

    # Labor demand vs capacity
    fig = plt.figure()
    ax = fig.add_subplot(111)
    labels = ["Available (12m)", "Demand (12m)"]
    vals = [annual_available, demand_next_12]
    ax.bar(labels, [v/1000 for v in vals])
    ax.set_ylabel("Hours (000s)")
    ax.set_title("Labor capacity vs forecast demand (next 12 months)")
    st.pyplot(fig, clear_figure=True)

    # Margin waterfall-ish: bid vs forecast total GP
    with c2:
        st.subheader("Margin bridge (portfolio)")
        bid_gp = float((df["contract_value"] - df["original_estimated_cost"]).sum())
        forecast_gp = float((df["updated_contract"] - df["eac_cost_scn"]).sum())
        delta = forecast_gp - bid_gp

        bridge = pd.DataFrame({
            "Metric": ["Bid gross profit", "Forecast gross profit", "Delta (Forecast - Bid)"],
            "Value": [bid_gp, forecast_gp, delta]
        })
        bridge["Value"] = bridge["Value"].map(money)
        st.table(bridge)

    # Trend: productivity distribution
    fig = plt.figure()
    ax = fig.add_subplot(111)
    ax.hist(df["prod_factor_scn"], bins=14)
    ax.set_title("Productivity distribution (earned/actual)")
    ax.set_xlabel("Productivity factor")
    ax.set_ylabel("Projects")
    st.pyplot(fig, clear_figure=True)

    # Top drivers: biggest margin erosion
    st.subheader("Largest margin erosion projects (bid GM% minus forecast GM%)")
    tmp = df.copy()
    tmp["bid_gm"] = 1 - (tmp["original_estimated_cost"]/tmp["contract_value"].clip(lower=1.0))
    tmp["erosion_pp"] = (tmp["bid_gm"] - tmp["forecast_margin_scn"]) * 100
    cols = ["project_id","office","segment","status","pct_complete","erosion_pp","schedule_slip_days","ar_balance"]
    view = tmp.sort_values("erosion_pp", ascending=False).head(12)[cols].copy()
    view["pct_complete"] = view["pct_complete"].map(pct)
    view["erosion_pp"] = view["erosion_pp"].map(lambda x: f"{x:.1f}pp")
    view["ar_balance"] = view["ar_balance"].map(money)
    st.dataframe(view, use_container_width=True)

with tab3:
    st.subheader("Project risk register (top 20)")
    risk = df.copy()
    risk["remaining_value"] = risk["updated_contract"] * (1 - risk["pct_complete"])
    risk = risk.sort_values(["risk_score","remaining_value"], ascending=[False, False]).head(20)

    show = risk[["project_id","office","segment","customer","status","pct_complete","risk_score","remaining_value","schedule_slip_days","ar_balance"]].copy()
    show["pct_complete"] = show["pct_complete"].map(pct)
    show["remaining_value"] = show["remaining_value"].map(money)
    show["ar_balance"] = show["ar_balance"].map(money)
    show["risk_score"] = show["risk_score"].map(lambda x: f"{x:.0f}")
    st.dataframe(show, use_container_width=True)

    st.markdown("### Risk scoring logic (plain English)")
    st.write(
        "Risk score is a transparent blend of margin erosion, productivity degradation, schedule slip, and working-capital exposure. "
        "In production, replace these proxies with ERP job-cost, timesheet, schedule, and change order system signals."
    )

st.divider()
st.caption("Prototype notes: Replace the CSVs with ERP extracts, automate refresh, and align KPI thresholds to Barts leadership expectations.")
