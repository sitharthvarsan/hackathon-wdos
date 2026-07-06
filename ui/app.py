"""
WDOS — entry point and navigation shell.

Workflow-first navigation (Decide → Monitor → People → Govern) via st.navigation.
This frame stays deliberately thin: page config + section registry + three
cross-cutting, presentation-only conveniences that must appear on every page —
the dataset "as of" indicator, the global search, and the presentation-mode
exit strip. All content lives in ui/pages/*; all numbers live in the backend
engine. Nothing here computes anything.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st

st.set_page_config(
    page_title="WDOS — Workforce Decision Operating System",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

from ui._wdos import get_app, cached_data_as_of, cached_employee_ids, cached_project_index

if "presentation_mode" not in st.session_state:
    st.session_state.presentation_mode = False

# ── Presentation-mode exit strip ─────────────────────────────────────────────
# Rendered above every page's content, but only while presentation mode is
# active — since the sidebar (and its nav) is hidden in that mode, this is the
# one way back that doesn't depend on which page the user is currently on.
if st.session_state.presentation_mode:
    ps1, ps2 = st.columns([8, 1])
    with ps1:
        st.caption("🖥️ Presentation mode — navigation hidden for screen sharing.")
    with ps2:
        if st.button("Exit", key="exit_presentation", width='stretch'):
            st.session_state.presentation_mode = False
            st.rerun()

pages = {
    "Decide": [
        st.Page("pages/0_Command_Center.py", title="Command Center",       icon="⚡", default=True),
        st.Page("pages/1_Decision_Hub.py",   title="Decision Hub",         icon="🎯"),
        st.Page("pages/5_Capacity_Check.py", title="Can We Take This On?", icon="🧭"),
    ],
    "Monitor": [
        st.Page("pages/3_Project_Health.py",    title="Project Health",    icon="🩺"),
        st.Page("pages/4_Allocation_Report.py", title="Allocation & Bench", icon="📋"),
        st.Page("pages/8_Risk_Watchlist.py",    title="Risk Watchlist",    icon="⚠️"),
    ],
    "Plan": [
        st.Page("pages/12_Workforce_Timeline.py",  title="Workforce Timeline",  icon="📅"),
        st.Page("pages/14_Resource_Calendar.py",   title="Resource Calendar",   icon="📆"),
        st.Page("pages/11_Forecast_Planning.py",   title="Forecast & Hiring",   icon="🔮"),
        st.Page("pages/13_Planning_Mode.py",       title="Planning Mode (beta)", icon="🧠"),
    ],
    "People": [
        st.Page("pages/7_Employee_360.py", title="Employee 360°", icon="👤"),
    ],
    "Govern": [
        st.Page("pages/9_Decision_Journal.py", title="Decision Journal", icon="📜"),
        st.Page("pages/10_Data_Trust.py",      title="Data Trust",       icon="🛡️"),
        st.Page("pages/6_AI_Copilot.py",       title="AI Copilot",       icon="🤖"),
    ],
}

nav_position = "hidden" if st.session_state.presentation_mode else "sidebar"
pg = st.navigation(pages, position=nav_position)

if not st.session_state.presentation_mode:
    with st.sidebar:
        st.caption("**WDOS** · maths decides, language explains · "
                   "every number is deterministic & auditable")

        # ── Dataset "as of" indicator ─────────────────────────────────────────
        # Derived from the raw filenames' encoded export date, NOT the system
        # clock — deliberately distinct from "app runtime" (booted_at) below.
        try:
            app = get_app()
            info = cached_data_as_of(app)
            as_of = info.get("as_of")
            if as_of:
                span_note = " (files span 2 dates)" if info.get("spans_multiple_dates") else ""
                st.markdown(
                    f'<div style="font-size:11px;color:#6b7280;padding:4px 0;'
                    f'border-top:1px solid #EAE7F4;margin-top:4px">'
                    f'📅 <b>Data as of:</b> {as_of:%d %b %Y}{span_note}'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                booted = info.get("booted_at")
                if booted:
                    st.caption(f"App runtime: {str(booted)[:16].replace('T', ' ')}")
        except Exception:
            pass

        st.divider()

        # ── Global search / command palette ──────────────────────────────────
        # Deterministic substring search across employees, demands, and projects
        # — no LLM. Reuses the exact navigation patterns already used elsewhere
        # (profile_emp, staged_demands + sel_demand, ph_focus_project).
        st.markdown('<div style="font-size:11px;font-weight:800;color:#9ca3af;'
                    'text-transform:uppercase;letter-spacing:.5px">🔍 Search</div>',
                    unsafe_allow_html=True)
        query = st.text_input("Search employees, demands, projects", key="global_search",
                              placeholder="e.g. EMP123, CLIENT_9, DEMAND_0006",
                              label_visibility="collapsed")

        if query and len(query.strip()) >= 2:
            q = query.strip().lower()
            results: list[dict] = []

            try:
                for emp_id in cached_employee_ids(app):
                    if q in emp_id.lower():
                        results.append({"kind": "emp", "id": emp_id,
                                        "label": f"👤 {emp_id}", "sub": "Employee"})
                    if len(results) >= 20:
                        break
            except Exception:
                pass

            try:
                for d in app.demand.get_catalog():
                    hay = f"{d.demand_id} {d.client_id} {d.project_name or ''}".lower()
                    if q in hay:
                        results.append({
                            "kind": "dem", "id": d.demand_id,
                            "label": f"🎯 {d.demand_id}",
                            "sub": f"{d.client_id} · {d.confidence_tier}",
                        })
                    if len(results) >= 30:
                        break
            except Exception:
                pass

            try:
                for pid, cid in cached_project_index(app):
                    if q in pid.lower() or q in cid.lower():
                        results.append({"kind": "proj", "id": pid,
                                        "label": f"🏗 {pid}", "sub": cid})
                    if len(results) >= 40:
                        break
            except Exception:
                pass

            if not results:
                st.caption("No matches.")
            else:
                for r in results[:8]:
                    if st.button(r["label"], key=f"gsr_{r['kind']}_{r['id']}",
                                width='stretch', help=r["sub"]):
                        if r["kind"] == "emp":
                            st.session_state.profile_emp = r["id"]
                            st.switch_page("pages/7_Employee_360.py")
                        elif r["kind"] == "dem":
                            st.session_state.staged_demands = [r["id"]]
                            st.session_state.sel_demand = r["id"]
                            st.switch_page("pages/1_Decision_Hub.py")
                        else:
                            st.session_state.ph_focus_project = r["id"]
                            st.switch_page("pages/3_Project_Health.py")
                if len(results) > 8:
                    st.caption(f"+{len(results) - 8} more — refine your search.")

pg.run()
