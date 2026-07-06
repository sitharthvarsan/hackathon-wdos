"""
Forecast & Hiring — will we have enough people, and what do we do about it?

The forecast engine's P25/P50/P75 gaps per practice, drawn so an executive gets
the answer in one glance: bars left of zero = shortage (hire/redeploy), right =
surplus (redeploy from here). All numbers deterministic; this page only draws.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import math
import altair as alt
import pandas as pd
import streamlit as st
from ui._wdos import get_app, cached_forecast, cached_portfolio
from ui._components import inject_css, page_header, kpi_help

st.set_page_config(page_title="WDOS | Forecast & Hiring", page_icon="🔮", layout="wide")
inject_css()

app = get_app()
fc = cached_forecast(app)

page_header("Forecast & Hiring",
            "Supply vs probability-weighted demand per practice — and the hire-vs-redeploy answer",
            "🔮")

cap1, cap2 = st.columns([12, 1])
with cap1:
    st.caption("Demand scenarios: **Conservative** counts only deals ≥65% likely · **Expected** weights "
               "every deal by its probability · **Optimistic** takes all deals at face value. "
               "Gap = available capacity − expected demand.")
with cap2:
    kpi_help("p25_p50_p75")

months = st.segmented_control("Horizon", [3, 6], default=3,
                              format_func=lambda m: f"Next {m} months") or 3
gaps = fc.horizon_3m if months == 3 else fc.horizon_6m

if not gaps:
    st.info("No forecast data for this horizon.")
    st.stop()

rows = []
for g in gaps:
    rows.append({
        "Practice": g.coe,
        "Supply": g.supply_fte,
        "Conservative": g.demand_p25_fte,
        "Expected": g.demand_p50_fte,
        "Optimistic": g.demand_p75_fte,
        "Gap": g.gap_p50,
        # gap range: optimistic-demand → worst gap; conservative-demand → best gap
        "GapWorst": g.supply_fte - g.demand_p75_fte,
        "GapBest":  g.supply_fte - g.demand_p25_fte,
        "Risk": g.risk_level,
    })
df = pd.DataFrame(rows).sort_values("Gap")

shortages = df[df["Risk"] == "SHORTAGE"]
surpluses = df[df["Risk"] == "SURPLUS"]

k1, k2, k3, k4 = st.columns(4)
k1.metric("Practices in shortage", len(shortages), "hire or redeploy", delta_color="inverse")
k2.metric("Practices in surplus", len(surpluses), "redeploy from here", delta_color="off")
total_shortfall = -shortages["Gap"].sum() if len(shortages) else 0.0
k3.metric("Total shortfall", f"{total_shortfall:.0f}% FTE",
          f"≈ {math.ceil(total_shortfall/100)} full-time hires" if total_shortfall else "none",
          delta_color="off")
total_surplus = surpluses["Gap"].sum() if len(surpluses) else 0.0
k4.metric("Redeployable surplus", f"{total_surplus:.0f}% FTE",
          "spare capacity in surplus practices", delta_color="off")

st.divider()

# ── DIVERGING GAP BARS ───────────────────────────────────────────────────────
st.markdown('<div class="sec" style="margin-top:0">The gap, per practice — one glance</div>',
            unsafe_allow_html=True)

base = alt.Chart(df)
bars = base.mark_bar(cornerRadius=3).encode(
    x=alt.X("Gap:Q", title="Gap (FTE %) — left of zero = shortage, right = surplus"),
    y=alt.Y("Practice:N", sort=alt.EncodingSortField(field="Gap", order="ascending"), title=None),
    color=alt.condition(alt.datum.Gap < 0, alt.value("#dc2626"), alt.value("#10b981")),
    tooltip=[
        alt.Tooltip("Practice:N"),
        alt.Tooltip("Supply:Q", title="Available FTE %", format=".0f"),
        alt.Tooltip("Expected:Q", title="Expected demand", format=".0f"),
        alt.Tooltip("Gap:Q", title="Gap (expected)", format="+.0f"),
        alt.Tooltip("Risk:N", title="Verdict"),
    ],
)
# Uncertainty whiskers: gap under optimistic vs conservative demand
range_rule = base.mark_rule(color="#6b7280", strokeWidth=2, opacity=0.6).encode(
    x="GapWorst:Q", x2="GapBest:Q",
    y=alt.Y("Practice:N", sort=alt.EncodingSortField(field="Gap", order="ascending")),
    tooltip=[alt.Tooltip("GapWorst:Q", title="Gap if optimistic demand lands", format="+.0f"),
             alt.Tooltip("GapBest:Q", title="Gap if only high-confidence lands", format="+.0f")],
)
zero = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(color="#111827", strokeDash=[4, 3]).encode(x="x:Q")

st.altair_chart((bars + range_rule + zero).properties(height=max(220, 28 * len(df))),
                use_container_width=True)
st.caption("Grey whisker = how the gap moves between the conservative and optimistic demand scenarios. "
           "A bar whose whisker crosses zero could go either way — watch it.")

with st.expander("Underlying numbers (table)"):
    tdf = df[["Practice", "Supply", "Conservative", "Expected", "Optimistic", "Gap", "Risk"]].copy()
    st.dataframe(tdf.style.format({c: "{:.0f}" for c in
                                   ["Supply", "Conservative", "Expected", "Optimistic", "Gap"]}),
                 hide_index=True, width='stretch')

st.divider()

# ── HIRE vs REDEPLOY ─────────────────────────────────────────────────────────
st.markdown('<div class="sec" style="margin-top:0">The decision: redeploy first, then hire</div>',
            unsafe_allow_html=True)

cA, cB = st.columns(2)
with cA:
    st.markdown('<div style="font-weight:800;color:#991b1b;margin-bottom:6px">Where we are short</div>',
                unsafe_allow_html=True)
    if shortages.empty:
        st.success("No practice is forecast short at this horizon. ✓")
    for r in shortages.itertuples(index=False):
        heads = math.ceil(-r.Gap / 100)
        st.markdown(f"""<div class="wc wc-crit" style="margin:4px 0">
          <div style="display:flex;justify-content:space-between">
            <span style="font-weight:800">{r.Practice}</span>
            <span style="color:#991b1b;font-weight:800">{r.Gap:+.0f}% FTE</span>
          </div>
          <div style="font-size:12px;color:#6b7280;margin-top:2px">
            Needs ≈ {heads} full-time person{'s' if heads != 1 else ''} by the {months}-month mark
            (supply {r.Supply:.0f}% vs expected demand {r.Expected:.0f}%)</div>
        </div>""", unsafe_allow_html=True)

with cB:
    st.markdown('<div style="font-weight:800;color:#065f46;margin-bottom:6px">Where we have room</div>',
                unsafe_allow_html=True)
    if surpluses.empty:
        st.info("No practice shows a large surplus at this horizon.")
    for r in surpluses.sort_values("Gap", ascending=False).head(6).itertuples(index=False):
        st.markdown(f"""<div class="wc wc-ok" style="margin:4px 0">
          <div style="display:flex;justify-content:space-between">
            <span style="font-weight:800">{r.Practice}</span>
            <span style="color:#065f46;font-weight:800">{r.Gap:+.0f}% FTE</span>
          </div>
          <div style="font-size:12px;color:#6b7280;margin-top:2px">
            Spare capacity — first stop for cross-skilling or redeployment before any new hire</div>
        </div>""", unsafe_allow_html=True)

try:
    pf = cached_portfolio(app)
    st.markdown(f"""<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;
      padding:10px 14px;margin-top:10px;font-size:13px;color:#7617A2">
      <b>⚡ Bottom line ({months}-month view):</b> shortfall ≈ {total_shortfall:.0f}% FTE
      ({math.ceil(total_shortfall/100)} heads) against {total_surplus:.0f}% FTE of surplus elsewhere.
      Sequence: 1) staff the confirmed queue in the Decision Hub · 2) redeploy from surplus practices ·
      3) open requisitions only for what remains — the deterministic 6-month hiring gap is
      <b>{pf.headcount_gap_6m:.0f} FTE</b> across {pf.shortage_count_6m} practice(s).
    </div>""", unsafe_allow_html=True)
except Exception:
    pass
