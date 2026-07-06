"""
Planning Mode (beta) — optimal bulk assignment for quarter planning.

Where the Decision Hub decides one demand at a time (with human approval), this
page asks the optimiser a different question: "across ALL open demands at once,
what is the best possible allocation of the people we have?" Solved as a binary
integer program (OR-Tools CP-SAT) over the SAME deterministic composite scores
the Decision Hub uses — so the two modes can never contradict each other.

Read-only by design: the plan is a proposal. Enacting it still goes through the
Decision Hub, demand by demand, with manager approval and journal logging.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st
from ui._wdos import get_app
from ui._components import inject_css, page_header, weekly_rev

st.set_page_config(page_title="WDOS | Planning Mode", page_icon="🧠", layout="wide")
inject_css()

app = get_app()
catalog = app.demand.get_catalog()
by_id = {d.demand_id: d for d in catalog}

page_header("Planning Mode (beta)",
            "One optimal plan for the whole queue — CP-SAT over the same scores as the Decision Hub",
            "🧠")

st.markdown("""
<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;padding:10px 14px;
            font-size:13px;color:#7617A2;margin-bottom:6px">
  <b>How this differs from the Decision Hub:</b> the Hub optimises one demand at a time;
  Planning Mode maximises the <b>total</b> match quality across every selected demand
  simultaneously — no person is double-booked, every grade rule still applies.
  The plan is <b>read-only</b>: enacting it happens in the Decision Hub with approval + audit.
</div>
""", unsafe_allow_html=True)

scope = st.segmented_control(
    "Plan scope",
    ["CONFIRMED", "CONFIRMED+HIGH"],
    default="CONFIRMED",
    format_func=lambda s: ("Confirmed demands only" if s == "CONFIRMED"
                           else "Confirmed + high-confidence"),
) or "CONFIRMED"

tiers = ("CONFIRMED",) if scope == "CONFIRMED" else ("CONFIRMED", "HIGH")
target_ids = [d.demand_id for d in catalog if d.confidence_tier in tiers]
st.caption(f"{len(target_ids)} demand(s) in scope · the solver scores every eligible "
           "employee for each (grade gate, capacity, resignations respected), then finds "
           "the assignment set with the highest total score. Expect ~30–90 seconds.")

if st.button("🧠 Compute optimal plan", type="primary"):
    with st.status("Solving the assignment problem...", expanded=True) as status:
        st.write(f"Scoring candidates for {len(target_ids)} demands (deterministic engine)...")
        try:
            result = app.plan_quarter(demand_ids=target_ids, max_solve_seconds=30)
            st.session_state["plan_result"] = result
            st.session_state["plan_scope"] = scope
            status.update(label=f"Solved: {result.status} in {result.solve_time_ms/1000:.1f}s",
                          state="complete")
        except Exception as e:
            st.session_state["plan_result"] = None
            status.update(label=f"Solver failed: {e}", state="error")

result = st.session_state.get("plan_result")
if result is None:
    st.info("Choose a scope and press **Compute optimal plan**. Nothing is written anywhere — "
            "this produces a proposal for review.")
    st.stop()

# ── PLAN SUMMARY ─────────────────────────────────────────────────────────────
filled = len(result.assignments)
total = filled + len(result.unassigned_demands)
staffed_fte = sum(by_id[d].fte_required for d in result.assignments if d in by_id)

st.divider()
m1, m2, m3, m4 = st.columns(4)
m1.metric("Solver verdict", result.status,
          f"{result.solve_time_ms/1000:.1f}s · {result.eligible_pairs} eligible pairs",
          delta_color="off")
m2.metric("Demands staffed", f"{filled} / {total}")
m3.metric("Revenue staffed", f"£{weekly_rev(staffed_fte):,.0f}/wk",
          "at the £600/day blended rate", delta_color="off")
m4.metric("Total match quality", f"{result.total_score:.2f}",
          "sum of composite scores (0–1 each)", delta_color="off")

if result.status == "OPTIMAL":
    st.success("**OPTIMAL** — CP-SAT proved no better assignment of these people to these "
               "demands exists under the same scores and constraints.")
elif result.status == "FEASIBLE":
    st.info("**FEASIBLE** — a valid plan within the time limit; a marginally better one may exist.")

# ── ASSIGNMENTS ──────────────────────────────────────────────────────────────
if result.assignments:
    st.markdown('<div class="sec">The plan</div>', unsafe_allow_html=True)
    rows = []
    for d_id, emp_id in sorted(result.assignments.items()):
        d = by_id.get(d_id)
        rows.append({
            "Demand": d_id,
            "Client": d.client_id if d else "—",
            "Practice": d.required_coe if d else "—",
            "FTE %": f"{d.fte_required:.0f}%" if d else "—",
            "£/week": f"£{weekly_rev(d.fte_required):,.0f}" if d else "—",
            "Assign": emp_id,
            "Tier": d.confidence_tier if d else "—",
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch',
                 height=min(420, 40 + 35 * len(rows)))

    if st.button(f"🎯 Stage all {filled} planned demands in the Decision Hub →",
                 type="primary", width='stretch'):
        st.session_state.staged_demands = sorted(result.assignments.keys())
        st.session_state.sel_demand = None
        st.switch_page("pages/1_Decision_Hub.py")
    st.caption("Staging keeps governance intact: each assignment is still reviewed, simulated "
               "and approved individually — the optimiser proposes, the manager decides.")

# ── UNASSIGNED ───────────────────────────────────────────────────────────────
if result.unassigned_demands:
    st.markdown('<div class="sec">Could not be staffed in this plan</div>', unsafe_allow_html=True)
    urows = []
    for d_id in result.unassigned_demands:
        d = by_id.get(d_id)
        urows.append({
            "Demand": d_id,
            "Client": d.client_id if d else "—",
            "Practice": d.required_coe if d else "—",
            "FTE %": f"{d.fte_required:.0f}%" if d else "—",
        })
    st.dataframe(pd.DataFrame(urows), hide_index=True, width='stretch')
    st.caption("No eligible person remained once higher-value matches were made — these are "
               "hire-or-redeploy candidates. Check Forecast & Hiring for where the capacity "
               "should come from.")
