"""
Command Center — the single morning view for executives and RMs.

Merges the old landing page and Executive Dashboard into one decision-first
surface: what needs deciding, what it costs to wait, how healthy we are, and
what leadership should do this week. Every number is a backend engine output;
this page only formats. Verdict banners are labelled presentation heuristics.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import date
import pandas as pd
import streamlit as st
from ui._wdos import (get_app, cached_ris, cached_risk, cached_forecast,
                      cached_cost_of_indecision, cached_briefing,
                      cached_portfolio, cached_portfolio_narration, cached_insights)
from ui._components import (inject_css, pb, weekly_rev, urgency, page_header, kpi_help,
                            JMAN_PURPLE, JMAN_MAGENTA, JMAN_INDIGO)

st.set_page_config(page_title="WDOS | Command Center", page_icon="⚡", layout="wide")
inject_css()

app = get_app()

# ── Presentation heuristics (thresholds for verdict banners ONLY — they colour
#    words on screen; every underlying number comes from the engine) ──────────
DELIVERY_OK_THRESHOLD   = 0.70   # h_delivery at/above which Q1 reads "Yes"
OVERLOAD_OK_THRESHOLD   = 200    # over-allocated headcount below which Q1 reads "Yes"
BENCH_MIN_HEADS         = 20     # Q2 "can accept" needs at least this many free
BENCH_MIN_RATE          = 0.08   # ...and at least this bench rate

snap  = app.supply.get_snapshot()
ris   = cached_ris(app)
stats = app.demand.get_summary_stats()
risk  = cached_risk(app)
cost  = cached_cost_of_indecision(app, ())
queue = app.action_queue()

overdue   = [d for d in queue if d.is_overdue]
confirmed = [d for d in queue if d.confidence_tier == "CONFIRMED"]
today_str = date.today().strftime("%A, %d %B %Y")

# ═════════════════════════ HERO ══════════════════════════════════════════════
st.markdown(f"""
<div style="padding:6px 0 8px">
  <div style="display:flex;align-items:center;gap:10px;margin-bottom:2px">
    <span style="font-size:12px;font-weight:900;letter-spacing:1.2px;text-transform:uppercase;
      background:linear-gradient(120deg,#0F0956,#7617A2 55%,#A11CC5);-webkit-background-clip:text;
      background-clip:text;color:transparent">WDOS · COMMAND CENTER</span>
    <span style="flex:1"></span>
    <span style="font-size:12px;color:#9ca3af;font-weight:500;letter-spacing:.4px;text-transform:uppercase">{today_str}</span>
  </div>
  <div style="font-size:28px;font-weight:900;color:#111827;margin:6px 0 4px">
    You have <span style="color:#7617A2">{len(confirmed)} confirmed demands</span> waiting for a staffing decision.
  </div>
  <div style="font-size:14px;color:#6b7280">
    Every day without a decision costs the firm money and puts client delivery at risk —
    WDOS turns that backlog into ranked, evidence-backed actions.
  </div>
</div>
""", unsafe_allow_html=True)

hcta1, hcta2, hcta3, _sp = st.columns([1.2, 1, 1.3, 2])
with hcta1:
    if st.button("▶  Start Decision Queue", type="primary", width='stretch'):
        st.switch_page("pages/1_Decision_Hub.py")
with hcta2:
    gen = st.button("✨ AI Briefing", width='stretch')
with hcta3:
    if st.button("🖥️ Presentation Mode", width='stretch',
                 help="Hides the sidebar navigation for screen sharing — an "
                      "Exit button stays available at the top of every page"):
        st.session_state.presentation_mode = True
        st.rerun()

if gen or st.session_state.get("exec_briefing"):
    st.session_state["exec_briefing"] = True
    with st.container(border=True):
        st.markdown("**✨ AI Executive Briefing** — numbers are deterministic; the AI wrote the sentences.")
        try:
            with st.spinner("AI is generating your briefing..."):
                briefing = cached_briefing(app)
            st.markdown(f"> {briefing}")
        except Exception as e:
            st.error(f"Briefing unavailable — check the LLM API key in .env: {e}")
        if st.button("Dismiss"):
            st.session_state["exec_briefing"] = False
            cached_briefing.clear()
            st.rerun()

st.divider()

# ═════════════════════════ KPI ROW ═══════════════════════════════════════════
c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    st.markdown(f"""<div class="wc wc-crit">
      <div class="hero-num" style="color:#991b1b">{len(confirmed)}</div>
      <div class="hero-label">Confirmed Demands</div>
      <div style="font-size:12px;color:#9ca3af;margin-top:2px">Signed deals needing staff now</div>
    </div>""", unsafe_allow_html=True)
with c2:
    ov_color = "#991b1b" if len(overdue) > 0 else "#065f46"
    st.markdown(f"""<div class="wc wc-warn">
      <div class="hero-num" style="color:{ov_color}">{len(overdue)}</div>
      <div class="hero-label">Overdue Assignments</div>
      <div style="font-size:12px;color:#9ca3af;margin-top:2px">Past their agreed start date</div>
    </div>""", unsafe_allow_html=True)
with c3:
    st.markdown(f"""<div class="wc wc-crit">
      <div class="rev-big">£{cost['weekly_revenue_at_risk_gbp']:,.0f}</div>
      <div class="hero-label">Revenue at Risk / Week</div>
      <div style="font-size:12px;color:#9ca3af;margin-top:2px">From unactioned confirmed deals</div>
    </div>""", unsafe_allow_html=True)
    kpi_help("revenue_protected")
with c4:
    bench_color = "#065f46" if 0.10 <= snap.bench_rate <= 0.22 else "#92400e"
    st.markdown(f"""<div class="wc wc-ok">
      <div class="hero-num" style="color:{bench_color}">{snap.bench_count}</div>
      <div class="hero-label">Staff Available Now</div>
      <div style="font-size:12px;color:#9ca3af;margin-top:2px">{snap.bench_rate:.1%} of delivery team ready</div>
    </div>""", unsafe_allow_html=True)
    kpi_help("bench_rate")
with c5:
    ris_color = "#065f46" if ris.ris_score >= 75 else ("#92400e" if ris.ris_score >= 55 else "#991b1b")
    st.markdown(f"""<div class="wc">
      <div class="hero-num" style="color:{ris_color}">{ris.ris_score:.0f}<span style="font-size:18px;font-weight:500">/100</span></div>
      <div class="hero-label">Workforce Health Score</div>
      <div style="font-size:12px;color:#9ca3af;margin-top:2px">{ris.label}</div>
    </div>""", unsafe_allow_html=True)
    kpi_help("ris")

st.divider()

# ═══════════════ STRATEGIC ADVISOR (promoted to the top) ═════════════════════
st.markdown(f"""<div style="background:linear-gradient(120deg,{JMAN_INDIGO},{JMAN_PURPLE} 60%,{JMAN_MAGENTA});
  border-radius:14px;padding:14px 18px;margin-bottom:10px">
  <div style="font-size:16px;font-weight:900;color:#fff">Strategic Advisor — Business Consequences</div>
  <div style="font-size:12px;color:rgba(255,255,255,.9);margin-top:2px">
    Every figure below is computed by the deterministic engine. The AI narrates — it never produces the numbers.
  </div>
</div>""", unsafe_allow_html=True)

try:
    pf = cached_portfolio(app)
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Cost of Delay", f"£{pf.weekly_revenue_at_risk:,.0f}/wk",
              f"£{pf.annual_revenue_at_risk:,.0f}/yr", delta_color="off")
    s2.metric("Per Day Lost", f"£{pf.cost_of_delay_per_day:,.0f}",
              f"{pf.undecided_confirmed} demands unstaffed", delta_color="off")
    s3.metric("Idle-Bench Opportunity Cost", f"£{pf.opportunity_cost_weekly:,.0f}/wk",
              f"{pf.idle_bench_fte/100:.0f} FTE on bench", delta_color="off")
    s4.metric("6-Month Hiring Gap", f"{pf.headcount_gap_6m:.0f} FTE",
              f"{pf.shortage_count_6m} practices short", delta_color="off")

    st.markdown(f"""<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;
      padding:10px 14px;font-size:13px;color:#3F138D;margin-top:4px">
      <b>The matching problem in one line:</b> £{pf.opportunity_cost_weekly:,.0f}/wk of capacity sits idle on
      the bench while £{pf.weekly_revenue_at_risk:,.0f}/wk of confirmed work goes unstaffed —
      that gap is what WDOS exists to close.</div>""", unsafe_allow_html=True)

    # ── Mined structural risks (deterministic, from the raw data) ─────────
    try:
        ins = cached_insights(app)
        conc, slip, ghost = ins["client_concentration"], ins["slippage"], ins["ghost_projects"]
        i1, i2, i3 = st.columns(3)
        i1.metric("Client Concentration", f"{conc['top_share']:.0%}",
                  f"of all delivery FTE sits with {conc['top_client']}", delta_color="off")
        i2.metric("Start-Date Slippage", f"{slip['slip_rate']:.0%}",
                  f"of dated demands slipped · median {slip['median_days']}d late", delta_color="off")
        i3.metric("Unstaffed Live Projects", ghost["count"],
                  f"{ghost['expired_teams']} teams expired · {ghost['never_staffed']} never staffed",
                  delta_color="off")
        st.caption(f"Concentration risk: the top client alone holds {conc['top_share']:.0%} of active delivery "
                   f"(top-5: {conc['top5_share']:.0%}). Slippage: pipeline start dates run ~"
                   f"{slip['median_days']} days behind original requests — plan hiring against likely, "
                   "not requested, dates. Unstaffed ACTIVE projects: see Project Health → 👻 tab.")
    except Exception:
        pass

    with st.expander("Where the unstaffed demand sits · AI narrative"):
        if pf.pressure_by_practice:
            prows = [{"Practice Area": i.label, "Unstaffed Demand": f"{i.demand_fte:.0f}% FTE",
                      "Weekly Revenue": f"£{i.weekly_revenue:,.0f}"} for i in pf.pressure_by_practice]
            st.dataframe(pd.DataFrame(prows), hide_index=True, width='stretch')
        if st.button("✨ Generate Strategic Narrative", type="primary"):
            with st.spinner("Drafting executive narrative..."):
                try:
                    narrative = cached_portfolio_narration(app)
                except Exception as e:
                    narrative = f"AI narration unavailable: {e}"
            st.markdown(f"""<div style="background:linear-gradient(135deg,#faf5ff,#fdf4ff);border:1px solid #e9d5ff;
              border-radius:10px;padding:14px 16px;margin-top:8px">
              <div style="font-size:13px;line-height:1.6;color:#140A45">{narrative}</div>
              <div style="font-size:10px;color:#9ca3af;margin-top:8px">
                Numbers are deterministic; the AI only wrote the sentences around them.</div>
            </div>""", unsafe_allow_html=True)
except Exception as e:
    st.info(f"Strategic Advisor unavailable: {e}")

st.divider()

# ═════════════════ HEALTH SCORE BREAKDOWN ════════════════════════════════════
ris_bg     = "#f0fdf4" if ris.ris_score >= 75 else ("#fffbeb" if ris.ris_score >= 55 else "#fee2e2")
ris_border = "#86efac" if ris.ris_score >= 75 else ("#fde68a" if ris.ris_score >= 55 else "#fca5a5")

weakest = min(
    [("Staff Availability", ris.h_capacity),
     ("Incoming Work Pressure", ris.h_demand),
     ("Active Project Health", ris.h_delivery),
     ("Sales Pipeline Confidence", ris.h_pipeline)],
    key=lambda x: x[1],
)
main_causes = []
if ris.h_capacity < 0.60: main_causes.append(f"{int(stats.get('overdue', 0))} overdue demands")
if snap.over_allocated_count > 100: main_causes.append(f"{snap.over_allocated_count} overallocated employees")
if stats.get('confirmed', 0) > 0: main_causes.append(f"{int(stats['confirmed'])} confirmed opportunities unactioned")

bc1, bc2 = st.columns([1, 2])
with bc1:
    st.markdown(f"""<div style="background:{ris_bg};border:1.5px solid {ris_border};border-radius:12px;padding:18px 20px">
      <div style="font-size:11px;font-weight:800;letter-spacing:.8px;color:#9ca3af;text-transform:uppercase">Decision Health Score</div>
      <div style="font-size:64px;font-weight:900;color:{ris_color};line-height:1;margin:6px 0">{ris.ris_score:.0f}</div>
      <div style="font-size:14px;color:#6b7280">out of 100 · <b style="color:{ris_color}">{ris.label}</b></div>
      <div style="margin-top:10px;font-size:12px;color:#374151">
        <b>Weakest area:</b> {weakest[0]} ({weakest[1]:.0%})
      </div>
    </div>""", unsafe_allow_html=True)
with bc2:
    st.markdown(f"""<div class="wc" style="height:100%">
      <div class="sec" style="margin-top:0">What is pulling the score down?</div>
      {"".join(f'<div style="display:flex;gap:8px;align-items:center;margin:6px 0"><span style="color:#dc2626;font-size:16px">▼</span><span style="font-size:14px;color:#374151">{c}</span></div>' for c in main_causes) or '<div style="color:#065f46">✓ No major issues detected</div>'}
      <div class="sec">Score Breakdown</div>
      {pb("Staff Availability", ris.h_capacity)}
      {pb("Incoming Work Pressure", ris.h_demand)}
      {pb("Active Project Health", ris.h_delivery)}
      {pb("Sales Pipeline Confidence", ris.h_pipeline)}
    </div>""", unsafe_allow_html=True)

st.divider()

# ═════════════════ THE FIVE QUESTIONS ════════════════════════════════════════
st.caption("Verdict banners below are presentation heuristics over engine outputs "
           "(thresholds shown in each card) — the numbers themselves are deterministic.")

q1, q2 = st.columns(2)

with q1:
    with st.container(border=True):
        can_deliver = ris.h_delivery >= DELIVERY_OK_THRESHOLD and snap.over_allocated_count < OVERLOAD_OK_THRESHOLD
        answer_color = "#065f46" if can_deliver else "#991b1b"
        answer_text  = "Yes — with monitoring" if can_deliver else "At Risk"
        st.markdown(f"""
        <div style="font-size:13px;color:#9ca3af;font-weight:700;letter-spacing:.5px;text-transform:uppercase">Q1</div>
        <div style="font-size:18px;font-weight:800;color:#111827;margin:4px 0">Can we deliver this quarter?</div>
        <div style="font-size:22px;font-weight:900;color:{answer_color};margin:6px 0">{answer_text}</div>
        <div style="font-size:10px;color:#9ca3af">Heuristic: project health ≥ {DELIVERY_OK_THRESHOLD:.0%} and overloaded staff &lt; {OVERLOAD_OK_THRESHOLD}</div>
        """, unsafe_allow_html=True)

        m1, m2, m3 = st.columns(3)
        m1.metric("Project Health", f"{ris.h_delivery:.0%}", "of active projects GREEN/AMBER")
        m2.metric("Overloaded Staff", snap.over_allocated_count, "over capacity", delta_color="inverse")
        m3.metric("SPE Risks", risk.summary().get("SPE", 0), "single points of failure", delta_color="inverse")

        spe_count = risk.summary().get("SPE", 0)
        resign_count = risk.summary().get("RESIGNATION", 0)
        burnout_count = risk.summary().get("BURNOUT", 0)
        _q1 = ""
        if spe_count > 5: _q1 += f"Address {spe_count} projects with a single expert — assign backup now. "
        if burnout_count > 50: _q1 += f"Re-plan workload for {burnout_count} staff on 3+ concurrent projects. "
        if resign_count > 0: _q1 += f"Transition {resign_count} critical projects from departing staff immediately."
        if not _q1: _q1 = "Delivery outlook is stable."
        st.markdown(f'<div style="background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:10px;margin-top:8px"><b>⚡ Recommended Action:</b><br><span style="font-size:13px">{_q1}</span></div>', unsafe_allow_html=True)

with q2:
    with st.container(border=True):
        can_accept  = snap.bench_count >= BENCH_MIN_HEADS and snap.bench_rate >= BENCH_MIN_RATE
        answer_color2 = "#065f46" if can_accept else "#92400e"
        answer_text2  = "Yes — bench is healthy" if can_accept else "Limited capacity"
        st.markdown(f"""
        <div style="font-size:13px;color:#9ca3af;font-weight:700;letter-spacing:.5px;text-transform:uppercase">Q2</div>
        <div style="font-size:18px;font-weight:800;color:#111827;margin:4px 0">Can we accept new projects?</div>
        <div style="font-size:22px;font-weight:900;color:{answer_color2};margin:6px 0">{answer_text2}</div>
        <div style="font-size:10px;color:#9ca3af">Heuristic: bench ≥ {BENCH_MIN_HEADS} people and bench rate ≥ {BENCH_MIN_RATE:.0%}</div>
        """, unsafe_allow_html=True)

        m1, m2, m3 = st.columns(3)
        m1.metric("Staff Available",    snap.bench_count,               f"{snap.bench_rate:.1%} bench")
        m2.metric("Confirmed Pipeline", int(stats["confirmed"]),        "signed, need staff")
        m3.metric("Partial Capacity",   snap.partially_available_count, "partially free")

        bench_status = "Within target range ✓" if 0.10 <= snap.bench_rate <= 0.20 else (
            "Below minimum — pipeline risk" if snap.bench_rate < 0.10 else "Above target — underutilisation")
        _q2_pipeline = (f"{int(stats['confirmed'])} confirmed deals need staff assigned before accepting new work."
                        if int(stats['confirmed']) > 0 else "Pipeline is clear to accept new projects.")
        _q2 = f"Bench target is 10–20%. Currently {snap.bench_rate:.1%} — {bench_status}. {_q2_pipeline}"
        st.markdown(f'<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;padding:10px;margin-top:8px"><b>⚡ Recommended Action:</b><br><span style="font-size:13px">{_q2}</span></div>', unsafe_allow_html=True)

q3, q4 = st.columns(2)

with q3:
    with st.container(border=True):
        st.markdown("""
        <div style="font-size:13px;color:#9ca3af;font-weight:700;letter-spacing:.5px;text-transform:uppercase">Q3</div>
        <div style="font-size:18px;font-weight:800;color:#111827;margin:4px 0">Where is revenue at risk?</div>
        """, unsafe_allow_html=True)
        st.markdown(f"""<div style="font-size:36px;font-weight:900;color:#991b1b;margin:6px 0">
          £{cost['weekly_revenue_at_risk_gbp']:,.0f}/wk
        </div>
        <div style="font-size:13px;color:#6b7280;margin-bottom:10px">
          From {cost['undecided']} confirmed demands with no staff assigned
        </div>""", unsafe_allow_html=True)
        if cost["demands"]:
            rev_rows = [{
                "Client": d["client"],
                "FTE%": f"{d['fte']:.0f}%",
                "Weekly Revenue": f"£{weekly_rev(d['fte']):,.0f}",
                "Status": "⚠️ Overdue" if d["is_overdue"] else "Pending Assignment",
            } for d in cost["demands"][:8]]
            st.dataframe(pd.DataFrame(rev_rows), hide_index=True, width='stretch')
        _q3 = (f"Action the {cost['undecided']} unassigned confirmed demands in the Decision Hub. "
               f"Assigning all would protect £{cost['weekly_revenue_at_risk_gbp']:,.0f}/week — "
               f"approximately £{cost['weekly_revenue_at_risk_gbp']*52/1000:.0f}k annually.")
        st.markdown(f'<div style="background:#fee2e2;border:1px solid #fca5a5;border-radius:8px;padding:10px;margin-top:8px"><b>⚡ Recommended Action:</b><br><span style="font-size:13px">{_q3}</span></div>', unsafe_allow_html=True)

with q4:
    with st.container(border=True):
        st.markdown("""
        <div style="font-size:13px;color:#9ca3af;font-weight:700;letter-spacing:.5px;text-transform:uppercase">Q4</div>
        <div style="font-size:18px;font-weight:800;color:#111827;margin:4px 0">Which practice area is overloaded?</div>
        """, unsafe_allow_html=True)
        try:
            coe_df = app.supply.get_coe_breakdown()
            coe_df = coe_df[coe_df["total"] >= 3].sort_values("over_allocated", ascending=False)
            display_df = coe_df.rename(columns={
                "coe": "Practice Area", "total": "Total",
                "bench": "Available", "engaged": "On Projects",
                "over_allocated": "Overloaded",
            })[["Practice Area", "Total", "Available", "On Projects", "Overloaded"]].head(10)

            def _color_overloaded(val):
                if isinstance(val, (int, float)):
                    if val > 20: return "background-color:#fee2e2"
                    if val > 5:  return "background-color:#fef3c7"
                return ""
            st.dataframe(display_df.style.map(_color_overloaded, subset=["Overloaded"]),
                         hide_index=True, width='stretch')

            worst_coe = coe_df.iloc[0] if not coe_df.empty else None
            if worst_coe is not None and worst_coe["over_allocated"] > 0:
                _q4 = (f"{worst_coe['coe']} practice has {int(worst_coe['over_allocated'])} overloaded staff. "
                       "Review project assignments and consider redeployment from practices with available capacity.")
                st.markdown(f'<div style="background:#fef3c7;border:1px solid #fde68a;border-radius:8px;padding:10px;margin-top:8px"><b>⚡ Recommended Action:</b><br><span style="font-size:13px">{_q4}</span></div>', unsafe_allow_html=True)
        except Exception as e:
            st.info(f"Practice breakdown unavailable: {e}")

st.divider()

# ═════════════════ Q5 — LEADERSHIP PRIORITIES ════════════════════════════════
with st.container(border=True):
    st.markdown("""
    <div style="font-size:13px;color:#9ca3af;font-weight:700;letter-spacing:.5px;text-transform:uppercase">Q5</div>
    <div style="font-size:18px;font-weight:800;color:#111827;margin:4px 0 12px">What should leadership do this week?</div>
    """, unsafe_allow_html=True)

    priorities = []
    if cost["undecided"] > 0:
        priorities.append(("🔴 CRITICAL", f"Action {cost['undecided']} confirmed demand assignments in the Decision Hub — £{cost['weekly_revenue_at_risk_gbp']:,.0f}/week at risk"))
    if risk.summary().get("RESIGNATION", 0) > 0:
        priorities.append(("🔴 CRITICAL", f"Transition projects from {risk.summary()['RESIGNATION']} departing staff immediately to avoid delivery gaps"))
    if risk.summary().get("SPE", 0) > 5:
        priorities.append(("🟡 HIGH", f"Assign backup experts to {risk.summary()['SPE']} projects with a single point of failure"))
    if risk.summary().get("BURNOUT", 0) > 50:
        priorities.append(("🟡 HIGH", f"Review workload of {risk.summary()['BURNOUT']} staff on 3+ concurrent projects — burnout risk"))
    if snap.bench_rate > 0.25:
        priorities.append(("🟡 HIGH", f"Bench at {snap.bench_rate:.1%} — explore new opportunities or redeployment to reduce overhead"))
    if not priorities:
        priorities.append(("🟢 ROUTINE", "Workforce is healthy. Monitor pipeline confidence and maintain regular check-ins."))

    pw = st.columns(len(priorities)) if len(priorities) <= 3 else st.columns(3)
    for i, (severity, action) in enumerate(priorities[:3]):
        sev_color = "#991b1b" if "CRITICAL" in severity else ("#92400e" if "HIGH" in severity else "#065f46")
        sev_bg    = "#fee2e2" if "CRITICAL" in severity else ("#fef3c7" if "HIGH" in severity else "#d1fae5")
        pw[i % 3].markdown(f"""<div style="background:{sev_bg};border-radius:10px;padding:14px;height:100%;min-height:100px">
          <div style="font-size:11px;font-weight:800;color:{sev_color};margin-bottom:6px">{severity}</div>
          <div style="font-size:13px;color:#374151;line-height:1.5">{action}</div>
        </div>""", unsafe_allow_html=True)

st.divider()

# ═════════════════ SUPPLY vs DEMAND FORECAST ═════════════════════════════════
st.markdown('<div class="sec" style="margin-top:0">Supply vs Demand Forecast</div>', unsafe_allow_html=True)
st.caption("Will we have enough staff for incoming projects? Red = shortage, green = surplus.")

try:
    fc = cached_forecast(app)
    tab3, tab6 = st.tabs(["Next 3 Months", "Next 6 Months"])
    for tab, gaps in [(tab3, fc.horizon_3m), (tab6, fc.horizon_6m)]:
        with tab:
            if not gaps:
                st.info("No forecast data.")
                continue
            rows = []
            for g in sorted(gaps, key=lambda x: x.gap_p50):
                status = "🔴 Shortage" if g.gap_p50 < -20 else ("🟡 Tight" if g.gap_p50 < 0 else "🟢 Surplus")
                rows.append({
                    "Practice Area": g.coe,
                    "Available Staff": f"{g.supply_fte:.0f}% FTE",
                    "Incoming Demand (base)": f"{g.demand_p50_fte:.0f}% FTE",
                    "Gap": f"{g.gap_p50:+.0f}% FTE",
                    "Outlook": status,
                })
            def _gap_color(val):
                if isinstance(val, str) and val.startswith("-"): return "color:#991b1b;font-weight:700"
                if isinstance(val, str) and val.startswith("+"): return "color:#065f46;font-weight:700"
                return ""
            df = pd.DataFrame(rows)
            st.dataframe(df.style.map(_gap_color, subset=["Gap"]), hide_index=True, width='stretch')
            shortages = [r for r in rows if "Shortage" in r["Outlook"]]
            if shortages:
                st.warning(f"⚠️ {len(shortages)} practice areas face a staffing shortage. Consider hiring or contractor planning.")
except Exception as e:
    st.info(f"Forecast unavailable: {e}")
