"""
Risk Watchlist — every structural workforce risk as an actionable worklist.

The backend risk engine identifies burnout, over-allocation, single-point-of-
exposure, resignation, and concentration risks. Until now only the COUNTS were
shown; this page surfaces every individual item with its evidence and a route
to act on it (Employee 360 / Project Health). Pure consumer of risk_report().
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st
from ui._wdos import get_app, cached_risk
from ui._components import inject_css, page_header
from ui._drawer import open_employee_drawer

st.set_page_config(page_title="WDOS | Risk Watchlist", page_icon="⚠️", layout="wide")
inject_css()

app = get_app()
risk = cached_risk(app)

page_header("Risk Watchlist",
            "Every structural workforce risk, ranked — with the evidence and the route to act",
            "⚠️")

TYPE_META = {
    "BURNOUT":         ("🔥 Burnout",             "Staff on 3+ concurrent projects"),
    "OVER_ALLOCATION": ("📈 Over-allocation",     "Committed beyond 100% capacity"),
    "SPE":             ("🎯 Single Point of Exposure", "Project with only one assessed expert"),
    "RESIGNATION":     ("🚪 Resignation",          "Departing staff with live projects"),
    "CONCENTRATION":   ("🏦 Concentration",        "Too much delivery concentrated in one place"),
}
SEV_STYLE = {
    "CRITICAL": ("#fee2e2", "#991b1b"),
    "HIGH":     ("#fef3c7", "#92400e"),
    "MEDIUM":   ("#eef0f4", "#4b5563"),
}

summary = risk.summary()
n_crit, n_high = len(risk.critical), len(risk.high)

# ── SUMMARY STRIP ────────────────────────────────────────────────────────────
k = st.columns(6)
k[0].metric("Total Risk Items", len(risk.items))
k[1].metric("Critical", n_crit, "act this week", delta_color="inverse")
k[2].metric("High", n_high, "monitor closely", delta_color="inverse")
for i, (t, (label, _)) in enumerate(list(TYPE_META.items())[:3], start=3):
    k[i].metric(label.split(" ", 1)[1], summary.get(t, 0))

st.caption(f"As of {risk.as_of} · identified by the deterministic risk engine from "
           "live allocation, skill, and employee data — nothing here is AI-generated.")

st.divider()

# ── FILTERS ──────────────────────────────────────────────────────────────────
fc1, fc2 = st.columns([1.2, 2])
with fc1:
    sev_filter = st.segmented_control(
        "Severity", ["All", "CRITICAL", "HIGH", "MEDIUM"], default="All")
with fc2:
    type_options = ["All"] + [t for t in TYPE_META if summary.get(t, 0) > 0]
    type_filter = st.segmented_control(
        "Risk type", type_options, default="All",
        format_func=lambda t: TYPE_META.get(t, (t,))[0] if t != "All" else "All")

items = risk.items
if sev_filter and sev_filter != "All":
    items = [r for r in items if r.severity == sev_filter]
if type_filter and type_filter != "All":
    items = [r for r in items if r.risk_type == type_filter]

# CRITICAL first, then HIGH, then MEDIUM
sev_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
items = sorted(items, key=lambda r: (sev_rank.get(r.severity, 3), r.risk_type))

st.markdown(f'<div class="sec">{len(items)} risk item(s)</div>', unsafe_allow_html=True)

# ── WORKLIST ─────────────────────────────────────────────────────────────────
for idx, r in enumerate(items[:80]):
    bg, fg = SEV_STYLE.get(r.severity, ("#eef0f4", "#4b5563"))
    tlabel, tdesc = TYPE_META.get(r.risk_type, (r.risk_type, ""))
    affected = ""
    if r.affected_projects:
        affected += f" · projects: {', '.join(r.affected_projects[:3])}"
        if len(r.affected_projects) > 3:
            affected += f" +{len(r.affected_projects)-3} more"
    if r.affected_employees and r.entity_type != "EMPLOYEE":
        affected += f" · staff: {', '.join(r.affected_employees[:3])}"

    card, action = st.columns([5, 1])
    with card:
        st.markdown(f"""<div class="wc" style="margin:4px 0">
          <div style="display:flex;justify-content:space-between;align-items:flex-start">
            <div>
              <span style="font-weight:800;color:#111827">{tlabel}</span>
              <span style="color:#6b7280;font-size:13px"> · {r.entity} ({r.entity_type.title()})</span>
            </div>
            <span style="background:{bg};color:{fg};padding:2px 10px;border-radius:20px;
                         font-size:11px;font-weight:800">{r.severity}</span>
          </div>
          <div style="font-size:13px;color:#374151;margin-top:4px">{r.description}</div>
          <div style="font-size:11px;color:#9ca3af;margin-top:3px">{tdesc}{affected}</div>
        </div>""", unsafe_allow_html=True)
    with action:
        if r.entity_type == "EMPLOYEE":
            if st.button("👤 360°", key=f"risk_{idx}_{r.entity}", width='stretch',
                         help=f"Open {r.entity} in the 360 drawer — filters stay put"):
                open_employee_drawer(r.entity)
        elif r.entity_type == "PROJECT":
            if st.button("🩺 Health", key=f"risk_{idx}_{r.entity}", width='stretch',
                         help="Open Project Health"):
                st.switch_page("pages/3_Project_Health.py")

if len(items) > 80:
    st.caption(f"Showing the first 80 of {len(items)} items — tighten the filters to see the rest.")
if not items:
    st.success("No risk items match the current filters. ✓")
