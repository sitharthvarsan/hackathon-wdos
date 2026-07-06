"""
Current-State Allocation Report — Problem Statement Use Case 3.

Live view of who is allocated where, at what utilisation, and who is freeing up —
so the RM team can spot reallocation opportunities without manager knowledge.
Plus shadow-resource detection and an honest billability data-gap disclosure.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st
from ui._wdos import (get_app, cached_allocation_report, cached_allocation_summary,
                      cached_shadow, cached_insights)
from ui._components import inject_css, chip, page_header
from ui._drawer import open_employee_drawer

st.set_page_config(page_title="WDOS | Allocation Report", page_icon="📋", layout="wide")
inject_css()

app = get_app()
df = cached_allocation_report(app)
summary = cached_allocation_summary(app)

page_header("Current-State Allocation Report",
            "Who is allocated where, at what utilisation, and who is about to free up",
            "📋")

# ── UTILISATION SUMMARY ──────────────────────────────────────────────────────
c1, c2, c3, c4, c5 = st.columns(5)
c1.markdown(f"""<div class="wc wc-crit"><div class="hero-num" style="color:#991b1b">{summary.over_allocated}</div>
  <div class="hero-label">Over-allocated</div><div style="font-size:11px;color:#6b7280">&gt;100% committed</div></div>""",
  unsafe_allow_html=True)
c2.markdown(f"""<div class="wc"><div class="hero-num" style="color:#374151">{summary.fully_utilised}</div>
  <div class="hero-label">Fully utilised</div><div style="font-size:11px;color:#6b7280">90–100%</div></div>""",
  unsafe_allow_html=True)
c3.markdown(f"""<div class="wc wc-warn"><div class="hero-num" style="color:#92400e">{summary.partially_available}</div>
  <div class="hero-label">Partly available</div><div style="font-size:11px;color:#6b7280">has spare capacity</div></div>""",
  unsafe_allow_html=True)
c4.markdown(f"""<div class="wc wc-ok"><div class="hero-num" style="color:#065f46">{summary.on_bench}</div>
  <div class="hero-label">On the bench</div><div style="font-size:11px;color:#6b7280">0% allocated</div></div>""",
  unsafe_allow_html=True)
c5.markdown(f"""<div class="wc wc-ok"><div class="hero-num" style="color:#065f46">{summary.ending_within_30d}</div>
  <div class="hero-label">Freeing up ≤30d</div><div style="font-size:11px;color:#6b7280">{summary.ending_within_60d} within 60d</div></div>""",
  unsafe_allow_html=True)

st.markdown(f"""<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;padding:10px 14px;margin-top:10px;font-size:13px;color:#7617A2">
  <b>⚡ Reallocation opportunity:</b> {summary.partially_available + summary.on_bench} people have spare capacity
  and {summary.ending_within_30d} more free up within 30 days — while {summary.over_allocated} are over-committed.
  Rebalance before hiring.
</div>""", unsafe_allow_html=True)

try:
    _ins = cached_insights(app)["bench"]
    st.markdown(f"""<div style="background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:10px 14px;margin-top:6px;font-size:13px;color:#92400e">
      <b>Bench composition (mined from allocation history):</b>
      {_ins['never_deployed']} of the {_ins['total']} bench people have <b>never been on a client
      project</b> — a first-deployment pool that needs shadowing/pairing, not just assignment.
      And {_ins['junior_share']:.0%} of the bench is junior (grade tier ≤ 2) — spare capacity is
      plentiful but <b>junior-heavy</b>; senior capacity is the real constraint.
    </div>""", unsafe_allow_html=True)
except Exception:
    pass

st.divider()

tab_report, tab_free, tab_shadow, tab_gap = st.tabs([
    "👥 Allocation Report", "📆 Freeing Up Soon", "👻 Shadow Resources", "⚠️ Data Gap",
])

BAND_LABEL = {"OVER": "🔴 Over-allocated", "FULL": "⚪ Fully utilised",
              "PARTIAL": "🟡 Partly available", "BENCH": "🟢 Bench"}

# ── FULL REPORT ──────────────────────────────────────────────────────────────
with tab_report:
    fcol1, fcol2 = st.columns([1, 3])
    with fcol1:
        bands = st.multiselect("Utilisation", list(BAND_LABEL.keys()),
                               default=list(BAND_LABEL.keys()),
                               format_func=lambda b: BAND_LABEL[b])
        coes = sorted(df["coe"].dropna().unique().tolist())
        coe_sel = st.multiselect("Practice area", coes, default=[])
    view = df[df["utilisation_band"].isin(bands)]
    if coe_sel:
        view = view[view["coe"].isin(coe_sel)]

    show = view.copy()
    show["Utilisation"] = show["utilisation_band"].map(BAND_LABEL)
    show["Next Free"] = pd.to_datetime(show["next_free_date"]).dt.date.astype(str).replace("NaT", "—")
    show = show.rename(columns={
        "employee_id": "Employee", "job_name": "Role", "coe": "Practice",
        "active_project_count": "Projects", "utilisation_pct": "Allocated %",
    })[["Employee", "Role", "Practice", "Projects", "Allocated %", "Utilisation", "Next Free"]]
    st.caption(f"{len(show)} of {len(df)} Delivery employees · "
               "**click any row, then open the full Employee 360° profile**")
    event = st.dataframe(
        show, hide_index=True, width='stretch', height=460,
        on_select="rerun", selection_mode="single-row", key="alloc_table",
    )
    sel_rows = event.selection.rows if event and event.selection else []
    if sel_rows:
        picked = str(show.iloc[sel_rows[0]]["Employee"])
        st.session_state.profile_emp = picked
        bc1, bc2, bc3 = st.columns([2.4, 1.4, 2.2])
        with bc1:
            st.success(f"Selected **{picked}**")
        with bc2:
            if st.button("👁 Quick peek", width='stretch'):
                open_employee_drawer(picked)
        with bc3:
            if st.button(f"👤 Open {picked} — Employee 360° →", width='stretch',
                         type="primary"):
                st.switch_page("pages/7_Employee_360.py")

# ── FREEING UP ───────────────────────────────────────────────────────────────
with tab_free:
    st.caption("People whose current allocation ends soon — pre-assign them to "
               "confirmed pipeline demand before they hit the bench.")
    soon = df[(df["days_to_free"] >= 0) & (df["days_to_free"] <= 60)].copy()
    soon = soon.sort_values("days_to_free")
    soon["Next Free"] = pd.to_datetime(soon["next_free_date"]).dt.date.astype(str)
    soon = soon.rename(columns={
        "employee_id": "Employee", "job_name": "Role", "coe": "Practice",
        "days_to_free": "Days Until Free", "utilisation_pct": "Current %",
    })[["Employee", "Role", "Practice", "Current %", "Days Until Free", "Next Free"]]
    st.dataframe(soon, hide_index=True, width='stretch', height=460)

# ── SHADOW RESOURCES ─────────────────────────────────────────────────────────
with tab_shadow:
    shadow = cached_shadow(app)
    st.markdown(f"""<div class="wc wc-warn">
      <b>{summary.shadow_employees} employees</b> are logging time against
      <b>{summary.shadow_pairs} project assignments</b> they are <b>not formally allocated to</b>.
      This is hidden, uncosted effort that inflates real team sizes and erodes billability.
    </div>""", unsafe_allow_html=True)
    st.caption("Shadow = timesheet activity on a project with no matching current allocation. "
               "Decision: formalise the allocation (so cost is tracked) or stop the unplanned work.")
    if not shadow.empty:
        sv = shadow.rename(columns={
            "employee_id": "Employee", "project_id": "Project",
            "timesheet_entries": "Timesheet Entries",
        }).head(200)
        st.dataframe(sv, hide_index=True, width='stretch', height=400)

# ── DATA GAP ─────────────────────────────────────────────────────────────────
with tab_gap:
    gap = app.billability_data_gap()
    st.markdown(f"""<div class="wc wc-crit">
      <div style="font-weight:800;color:#991b1b;font-size:15px">⚠️ Known data gap: {gap['field']}</div>
      <div style="font-size:13px;color:#374151;margin-top:8px"><b>Issue:</b> {gap['issue']}</div>
      <div style="font-size:13px;color:#374151;margin-top:8px"><b>How we handle it today:</b> {gap['current_proxy']}</div>
      <div style="font-size:13px;color:#374151;margin-top:8px"><b>Proposed fix in production:</b> {gap['proposed_fix']}</div>
    </div>""", unsafe_allow_html=True)
    st.caption("The Problem Statement asks solutions to be grounded in available data and to "
               "explicitly flag and propose fixes for data gaps. This is one of them.")
