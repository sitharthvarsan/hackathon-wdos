"""
Project Health & Efficiency Monitor — Problem Statement Use Case 1b.

Surfaces overrunning projects, ramp-down opportunities, and at-risk delivery,
each with the specific decision it enables. Not a report — a worklist.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st
from ui._wdos import get_app, cached_project_health, cached_insights
from ui._components import inject_css, chip, weekly_rev, page_header

st.set_page_config(page_title="WDOS | Project Health", page_icon="🩺", layout="wide")
inject_css()

app = get_app()
report = cached_project_health(app)

page_header("Project Health & Efficiency Monitor",
            "Which projects need intervention — and exactly what to do about each one",
            "🩺")

s = report.summary()

# ── FOCUS FILTER (display-only; set by the global search, cleared here) ─────
# No new business logic: this only narrows which already-computed items are
# shown. `report` itself (cached, shared) is never mutated.
focus_project = st.session_state.get("ph_focus_project")
overrunning_view, ramp_down_view, delivery_risk_view = (
    report.overrunning, report.ramp_down, report.delivery_risk)
if focus_project:
    fb1, fb2 = st.columns([5, 1])
    with fb1:
        st.info(f"🔎 Focused on **{focus_project}** — showing only its health signals below.")
    with fb2:
        if st.button("✕ Clear focus", width='stretch'):
            st.session_state.ph_focus_project = None
            st.rerun()
    overrunning_view = [i for i in report.overrunning if i.project_id == focus_project]
    ramp_down_view = [i for i in report.ramp_down if i.project_id == focus_project]
    delivery_risk_view = [i for i in report.delivery_risk if i.project_id == focus_project]
    if not (overrunning_view or ramp_down_view or delivery_risk_view):
        try:
            proj_df = app.engine.get("project")
            row = proj_df[proj_df["project_id"] == focus_project].drop_duplicates("project_id")
            if not row.empty:
                r = row.iloc[0]
                st.success(f"No active health signals for **{focus_project}** — "
                           f"{r.get('client_id', '—')} · {r.get('project_status', '—')} · "
                           f"{r.get('type_of_project', '—')}.")
            else:
                st.warning(f"Project **{focus_project}** was not found in the project table.")
        except Exception:
            pass

# ── TOP-LINE DECISIONS ───────────────────────────────────────────────────────
k1, k2, k3 = st.columns(3)
with k1:
    st.markdown(f"""<div class="wc wc-crit">
      <div class="hero-num" style="color:#991b1b">{s['overrunning']}</div>
      <div class="hero-label">Overrunning projects</div>
      <div style="font-size:12px;color:#6b7280;margin-top:6px">
        Past planned end, staff still locked. Confirm extension or close to free capacity.
      </div>
    </div>""", unsafe_allow_html=True)
with k2:
    st.markdown(f"""<div class="wc wc-ok">
      <div class="hero-num" style="color:#065f46">{report.headcount_releasing_soon}</div>
      <div class="hero-label">Staff freeing up in 30 days</div>
      <div style="font-size:12px;color:#6b7280;margin-top:6px">
        From {s['ramp_down']} ramp-down projects. Pre-plan redeployment now.
      </div>
    </div>""", unsafe_allow_html=True)
with k3:
    st.markdown(f"""<div class="wc wc-warn">
      <div class="hero-num" style="color:#92400e">{s['delivery_risk']}</div>
      <div class="hero-label">Projects at delivery risk</div>
      <div style="font-size:12px;color:#6b7280;margin-top:6px">
        Recent weekly status shows amber/red. Intervene before escalation.
      </div>
    </div>""", unsafe_allow_html=True)

insights = cached_insights(app)
ghost = insights["ghost_projects"]

st.write("")
tab_over, tab_ramp, tab_risk, tab_ghost = st.tabs([
    f"🔴 Overrunning ({s['overrunning']})",
    f"🟢 Ramp-Down Opportunities ({s['ramp_down']})",
    f"🟡 Delivery Risk ({s['delivery_risk']})",
    f"👻 Unstaffed Live Projects ({ghost['count']})",
])


def _flag_chips(flags: list[str]) -> str:
    out = ""
    for f in flags:
        color = "red" if f.endswith("RED") else "amber"
        out += chip(f.replace(":", " "), color)
    return out


# ── OVERRUNNING ──────────────────────────────────────────────────────────────
with tab_over:
    st.caption("Projects past their planned end date with staff still allocated. "
               "Every day overrun is capacity that cannot be offered to new work.")
    if not overrunning_view:
        st.success("No overrunning projects" + (f" for {focus_project}" if focus_project else "") + ". ✓")
    for item in overrunning_view[:40]:
        sev_color = "#991b1b" if item.severity == "CRITICAL" else "#b45309"
        st.markdown(f"""<div class="wc wc-crit">
          <div style="display:flex;justify-content:space-between;align-items:flex-start">
            <div>
              <span style="font-weight:800;color:#111827">{item.project_id}</span>
              <span style="color:#6b7280;font-size:13px"> · {item.client_id} · {item.project_type}</span>
            </div>
            <span style="font-weight:800;color:{sev_color}">{abs(item.days_delta)} days over</span>
          </div>
          <div style="font-size:13px;color:#374151;margin-top:4px">{item.description}</div>
          <div style="margin-top:6px">{_flag_chips(item.wsr_flags)}</div>
          <div style="background:#fef2f2;border-radius:8px;padding:8px 10px;margin-top:8px;font-size:13px;color:#374151">
            <b>Decision:</b> {item.decision}
          </div>
        </div>""", unsafe_allow_html=True)

# ── RAMP-DOWN ────────────────────────────────────────────────────────────────
with tab_ramp:
    st.markdown(f"""<div class="ib-after" style="margin-bottom:10px">
      <b>{report.headcount_releasing_soon} staff ({report.fte_releasing_soon:.0f}% FTE)</b>
      are about to free up across {s['ramp_down']} projects — roughly
      <b>£{weekly_rev(report.fte_releasing_soon):,.0f}/week</b> of redeployable capacity.
      Match them to confirmed pipeline demand before they hit the bench.
    </div>""", unsafe_allow_html=True)
    if ramp_down_view:
        rows = [{
            "Project": i.project_id, "Client": i.client_id, "Type": i.project_type,
            "Ends in (days)": i.days_delta, "Staff Released": i.headcount,
            "FTE Released": f"{i.total_fte:.0f}%",
        } for i in ramp_down_view]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width='stretch')
    else:
        st.info("No projects ramping down in the next 30 days.")

# ── DELIVERY RISK ────────────────────────────────────────────────────────────
with tab_risk:
    st.caption("Projects whose recent weekly status reports show amber or red on "
               "scope, schedule, quality, client satisfaction, or team. Root-cause "
               "signals — not just a list.")
    if not delivery_risk_view:
        st.success("No projects flagged at delivery risk"
                   + (f" for {focus_project}" if focus_project else "") + ". ✓")
    for item in delivery_risk_view[:40]:
        sev_color = "#991b1b" if item.severity == "CRITICAL" else "#b45309"
        st.markdown(f"""<div class="wc wc-warn">
          <div style="display:flex;justify-content:space-between;align-items:flex-start">
            <div>
              <span style="font-weight:800;color:#111827">{item.project_id}</span>
              <span style="color:#6b7280;font-size:13px"> · {item.client_id} · {item.headcount} staff</span>
            </div>
            <span style="font-weight:800;color:{sev_color}">{item.severity}</span>
          </div>
          <div style="margin-top:6px">{_flag_chips(item.wsr_flags)}</div>
          <div style="background:#fffbeb;border-radius:8px;padding:8px 10px;margin-top:8px;font-size:13px;color:#374151">
            <b>Decision:</b> {item.decision}
          </div>
        </div>""", unsafe_allow_html=True)

# ── UNSTAFFED LIVE PROJECTS (mined insight — ghost projects) ─────────────────
with tab_ghost:
    st.markdown(f"""<div class="wc wc-crit">
      <b>{ghost['count']} projects are marked ACTIVE but have nobody currently allocated.</b>
      {ghost['expired_teams']} had teams whose allocations expired without an extension or a
      closure — the exact "last-minute extension" failure the RM lifecycle suffers from —
      and {ghost['never_staffed']} were never staffed at all.
    </div>""", unsafe_allow_html=True)
    st.caption("Decision per project: either re-staff / formally extend it (Decision Hub), "
               "or close it so its ACTIVE status stops hiding real capacity. "
               "Either way, the system stops lying about live delivery.")
    if ghost["items"]:
        gdf = pd.DataFrame(ghost["items"]).rename(columns={
            "project_id": "Project", "client_id": "Client",
            "project_type": "Type", "had_team": "Had a team before?",
        })
        gdf["Had a team before?"] = gdf["Had a team before?"].map(
            {True: "Yes — allocations expired", False: "Never staffed"})
        st.dataframe(gdf, hide_index=True, width='stretch', height=420)
