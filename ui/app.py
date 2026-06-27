"""
WDOS Landing Page — decision-first home screen.
The first thing a manager sees is: what decisions need to be made today.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import date
import streamlit as st
from ui._wdos import get_app, cached_ris, cached_risk, cached_cost_of_indecision
from ui._components import inject_css, weekly_rev, urgency

st.set_page_config(
    page_title="WDOS — Workforce Decision Operating System",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)
inject_css()

app = get_app()

snap   = app.supply.get_snapshot()
ris    = cached_ris(app)
risk   = cached_risk(app)
cost   = cached_cost_of_indecision(app, ())
queue  = app.action_queue()

overdue   = [d for d in queue if d.is_overdue]
confirmed = [d for d in queue if d.confidence_tier == "CONFIRMED"]
today_str = date.today().strftime("%A, %d %B %Y")

# ── HERO ────────────────────────────────────────────────────────────────────
st.markdown(f"""
<div style="padding:6px 0 8px">
  <div style="display:flex;align-items:center;gap:10px;margin-bottom:2px">
    <span style="font-size:12px;font-weight:900;letter-spacing:1.2px;text-transform:uppercase;
      background:linear-gradient(120deg,#0F0956,#7617A2 55%,#A11CC5);-webkit-background-clip:text;
      background-clip:text;color:transparent">WDOS</span>
    <span style="font-size:11px;color:#9ca3af;font-weight:600;letter-spacing:.4px">Workforce Decision Operating System</span>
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

st.divider()

# ── KPI CARDS ────────────────────────────────────────────────────────────────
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

with c4:
    bench_color = "#065f46" if 0.10 <= snap.bench_rate <= 0.22 else "#92400e"
    st.markdown(f"""<div class="wc wc-ok">
      <div class="hero-num" style="color:{bench_color}">{snap.bench_count}</div>
      <div class="hero-label">Staff Available Now</div>
      <div style="font-size:12px;color:#9ca3af;margin-top:2px">{snap.bench_rate:.1%} of delivery team ready</div>
    </div>""", unsafe_allow_html=True)

with c5:
    ris_color = "#065f46" if ris.ris_score >= 75 else ("#92400e" if ris.ris_score >= 55 else "#991b1b")
    st.markdown(f"""<div class="wc">
      <div class="hero-num" style="color:{ris_color}">{ris.ris_score:.0f}<span style="font-size:18px;font-weight:500">/100</span></div>
      <div class="hero-label">Workforce Health Score</div>
      <div style="font-size:12px;color:#9ca3af;margin-top:2px">{ris.label}</div>
    </div>""", unsafe_allow_html=True)

st.divider()

# ── RECOMMENDED ACTIONS + CTA ────────────────────────────────────────────────
col_left, col_right = st.columns([3, 1])

with col_left:
    st.markdown('<div class="sec">Recommended Immediate Actions</div>', unsafe_allow_html=True)
    action_html = []

    for demand in (overdue + confirmed)[:3]:
        level, color, desc = urgency(demand)
        rev = weekly_rev(demand.fte_required)
        dot = "🔴" if color == "red" else ("🟡" if color == "amber" else "🔵")
        project = demand.project_name if demand.project_name and demand.project_name != demand.client_id else demand.client_id
        coe_text = demand.required_coe if demand.required_coe.lower() not in ("unknown", "") else "Consulting"
        action_html.append(f"""
        <div class="wc" style="cursor:default">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
            <span style="font-weight:700;font-size:14px">{dot} Assign staff to <span style="color:#7617A2">{project}</span></span>
            <span class="chip chip-{color}">{level}</span>
          </div>
          <span style="font-size:13px;color:#6b7280">{coe_text} role · {demand.fte_required:.0f}% FTE · </span>
          <span style="font-size:13px;color:#991b1b;font-weight:600">£{rev:,.0f}/week at risk</span>
          <span style="font-size:13px;color:#9ca3af"> · {desc}</span>
        </div>""")

    try:
        coe_df = app.supply.get_coe_breakdown()
        worst = coe_df[coe_df["over_allocated"] > 0].sort_values("over_allocated", ascending=False)
        if not worst.empty:
            w = worst.iloc[0]
            action_html.append(f"""
        <div class="wc wc-warn">
          <div style="font-weight:700;font-size:14px;margin-bottom:4px">⚠️ Address overloaded staff — <span style="color:#92400e">{w['coe']}</span> practice</div>
          <span style="font-size:13px;color:#6b7280">{int(w['over_allocated'])} employees over capacity · redeployment or workload review recommended</span>
        </div>""")
    except Exception:
        pass

    st.markdown("".join(action_html), unsafe_allow_html=True)

with col_right:
    st.markdown('<div class="sec">Start Here</div>', unsafe_allow_html=True)
    st.markdown("""<div class="wc" style="text-align:center;padding:14px 12px">
      <div style="font-size:32px;margin-bottom:4px">⚡</div>
      <div style="font-weight:800;font-size:15px;color:#7617A2;margin-bottom:4px">Decision Hub</div>
      <div style="font-size:12px;color:#6b7280;line-height:1.5">
        Review AI recommendations,<br>simulate impact, approve.
      </div>
    </div>""", unsafe_allow_html=True)
    if st.button("▶  Start Decision Queue", type="primary", use_container_width=True):
        st.switch_page("pages/1_Decision_Hub.py")
    st.write("")
    if st.button("📊  Executive Dashboard", use_container_width=True):
        st.switch_page("pages/2_Executive_Dashboard.py")
    if st.button("🩺  Project Health", use_container_width=True):
        st.switch_page("pages/3_Project_Health.py")
    if st.button("📋  Allocation Report", use_container_width=True):
        st.switch_page("pages/4_Allocation_Report.py")
    if st.button("👤  Employee 360°", use_container_width=True):
        st.switch_page("pages/7_Employee_360.py")
    if st.button("🧭  Can We Take This On?", use_container_width=True):
        st.switch_page("pages/5_Capacity_Check.py")
    if st.button("🤖  AI Copilot", use_container_width=True):
        st.switch_page("pages/6_AI_Copilot.py")

st.divider()

# ── SECONDARY HEALTH ─────────────────────────────────────────────────────────
st.markdown('<div class="sec">Current Workforce Status</div>', unsafe_allow_html=True)
h1, h2, h3, h4, h5 = st.columns(5)
h1.metric("Decision Health Score",    f"{ris.ris_score:.1f}/100", ris.label)
h2.metric("Delivery Staff",           snap.delivery_employees,    f"{snap.bench_count} available")
h3.metric("Overloaded Staff",         snap.over_allocated_count,  "over capacity", delta_color="inverse")
h4.metric("Burnout Risk Alerts",      risk.summary().get("BURNOUT", 0), "on 3+ projects", delta_color="inverse")
h5.metric("Single Points of Failure", risk.summary().get("SPE", 0),    "projects at risk", delta_color="inverse")
