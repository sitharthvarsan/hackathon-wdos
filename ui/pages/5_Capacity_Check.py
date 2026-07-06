"""
Can We Take This On? — Problem Statement Use Case 2a (New Project Demand).

Pick a set of pipeline demands and get an evidence-based answer: how much
capacity they need, whether we have it, and where the shortfall is — so the
commercial team can say yes or no with data, not intuition.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st
from ui._wdos import get_app, cached_capacity_check
from ui._components import inject_css, chip, weekly_rev, page_header

st.set_page_config(page_title="WDOS | Can We Take This On?", page_icon="🧭", layout="wide")
inject_css()

app = get_app()
catalog = app.demand.get_catalog()
by_id = {d.demand_id: d for d in catalog}

page_header("Can We Take This On?",
            "Select pipeline demands and get a data-backed staffing verdict — before you commit",
            "🧭")

# ── DEMAND SELECTION ─────────────────────────────────────────────────────────
left, right = st.columns([1, 2])

with left:
    st.markdown('<div class="sec" style="margin-top:0">Choose demands to assess</div>', unsafe_allow_html=True)
    preset = st.radio("Quick select", [
        "All confirmed (signed) demands",
        "Confirmed + high-confidence",
        "Custom selection",
    ], label_visibility="collapsed")

    if preset == "All confirmed (signed) demands":
        chosen_ids = [d.demand_id for d in catalog if d.confidence_tier == "CONFIRMED"]
    elif preset == "Confirmed + high-confidence":
        chosen_ids = [d.demand_id for d in catalog if d.confidence_tier in ("CONFIRMED", "HIGH")]
    else:
        chosen_ids = []

    if preset == "Custom selection":
        def _fmt(did):
            d = by_id[did]
            return f"{d.client_id} · {d.required_coe} · {d.fte_required:.0f}% ({d.confidence_tier})"
        chosen_ids = st.multiselect(
            "Pick demands", [d.demand_id for d in catalog],
            format_func=_fmt, default=[],
        )

    st.caption(f"{len(chosen_ids)} demand(s) selected")

with right:
    if not chosen_ids:
        st.info("Select one or more demands on the left to see the capacity verdict.")
        st.stop()

    result = cached_capacity_check(app, tuple(sorted(chosen_ids)))

    # ── VERDICT ──────────────────────────────────────────────────────────────
    can = result["can_take_on"]
    v_color = "#065f46" if can else "#991b1b"
    v_bg    = "#f0fdf4" if can else "#fee2e2"
    v_border= "#86efac" if can else "#fca5a5"
    v_text  = "✓ Yes — capacity exists" if can else "✗ No — shortfall expected"

    st.markdown(f"""<div style="background:{v_bg};border:1.5px solid {v_border};border-radius:12px;padding:18px 20px">
      <div style="font-size:11px;font-weight:800;letter-spacing:.8px;color:#9ca3af;text-transform:uppercase">Verdict</div>
      <div style="font-size:30px;font-weight:900;color:{v_color};margin:4px 0">{v_text}</div>
      <div style="font-size:13px;color:#374151">
        These {result['demand_count']} demands need <b>{result['total_required_fte']:.0f}% FTE</b>
        (~{result['headcount_equivalent']:.1f} full-time people).
        Available delivery capacity: <b>{result['total_available_fte']:.0f}% FTE</b>.
      </div>
    </div>""", unsafe_allow_html=True)

    m1, m2, m3 = st.columns(3)
    m1.metric("Headcount needed", f"{result['headcount_equivalent']:.1f}")
    m2.metric("Weekly revenue", f"£{weekly_rev(result['total_required_fte']):,.0f}")
    m3.metric("Shortfall", f"{result['total_shortfall_fte']:.0f}% FTE",
              delta=None if result["total_shortfall_fte"] == 0 else "hire / redeploy",
              delta_color="inverse")

    # ── COE BREAKDOWN ────────────────────────────────────────────────────────
    if result["by_coe"]:
        st.markdown('<div class="sec">Where the demand lands (by practice area)</div>', unsafe_allow_html=True)
        rows = [{
            "Practice Area": r["coe"],
            "Required FTE": f"{r['required_fte']:.0f}%",
            "Available FTE": f"{r['available_fte']:.0f}%",
            "Gap": f"{r['gap_fte']:+.0f}%",
            "Verdict": "✓ Covered" if r["can_cover"] else "✗ Shortfall",
        } for r in result["by_coe"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')

    if result["uncategorised_fte"] > 0:
        st.markdown(f"""<div style="background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:10px 14px;font-size:13px;color:#92400e">
          <b>Data note:</b> {result['uncategorised_fte']:.0f}% FTE of this demand has no practice-area tag in the
          pipeline data, so it is assessed against the total capacity pool rather than a specific practice.
          Closing this gap (mandatory COE on every pipeline request) would sharpen the per-practice verdict.
        </div>""", unsafe_allow_html=True)

    st.markdown(f"""<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;padding:10px 14px;margin-top:10px;font-size:13px;color:#7617A2">
      <b>⚡ Recommended action:</b>
      {"Capacity exists — proceed, then assign people in the Decision Hub." if can else
       f"Shortfall of {result['total_shortfall_fte']:.0f}% FTE (~{result['total_shortfall_fte']/100:.1f} people). "
       "Redeploy from ramp-down projects or trigger hiring before committing."}
    </div>""", unsafe_allow_html=True)

    st.write("")
    if st.button(f"🎯 Stage these {len(chosen_ids)} demand(s) in the Decision Hub →",
                 type="primary", width='stretch'):
        st.session_state.staged_demands = list(chosen_ids)
        st.session_state.sel_demand = None
        st.switch_page("pages/1_Decision_Hub.py")
