"""
Decision Hub — the core product experience.
Every demand is a case. Every case has a recommendation. Every recommendation has evidence.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import date
import streamlit as st
from ui._wdos import (
    get_app, cached_recommend, cached_simulate,
    cached_ris, cached_cost_of_indecision,
    cached_explain, cached_parse_nl_query, cached_compare,
)
from core.memory.decision_memory import BUSINESS_REASONS
from ui._components import (
    inject_css, chip, pb, rating, weekly_rev, urgency, page_header,
    FACTOR_LABELS, CONFIDENCE_META, TIER_META,
)

st.set_page_config(page_title="WDOS | Decision Hub", page_icon="⚡", layout="wide")
inject_css()

# ── Cache-clear safety valve (visible only in sidebar) ───────────────────────
with st.sidebar:
    if st.button("🔄 Reload Engine", help="Clears cached app object and reloads all modules. Use if you see stale errors."):
        st.cache_resource.clear()
        st.cache_data.clear()
        st.rerun()

app = get_app()


def _init():
    for k, v in {
        "sel_demand": None,
        "sel_employee": None,
        "confirmed": {},
        "show_all_cands": False,
        "show_sim": False,
        "nl_query": "",
        "nl_filters": {},
        "show_explain": set(),
        "ai_question": "",
        "ai_answer": "",
        "compare_with": None,
    }.items():
        if k not in st.session_state:
            st.session_state[k] = v

_init()

snap  = app.supply.get_snapshot()
ris   = cached_ris(app)
cost  = cached_cost_of_indecision(app, tuple(sorted(st.session_state.confirmed.keys())))
queue = app.action_queue()


def _mini_bar(label: str, value: float, weight: str) -> str:
    pct = max(0, min(100, int(value * 100)))
    bar_col = "#10B981" if value >= 0.75 else ("#f59e0b" if value >= 0.55 else "#dc2626")
    txt_col = "#065f46" if value >= 0.75 else ("#92400e" if value >= 0.55 else "#991b1b")
    return (
        f'<div style="margin:4px 0">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;font-size:10px">'
        f'<span style="color:#6b7280">{label}</span>'
        f'<span style="color:{txt_col};font-weight:700">{pct}% <span style="color:#d1d5db;font-weight:400">({weight})</span></span>'
        f'</div>'
        f'<div style="background:#eef2f1;border-radius:99px;height:4px;margin-top:2px">'
        f'<div style="background:{bar_col};width:{pct}%;height:4px;border-radius:99px"></div>'
        f'</div></div>'
    )


def _wf_stepper(states: list[str], labels: list[str]) -> str:
    html = '<div style="display:flex;align-items:center;padding:8px 0 12px;gap:0">'
    for i, (state, label) in enumerate(zip(states, labels)):
        if state == "done":
            bg, fg, dot = "#d1fae5", "#065f46", "✓"
            lbl_c = "#065f46"
        elif state == "active":
            bg, fg, dot = "#7617A2", "#fff", str(i + 1)
            lbl_c = "#7617A2"
        else:
            bg, fg, dot = "#f3f4f6", "#9ca3af", str(i + 1)
            lbl_c = "#9ca3af"
        html += (
            f'<div style="display:flex;flex-direction:column;align-items:center;flex:1">'
            f'<div style="width:24px;height:24px;border-radius:50%;background:{bg};color:{fg};'
            f'display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:800">{dot}</div>'
            f'<div style="font-size:9px;color:{lbl_c};font-weight:{"700" if state=="active" else "500"};'
            f'margin-top:3px;text-align:center;white-space:nowrap">{label}</div></div>'
        )
        if i < len(states) - 1:
            conn = "#e9d5ff" if state == "done" else "#e5e7eb"
            html += f'<div style="flex:0 0 12px;height:2px;background:{conn};margin-bottom:12px"></div>'
    html += '</div>'
    return html


# ── HEADER BAR ───────────────────────────────────────────────────────────────
page_header("Decision Hub",
            "AI-assisted resourcing decisions · ranked candidates · evidence · what-if",
            "⚡")

ris_color  = "#065f46" if ris.ris_score >= 75 else ("#92400e" if ris.ris_score >= 55 else "#991b1b")
ris_bg     = "#f0fdf4" if ris.ris_score >= 75 else ("#fffbeb" if ris.ris_score >= 55 else "#fee2e2")
ris_border = "#86efac" if ris.ris_score >= 75 else ("#fde68a" if ris.ris_score >= 55 else "#fca5a5")

confirmed_total = len([d for d in queue if d.confidence_tier == "CONFIRMED"])
decided_count   = len(st.session_state.confirmed)
pending_count   = confirmed_total - decided_count

hc1, hc2, hc3, hc4 = st.columns(4)

with hc1:
    st.markdown(f"""<div style="background:{ris_bg};border:1.5px solid {ris_border};border-radius:12px;padding:12px 14px">
      <div style="font-size:9px;font-weight:800;letter-spacing:.8px;color:#9ca3af;text-transform:uppercase">Decision Health Score</div>
      <div style="font-size:26px;font-weight:900;color:{ris_color};line-height:1.1;margin:3px 0">{ris.ris_score:.0f}<span style="font-size:12px;color:#9ca3af;font-weight:400"> / 100</span></div>
      <div style="font-size:10px;font-weight:700;color:{ris_color};margin-bottom:6px">{ris.label}</div>
      {_mini_bar("Staff Capacity", ris.h_capacity, "30%")}
      {_mini_bar("Demand Pressure", ris.h_demand, "30%")}
      {_mini_bar("Project Delivery", ris.h_delivery, "25%")}
      {_mini_bar("Pipeline Quality", ris.h_pipeline, "15%")}
    </div>""", unsafe_allow_html=True)

hc2.metric("Staff Available", snap.bench_count, f"{snap.bench_rate:.1%} bench rate")
hc3.metric("Pending Decisions", pending_count,
           f"{decided_count} decided this session" if decided_count else f"of {confirmed_total} confirmed")
hc4.metric("Revenue Protected",
           f"£{cost['weekly_revenue_at_risk_gbp'] - weekly_rev(sum(app.demand.get_demand(d).fte_required for d in st.session_state.confirmed if app.demand.get_demand(d))):,.0f}/wk",
           f"£{cost['weekly_revenue_at_risk_gbp']:,.0f} total at risk", delta_color="inverse")

st.divider()

col_q, col_r, col_s = st.columns([1.4, 2.6, 2.0])

# ════════════════════════════════════════════════════════════════════════════
# LEFT  — OPEN CASES
# ════════════════════════════════════════════════════════════════════════════
with col_q:
    st.markdown('<div class="sec">Open Cases</div>', unsafe_allow_html=True)

    nl = st.text_input("", placeholder="🔍  Search: 'Analytics engineer July'",
                       key="nl_input", label_visibility="collapsed")
    if nl and nl != st.session_state.nl_query:
        st.session_state.nl_query = nl
        with st.spinner("Parsing..."):
            st.session_state.nl_filters = cached_parse_nl_query(app, nl)

    f_tier = st.radio("Filter", ["All", "Confirmed", "Overdue"], horizontal=True,
                      label_visibility="collapsed")

    display_q = queue
    if f_tier == "Confirmed": display_q = [d for d in queue if d.confidence_tier == "CONFIRMED"]
    elif f_tier == "Overdue": display_q = [d for d in queue if d.is_overdue]
    nf = st.session_state.nl_filters
    if nf.get("coe"): display_q = [d for d in display_q if nf["coe"].lower() in d.required_coe.lower()]
    if nf.get("confidence_tier"): display_q = [d for d in display_q if d.confidence_tier == nf["confidence_tier"]]

    for demand in display_q[:25]:
        level, color, desc = urgency(demand)
        is_sel = demand.demand_id == st.session_state.sel_demand
        is_done = demand.demand_id in st.session_state.confirmed
        tier_label, tier_color = TIER_META.get(demand.confidence_tier, ("Pipeline", "gray"))
        rev = weekly_rev(demand.fte_required)
        project = demand.project_name if demand.project_name else demand.client_id

        border_cls = "wc-crit" if color == "red" else ("wc-warn" if color == "amber" else "wc-ok")
        sel_cls = " wc-sel" if is_sel else ""
        done_tag = ' <span class="chip chip-green">✓ Decided</span>' if is_done else ""

        st.markdown(f"""<div class="wc {border_cls}{sel_cls}">
          <div style="display:flex;justify-content:space-between;align-items:flex-start">
            <span style="font-weight:700;font-size:13px;color:#111827">{project}{done_tag}</span>
            <span class="chip chip-{color}" style="white-space:nowrap">{level}</span>
          </div>
          <div style="font-size:12px;color:#6b7280;margin-top:3px">
            {demand.client_id if demand.client_id != "Unknown" else "Client TBC"} · {demand.required_coe[:18] if demand.required_coe != "Unknown" else "Practice TBC"}
          </div>
          <div style="font-size:12px;margin-top:3px">
            <span style="color:#374151">{demand.fte_required:.0f}% FTE</span>
            <span style="color:#991b1b;font-weight:600;margin-left:6px">£{rev:,.0f}/wk</span>
            <span style="color:#9ca3af;margin-left:6px">{desc}</span>
          </div>
        </div>""", unsafe_allow_html=True)

        if st.button("Select →", key=f"sel_{demand.demand_id}", use_container_width=True):
            st.session_state.sel_demand = demand.demand_id
            st.session_state.sel_employee = None
            st.session_state.show_sim = False
            st.session_state.show_all_cands = False
            st.session_state.show_explain = set()
            st.session_state.ai_answer = ""
            st.rerun()

# ════════════════════════════════════════════════════════════════════════════
# MIDDLE  — RECOMMENDATION PANEL
# ════════════════════════════════════════════════════════════════════════════
with col_r:
    demand_id = st.session_state.sel_demand

    # ── WORKFLOW STEPPER (always visible) ────────────────────────────────────
    if not demand_id:
        wf_states = ["active", "pending", "pending", "pending", "pending"]
    elif demand_id in st.session_state.confirmed:
        wf_states = ["done", "done", "done", "done", "done"]
    elif st.session_state.show_sim:
        wf_states = ["done", "done", "done", "active", "pending"]
    else:
        wf_states = ["done", "active", "pending", "pending", "pending"]
    st.markdown(
        _wf_stepper(wf_states, ["1 · Select", "2 · Review", "3 · Simulate", "4 · Approve", "5 · Done"]),
        unsafe_allow_html=True,
    )

    if not demand_id:
        st.markdown("""<div style="text-align:center;padding:40px 20px;color:#9ca3af;background:#fafafa;border-radius:14px;border:1.5px dashed #e6edea">
          <div style="font-size:42px;margin-bottom:10px">⚡</div>
          <div style="font-size:16px;font-weight:700;color:#374151">Select a demand case on the left</div>
          <div style="font-size:13px;margin-top:6px;line-height:1.6">WDOS will immediately show you the<br>best-matched candidate with full evidence.</div>
        </div>""", unsafe_allow_html=True)
    else:
        demand = app.demand.get_demand(demand_id)
        if not demand:
            st.error("Demand not found.")
        else:
            level, color, desc = urgency(demand)
            tier_label, tier_color = TIER_META.get(demand.confidence_tier, ("Pipeline", "gray"))
            rev = weekly_rev(demand.fte_required)
            project = demand.project_name if demand.project_name else demand.client_id

            # ── DEMAND HEADER ───────────────────────────────────────────────
            overdue_banner = ("<div style='margin-top:6px;padding:6px 10px;background:#fee2e2;"
                             "border-radius:6px;font-size:12px;color:#991b1b;font-weight:600'>"
                             "⚠️ START DATE PASSED — immediate action required</div>"
                             if demand.is_overdue else "")
            st.markdown(f"""<div class="wc"><div style="display:flex;justify-content:space-between;align-items:center"><div><div style="font-size:17px;font-weight:800;color:#111827">{project}</div><div style="font-size:13px;color:#6b7280;margin-top:2px">{demand.client_id if demand.client_id != "Unknown" else "Client TBC"} · {demand.required_coe if demand.required_coe != "Unknown" else "Practice TBC"} · {demand.fte_required:.0f}% FTE</div></div><div style="text-align:right"><span class="chip chip-{color}">{level}</span> <span class="chip chip-{tier_color}">{tier_label}</span><br><span style="font-size:13px;color:#991b1b;font-weight:700">£{rev:,.0f}/wk at risk</span></div></div>{overdue_banner}</div>""", unsafe_allow_html=True)

            # ── TOP RECOMMENDATION ──────────────────────────────────────────
            recs = cached_recommend(app, demand_id, top_k=10)
            if not recs:
                st.warning("No eligible candidates for this demand.")
            else:
                top = recs[0]
                conf_label, conf_color, conf_desc = CONFIDENCE_META.get(
                    top.recommendation_confidence, ("Candidate", "gray", ""))
                score_pct = int(top.composite_score * 100)
                track_text  = "✓ Verified Skills" if top.track == "A" else "~ Estimated Skills"
                track_color = "teal" if top.track == "A" else "amber"

                score_color = "#065f46" if score_pct >= 75 else ("#92400e" if score_pct >= 50 else "#991b1b")

                ev_html = ""
                for e in top.evidence:
                    lbl = FACTOR_LABELS.get(e.factor, e.factor.replace("_", " ").title())
                    rat = rating(e.raw_score)
                    ev_html += pb(lbl, e.raw_score, f"{rat} · {int(e.raw_score*100)}%")

                # Business impact summary (shown upfront, no Simulate required)
                impact_html = (
                    f'<div style="border-top:1px solid #e9d5ff;margin-top:10px;padding-top:10px;'
                    f'display:flex;gap:0">'
                    f'<div style="flex:1;text-align:center;border-right:1px solid #e9d5ff;padding-right:8px">'
                    f'<div style="font-size:16px;font-weight:900;color:#065f46">£{rev:,.0f}/wk</div>'
                    f'<div style="font-size:10px;color:#6b7280;margin-top:1px">Revenue protected</div></div>'
                    f'<div style="flex:1;text-align:center;padding-left:8px">'
                    f'<div style="font-size:16px;font-weight:900;color:#065f46">↓ Risk</div>'
                    f'<div style="font-size:10px;color:#6b7280;margin-top:1px">Delivery risk reduced</div></div>'
                    f'</div>'
                )

                st.markdown(f"""<div class="wc" style="background:linear-gradient(135deg,#faf5ff,#fdf4ff);border:2px solid #e9d5ff"><div style="display:flex;justify-content:space-between;align-items:flex-start"><div><div style="font-size:11px;color:#6b7280;font-weight:700;letter-spacing:.5px;text-transform:uppercase">WDOS Recommends</div><div style="font-size:24px;font-weight:900;color:#111827;margin-top:2px">{top.employee_id}</div></div><div style="text-align:right"><span class="chip chip-{conf_color}">{conf_label}</span><br><span class="chip chip-{track_color}">{track_text}</span></div></div><div style="margin:10px 0;display:flex;align-items:flex-end;gap:10px"><span class="score-giant" style="color:{score_color}">{score_pct}%</span><div><div class="score-label">Decision Readiness</div><div class="score-sub">{conf_desc}</div></div></div>{ev_html}{impact_html}</div>""", unsafe_allow_html=True)

                # ── COMPACT ALTERNATIVES (always visible) ───────────────────
                if len(recs) > 1:
                    alt_chips = ""
                    for i, r in enumerate(recs[1:4], 2):
                        sp = int(r.composite_score * 100)
                        t_col = "teal" if r.track == "A" else "amber"
                        alt_chips += (
                            f'<span class="chip chip-{t_col}" style="cursor:pointer;margin:2px 3px 2px 0">'
                            f'#{i} {r.employee_id} · {sp}%</span>'
                        )
                    st.markdown(
                        f'<div style="margin:6px 0 2px"><span style="font-size:10px;font-weight:700;'
                        f'color:#9ca3af;letter-spacing:.5px;text-transform:uppercase">Also consider: </span>'
                        f'{alt_chips}</div>',
                        unsafe_allow_html=True,
                    )

                # ── ACTION BUTTONS ──────────────────────────────────────────
                already_decided = st.session_state.confirmed.get(demand_id)
                b1, b2, b3, b4 = st.columns(4)

                if already_decided:
                    st.success(f"✓ Assigned: {already_decided}")
                    if st.button("Revoke Decision", type="secondary"):
                        del st.session_state.confirmed[demand_id]
                        st.rerun()
                else:
                    with b1:
                        if st.button("✓ Assign Now", type="primary", use_container_width=True,
                                     help="Approve top recommendation immediately"):
                            decided_by = "Manager"
                            app.record_decision(
                                demand_id=demand_id,
                                recommended_employee=top.employee_id,
                                chosen_employee=top.employee_id,
                                decided_by=decided_by,
                                demand_client=demand.client_id,
                                demand_coe=demand.required_coe,
                            )
                            st.session_state.confirmed[demand_id] = top.employee_id
                            st.rerun()
                    with b2:
                        if st.button("⟳ Alternatives", use_container_width=True):
                            st.session_state.show_all_cands = not st.session_state.show_all_cands
                    with b3:
                        if st.button("▶ Simulate", use_container_width=True):
                            st.session_state.sel_employee = top.employee_id
                            st.session_state.show_sim = True
                            st.rerun()
                    with b4:
                        if st.button("✨ Ask AI", use_container_width=True):
                            key = f"{demand_id}_{top.employee_id}"
                            s = st.session_state.show_explain
                            if key in s: s.discard(key)
                            else: s.add(key)
                            st.rerun()

                # ── AI EXPLANATION ──────────────────────────────────────────
                explain_key = f"{demand_id}_{top.employee_id}"
                if explain_key in st.session_state.show_explain:
                    with st.container(border=True):
                        st.markdown("**✨ AI Explanation**")
                        try:
                            with st.spinner("Generating explanation..."):
                                exp = cached_explain(
                                    app, top.employee_id, demand_id,
                                    top.composite_score, top.track,
                                    top.recommendation_confidence,
                                )
                            st.markdown(f"**{exp.headline}**")
                            st.markdown(exp.detail)
                            st.caption(f"*{exp.confidence_note}*")
                        except Exception as e:
                            st.warning(f"AI unavailable: {e}")

                # ── ALTERNATIVE CANDIDATES ──────────────────────────────────
                if st.session_state.show_all_cands and len(recs) > 1:
                    st.markdown('<div class="sec">All Candidates</div>', unsafe_allow_html=True)
                    for i, rec in enumerate(recs[1:6], 2):
                        cl, cc, _ = CONFIDENCE_META.get(rec.recommendation_confidence, ("Candidate", "gray", ""))
                        sp = int(rec.composite_score * 100)
                        t_color = "teal" if rec.track == "A" else "amber"
                        t_text = "Verified" if rec.track == "A" else "Estimated"
                        with st.container(border=True):
                            r1, r2, r3, r4 = st.columns([2.4, 1, 1, 1])
                            with r1:
                                st.markdown(f"""
                                <b>#{i} {rec.employee_id}</b>
                                {chip(cl, cc)} {chip(t_text, t_color)}
                                <br><span style="font-size:13px;color:#6b7280">Decision Readiness: {sp}%</span>
                                """, unsafe_allow_html=True)
                            with r2:
                                if st.button("Compare", key=f"cmp_{demand_id}_{rec.employee_id}",
                                             use_container_width=True,
                                             help=f"Compare {rec.employee_id} vs top pick {recs[0].employee_id}"):
                                    st.session_state.compare_with = rec.employee_id
                                    st.rerun()
                            with r3:
                                if st.button("Simulate", key=f"sim_{demand_id}_{rec.employee_id}",
                                             use_container_width=True):
                                    st.session_state.sel_employee = rec.employee_id
                                    st.session_state.show_sim = True
                                    st.rerun()
                            with r4:
                                if st.button("Assign", key=f"asgn_{demand_id}_{rec.employee_id}",
                                             use_container_width=True):
                                    # Assigning a non-top candidate = Business Exception.
                                    app.record_decision(
                                        demand_id=demand_id,
                                        recommended_employee=recs[0].employee_id,
                                        chosen_employee=rec.employee_id,
                                        decided_by="Manager",
                                        demand_client=demand.client_id,
                                        demand_coe=demand.required_coe,
                                        decision_type="EXCEPTION",
                                        business_reason="MANAGER_JUDGEMENT",
                                    )
                                    st.session_state.confirmed[demand_id] = rec.employee_id
                                    st.rerun()

                    # ── CANDIDATE COMPARE (AI narrates deterministic evidence) ──
                    cw = st.session_state.compare_with
                    if cw and cw != recs[0].employee_id:
                        with st.container(border=True):
                            st.markdown(f"**⚖️ Compare — {recs[0].employee_id} (top) vs {cw}**")
                            try:
                                narrative = cached_compare(app, demand_id, recs[0].employee_id, cw)
                                st.markdown(narrative)
                                st.caption("Scores & evidence are deterministic; the AI only "
                                           "interprets the trade-off. Final call is yours.")
                            except Exception as e:
                                st.warning(f"Compare unavailable: {e}")
                            if st.button("Close comparison", key="close_cmp"):
                                st.session_state.compare_with = None
                                st.rerun()

# ════════════════════════════════════════════════════════════════════════════
# RIGHT  — LIVE IMPACT SIMULATOR
# ════════════════════════════════════════════════════════════════════════════
with col_s:
    demand_id  = st.session_state.sel_demand
    emp_id     = st.session_state.sel_employee
    show_sim   = st.session_state.show_sim

    if not show_sim or not emp_id or not demand_id:
        st.markdown("""<div style="text-align:center;padding:50px 16px;color:#9ca3af">
          <div style="font-size:40px;margin-bottom:10px">▶</div>
          <div style="font-size:15px;font-weight:600;color:#374151">Impact Simulator</div>
          <div style="font-size:13px;margin-top:4px">
            Click <b>Simulate</b> on a candidate to see exactly<br>
            what happens to the workforce if you approve.
          </div>
        </div>""", unsafe_allow_html=True)
    else:
        demand = app.demand.get_demand(demand_id)
        sim = cached_simulate(app, emp_id, demand_id)

        rev = weekly_rev(demand.fte_required) if demand else 0
        rev_after  = max(0, cost["weekly_revenue_at_risk_gbp"] - rev)
        delivery_before = "Medium" if ris.ris_score < 70 else "Low"
        delivery_after  = "Low"   if ris.ris_score < 70 else "Very Low"

        st.markdown(f"""
        <div style="font-size:16px;font-weight:800;color:#111827;margin-bottom:8px">
          Impact Preview — {emp_id}
        </div>
        """, unsafe_allow_html=True)

        # BEFORE / AFTER
        bef, arr, aft = st.columns([1, 0.15, 1])

        with bef:
            st.markdown(f"""<div class="ib-before">
              <div class="ib-title">Before Assignment</div>
              <div><div class="ib-num red-n">{sim.bench_count_before}</div>
                   <div class="ib-lbl">Staff on Bench</div></div>
              <div style="margin-top:10px">
                <div class="ib-num red-n">£{cost['weekly_revenue_at_risk_gbp']:,.0f}</div>
                <div class="ib-lbl">Revenue at Risk / wk</div>
              </div>
              <div style="margin-top:10px">
                <div class="ib-num gray-n">{delivery_before}</div>
                <div class="ib-lbl">Delivery Risk</div>
              </div>
              <div style="margin-top:10px">
                <div class="ib-num gray-n">{sim.employee_remaining_fte_after + sim.fte_consumed:.0f}%</div>
                <div class="ib-lbl">Employee Free Capacity</div>
              </div>
            </div>""", unsafe_allow_html=True)

        with arr:
            st.markdown("<div style='text-align:center;padding-top:60px;font-size:20px'>→</div>",
                        unsafe_allow_html=True)

        with aft:
            impact_fte = sim.fte_consumed
            st.markdown(f"""<div class="ib-after">
              <div class="ib-title">After Assignment</div>
              <div><div class="ib-num green-n">{sim.bench_count_after}</div>
                   <div class="ib-lbl">Staff on Bench <span style="font-size:11px;color:#065f46">({sim.bench_count_after - sim.bench_count_before:+d})</span></div></div>
              <div style="margin-top:10px">
                <div class="ib-num green-n">£{rev_after:,.0f}</div>
                <div class="ib-lbl">Revenue at Risk / wk</div>
              </div>
              <div style="margin-top:10px">
                <div class="ib-num green-n">{delivery_after}</div>
                <div class="ib-lbl">Delivery Risk</div>
              </div>
              <div style="margin-top:10px">
                <div class="ib-num gray-n">{sim.employee_remaining_fte_after:.0f}%</div>
                <div class="ib-lbl">Employee Free Capacity <span style="font-size:11px;color:#92400e">(-{impact_fte:.0f}%)</span></div>
              </div>
            </div>""", unsafe_allow_html=True)

        # Business impact summary
        st.markdown(f"""<div class="wc" style="background:#f0fdf4;border-color:#86efac;margin-top:10px">
          <div style="font-size:11px;color:#065f46;font-weight:800;letter-spacing:.5px;text-transform:uppercase">Business Impact</div>
          <div style="font-size:22px;font-weight:900;color:#065f46;margin:4px 0">+£{rev:,.0f}/week</div>
          <div style="font-size:13px;color:#374151">Revenue protected by this assignment</div>
          {"<div style='margin-top:8px;padding:6px;background:#fef3c7;border-radius:6px;font-size:12px;color:#92400e'><b>⚠️ "+str(len(sim.demands_losing_top_candidate))+" other demands lose their top candidate</b></div>" if sim.demands_losing_top_candidate else "<div style='margin-top:8px;font-size:12px;color:#065f46'>✓ No other demands are impacted</div>"}
        </div>""", unsafe_allow_html=True)

        if sim.demands_losing_top_candidate:
            for impact in sim.demands_losing_top_candidate[:3]:
                nb = f"Next best: {impact.next_best_candidate}" if impact.next_best_candidate else "No backup candidate"
                st.caption(f"↳ {impact.demand_id} ({impact.confidence_tier}) — {nb}")

        st.divider()

        # ── APPROVE PANEL ───────────────────────────────────────────────────
        if demand_id not in st.session_state.confirmed:
            st.markdown('<div class="sec">Approve Decision</div>', unsafe_allow_html=True)
            decided_by = st.text_input("Your name:", placeholder="Resource Manager name", key="approver")

            # Is this a Business Exception? (chosen ≠ top recommendation)
            top_recs = cached_recommend(app, demand_id, top_k=1)
            top_emp = top_recs[0].employee_id if top_recs else emp_id
            is_exception = emp_id != top_emp
            business_reason = ""
            if is_exception:
                st.markdown(
                    f'<div style="background:#fffbeb;border:1px solid #fde68a;border-radius:8px;'
                    f'padding:8px 12px;font-size:12px;color:#92400e;margin-bottom:6px">'
                    f'<b>Business Exception:</b> you are choosing {emp_id} over the top '
                    f'recommendation {top_emp}. Record why — for governance only; this never '
                    f'changes the engine.</div>', unsafe_allow_html=True)
                business_reason = st.selectbox(
                    "Business reason for override", BUSINESS_REASONS, key="biz_reason")
            notes = st.text_area("Decision notes (optional):", height=60, key="notes")

            approve_cols = st.columns(2)
            with approve_cols[0]:
                if st.button("✓ Confirm Assignment", type="primary", use_container_width=True,
                             disabled=not decided_by.strip()):
                    app.record_decision(
                        demand_id=demand_id,
                        recommended_employee=top_emp,
                        chosen_employee=emp_id,
                        decided_by=decided_by.strip(),
                        demand_client=demand.client_id if demand else "",
                        demand_coe=demand.required_coe if demand else "",
                        decision_type="EXCEPTION" if is_exception else "ACCEPT",
                        business_reason=business_reason if is_exception else "",
                    )
                    st.session_state.confirmed[demand_id] = emp_id
                    cached_cost_of_indecision.clear()
                    st.rerun()
            with approve_cols[1]:
                if st.button("← Back to Compare", use_container_width=True):
                    st.session_state.show_sim = False
                    st.rerun()

            # Decision timeline
            st.markdown('<div class="sec">Decision Timeline</div>', unsafe_allow_html=True)
            steps = [
                ("tl-done",    "Demand Created"),
                ("tl-done",    "Candidates Ranked by AI"),
                ("tl-done",    "Impact Simulated"),
                ("tl-current", "Awaiting Manager Approval"),
                ("tl",         "Allocation Updated"),
                ("tl",         "Forecast Recalculated"),
                ("tl",         "Audit Logged"),
            ]
            tl_html = ""
            for cls, label in steps:
                tl_html += f'<div class="{cls} tl"><div class="tl-dot"></div>{label}</div>'
            st.markdown(tl_html, unsafe_allow_html=True)
        else:
            assigned = st.session_state.confirmed[demand_id]
            st.markdown(f"""<div class="wc" style="background:#f0fdf4;border-color:#86efac;text-align:center;padding:20px">
              <div style="font-size:28px">✅</div>
              <div style="font-weight:800;font-size:16px;color:#065f46;margin:6px 0">Assignment Confirmed</div>
              <div style="font-size:14px;color:#374151">{assigned} assigned to {demand_id}</div>
            </div>""", unsafe_allow_html=True)

            tl_html = ""
            for cls, label in [
                ("tl-done",    "Demand Created"),
                ("tl-done",    "Candidates Ranked by AI"),
                ("tl-done",    "Impact Simulated"),
                ("tl-done",    "Manager Approved"),
                ("tl-active",  "Allocation Update Pending"),
                ("tl",         "Forecast Recalculated"),
                ("tl",         "Audit Logged"),
            ]:
                tl_html += f'<div class="{cls} tl"><div class="tl-dot"></div>{label}</div>'
            st.markdown(tl_html, unsafe_allow_html=True)
