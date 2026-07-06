"""
Decision Journal — the governance and audit surface.

Every staffing decision made through WDOS is recorded immutably: what the
engine recommended, what the manager chose, who decided, and why any override
happened. This page surfaces the journal, the acceptance rate, and the
Business-Exception breakdown. Crucially: this record NEVER feeds back into
scoring — governance without a hidden learning loop (ADR-009).
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st
from ui._wdos import get_app
from ui._components import inject_css, page_header
from core.memory.decision_memory import OUTCOME_OPTIONS

st.set_page_config(page_title="WDOS | Decision Journal", page_icon="📜", layout="wide")
inject_css()

app = get_app()

page_header("Decision Journal",
            "Immutable audit trail of every staffing decision — governance without a hidden learning loop",
            "📜")

st.markdown("""
<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;padding:10px 14px;
            font-size:13px;color:#7617A2;margin-bottom:6px">
  <b>The Responsible-AI boundary, enforced:</b> decisions are recorded for accountability and
  reporting only. They are <b>never</b> fed back into candidate scoring — the engine's maths
  stays deterministic and identical for everyone, forever auditable.
</div>
""", unsafe_allow_html=True)

decisions = app.memory.get_all_decisions()
acceptance = app.acceptance_rate()
overrides = app.override_breakdown()
outcomes = app.memory.get_outcome_distribution()

# ── HEADLINE METRICS ─────────────────────────────────────────────────────────
m1, m2, m3, m4 = st.columns(4)
m1.metric("Decisions Recorded", acceptance.get("total", 0))
m2.metric("Recommendation Followed", acceptance.get("followed", 0),
          f"{acceptance.get('acceptance_rate', 0):.0%} acceptance rate"
          if acceptance.get("total", 0) else "no decisions yet")
m3.metric("Business Exceptions", acceptance.get("overridden", 0),
          "manager chose differently", delta_color="off")
m4.metric("Outcomes Recorded",
          sum(v for k, v in outcomes.items() if k != "PENDING"),
          f"{outcomes.get('PENDING', 0)} pending", delta_color="off")

st.divider()

if not decisions:
    st.info("No decisions recorded yet. Approve an assignment in the **Decision Hub** and it "
            "will appear here immediately — with who decided, what the engine recommended, "
            "and whether the recommendation was followed.")
    if st.button("⚡ Go to Decision Hub →", type="primary"):
        st.switch_page("pages/1_Decision_Hub.py")
    st.stop()

tab_journal, tab_gov, tab_outcome = st.tabs(
    ["📜 Journal", "🛡️ Override Governance", "🎯 Outcomes"])

# ── JOURNAL ──────────────────────────────────────────────────────────────────
with tab_journal:
    rows = []
    for d in decisions:
        rows.append({
            "When": (d.decision_timestamp or "")[:16].replace("T", " "),
            "Demand": d.demand_id,
            "Client": d.demand_client or "—",
            "Practice": d.demand_coe or "—",
            "Engine Recommended": d.recommended_employee,
            "Manager Chose": d.chosen_employee,
            "Followed?": "✓ Yes" if d.recommendation_followed else "✗ Exception",
            "Reason": d.business_reason.replace("_", " ").title() if d.business_reason else "—",
            "Decided By": d.decided_by,
            "Outcome": d.outcome.replace("_", " ").title(),
        })
    jdf = pd.DataFrame(rows)

    def _followed_color(val):
        if isinstance(val, str) and val.startswith("✗"):
            return "color:#92400e;font-weight:700"
        if isinstance(val, str) and val.startswith("✓"):
            return "color:#065f46;font-weight:700"
        return ""

    st.dataframe(jdf.style.map(_followed_color, subset=["Followed?"]),
                 hide_index=True, width='stretch', height=420)
    st.caption("Stored in an append-only SQLite journal (`decision_memory.db`). "
               "Every row is traceable to a manager and a timestamp.")

# ── OVERRIDE GOVERNANCE ──────────────────────────────────────────────────────
with tab_gov:
    st.caption("When a manager picks someone other than the engine's top recommendation, "
               "they must classify why. That turns shadow overrides into reportable "
               "governance intelligence — without ever changing the engine.")
    if overrides:
        orow = [{"Business Reason": k.replace("_", " ").title(), "Count": v}
                for k, v in sorted(overrides.items(), key=lambda x: -x[1])]
        st.dataframe(pd.DataFrame(orow), hide_index=True, width='stretch')
    else:
        st.success("No Business Exceptions recorded — every decision so far followed "
                   "the engine's top recommendation. ✓")

    if acceptance.get("total", 0):
        rate = acceptance["acceptance_rate"]
        note = ("A very high acceptance rate suggests the engine's rankings match "
                "management judgement." if rate >= 0.8 else
                "A lower acceptance rate is worth reviewing — either the weights need "
                "a business review, or exceptional client constraints dominated this period.")
        st.markdown(f"""<div class="wc" style="margin-top:8px">
          <b>Acceptance rate: {rate:.0%}</b>
          <div style="font-size:13px;color:#374151;margin-top:4px">{note}</div>
        </div>""", unsafe_allow_html=True)

# ── OUTCOMES ─────────────────────────────────────────────────────────────────
with tab_outcome:
    st.caption("Close the loop: record how a past assignment worked out. Outcomes are "
               "for reporting only — they never feed back into scoring.")
    if outcomes:
        odf = pd.DataFrame(
            [{"Outcome": k.replace("_", " ").title(), "Count": v}
             for k, v in sorted(outcomes.items(), key=lambda x: -x[1])])
        st.dataframe(odf, hide_index=True, width='stretch')

    pending = [d for d in decisions if d.outcome == "PENDING" and d.record_id is not None]
    if pending:
        st.markdown('<div class="sec">Record an outcome</div>', unsafe_allow_html=True)
        oc1, oc2, oc3 = st.columns([2, 2, 1])
        with oc1:
            pick = st.selectbox(
                "Decision", pending,
                format_func=lambda d: f"{d.demand_id} → {d.chosen_employee} ({(d.decision_timestamp or '')[:10]})")
        with oc2:
            outcome_val = st.selectbox(
                "Outcome", [o for o in OUTCOME_OPTIONS if o != "PENDING"],
                format_func=lambda o: o.replace("_", " ").title())
        with oc3:
            st.write("")
            if st.button("Save", type="primary", width='stretch'):
                app.record_outcome(pick.record_id, outcome=outcome_val)
                st.toast(f"Outcome recorded for {pick.demand_id}", icon="✅")
                st.rerun()
