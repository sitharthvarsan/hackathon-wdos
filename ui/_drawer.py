"""
Shared Employee 360 drawer — a modal profile that opens from ANY page without
losing that page's state (queue selection, filters, scroll context all survive).

Streamlit has no native side-drawer, so this uses st.dialog (the supported
modal primitive) styled to the JMAN palette. Content is the full staffing
picture: skills, allocations, history, utilisation, availability, and the
best-fit opportunity evidence — all read from the existing Employee-360
backend profile. Presentation only; no logic.
"""
from __future__ import annotations

import streamlit as st

JMAN_INDIGO = "#3F138D"
JMAN_PURPLE = "#7617A2"
JMAN_MAGENTA = "#A11CC5"


def _kv(k: str, v: str) -> str:
    return (f'<div style="display:flex;justify-content:space-between;padding:4px 0;'
            f'border-bottom:1px dashed #EAE7F4;font-size:13px">'
            f'<span style="color:#6b7280">{k}</span>'
            f'<span style="color:#140A45;font-weight:700">{v}</span></div>')


def _bar(label: str, pct: int, sub: str = "") -> str:
    pct = max(0, min(100, pct))
    return (f'<div style="margin:6px 0">'
            f'<div style="display:flex;justify-content:space-between;font-size:12px">'
            f'<span style="color:#374151;font-weight:600">{label}</span>'
            f'<span style="color:{JMAN_PURPLE};font-weight:700">{sub or str(pct)+"%"}</span></div>'
            f'<div style="background:#EAE7F4;border-radius:99px;height:7px;margin-top:3px">'
            f'<div style="background:linear-gradient(90deg,{JMAN_PURPLE},{JMAN_MAGENTA});'
            f'width:{pct}%;height:7px;border-radius:99px"></div></div></div>')


@st.dialog("Employee 360 — quick drawer", width="large")
def open_employee_drawer(emp_id: str):
    """Modal 360: everything needed to judge a staffing call, in context."""
    # Clear the trigger flag first so an X-dismiss doesn't reopen the dialog
    # on the next rerun (internal dialog interactions rerun only this fragment).
    st.session_state["drawer_emp"] = None

    from ui._wdos import get_app, cached_employee_360
    p = cached_employee_360(get_app(), emp_id)
    if p is None:
        st.error(f"No profile found for {emp_id}.")
        return

    resign = ('<span style="background:#fee2e2;color:#991b1b;padding:2px 10px;'
              'border-radius:20px;font-size:11px;font-weight:800">RESIGNING</span>'
              if p.is_resigning else "")
    st.markdown(f"""
    <div style="display:flex;gap:14px;align-items:center;margin-bottom:6px">
      <div style="width:56px;height:56px;border-radius:16px;color:#fff;display:flex;
        align-items:center;justify-content:center;font-weight:900;font-size:20px;
        background:linear-gradient(135deg,{JMAN_INDIGO},{JMAN_PURPLE} 60%,{JMAN_MAGENTA})">
        {p.employee_id.replace('EMP', 'E')[:3]}</div>
      <div>
        <div style="font-size:20px;font-weight:900;color:#140A45">{p.employee_id} {resign}</div>
        <div style="font-size:13px;color:{JMAN_PURPLE};font-weight:700">{p.designation}</div>
        <div style="font-size:12px;color:#6b7280">{p.coe} · {p.location} · {p.tenure_years} yrs at the firm</div>
      </div>
    </div>""", unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Allocated", f"{p.current_allocation_pct:.0f}%")
    m2.metric("Spare", f"{p.remaining_fte:.0f}%")
    m3.metric("Projects", p.active_project_count)
    m4.metric("Readiness", f"{p.readiness_score}", p.readiness_label)

    free_txt = f"{p.next_free_date:%d %b %Y}" if p.next_free_date else "Open-ended"
    st.markdown(_kv("Utilisation band", p.bench_status)
                + _kv("Available from", free_txt)
                + _kv("Risk status", p.risk_status), unsafe_allow_html=True)

    c_left, c_right = st.columns(2)

    with c_left:
        st.markdown('<div style="font-size:12px;font-weight:800;color:#3F138D;'
                    'margin:10px 0 2px">SKILLS' +
                    (' · VERIFIED' if p.skill_track == "A" else ' · ESTIMATED (practice average)') +
                    '</div>', unsafe_allow_html=True)
        if p.skills:
            bars = "".join(_bar(s.name, int(s.score / 5 * 100), s.level) for s in p.skills[:6])
            st.markdown(bars, unsafe_allow_html=True)
        else:
            st.caption("No individual assessment — matches use the practice-area average.")

        st.markdown('<div style="font-size:12px;font-weight:800;color:#3F138D;'
                    'margin:10px 0 2px">PROJECT HISTORY</div>', unsafe_allow_html=True)
        hist = "".join(
            f'<div style="font-size:12px;padding:3px 0;border-bottom:1px dashed #EAE7F4">'
            f'<b style="color:#140A45">{h.client}</b> · {h.project_id} '
            f'<span style="color:#9ca3af">· {h.allocation_pct:.0f}% · '
            f'{"current" if h.is_current else str(h.status).title()}</span></div>'
            for h in p.project_history[:5]
        ) or '<div style="font-size:12px;color:#6b7280">No project history on record.</div>'
        st.markdown(hist, unsafe_allow_html=True)

    with c_right:
        st.markdown('<div style="font-size:12px;font-weight:800;color:#3F138D;'
                    'margin:10px 0 2px">CURRENT ALLOCATIONS</div>', unsafe_allow_html=True)
        cur = "".join(
            _kv(f"{a.client} · {a.project_id}",
                f"{a.allocation_pct:.0f}% · " +
                (f"{a.release_date:%d %b}" if a.release_date else "open-ended"))
            for a in p.current_allocations[:5]
        ) or ('<div style="font-size:12px;color:#065f46;font-weight:600">'
              'On the bench — fully available now.</div>')
        st.markdown(cur, unsafe_allow_html=True)

        if p.opportunities:
            st.markdown('<div style="font-size:12px;font-weight:800;color:#3F138D;'
                        'margin:10px 0 2px">BEST-FIT OPPORTUNITY — EVIDENCE</div>',
                        unsafe_allow_html=True)
            o = p.opportunities[0]
            st.markdown(
                f'<div style="font-size:13px;font-weight:800;color:#140A45">'
                f'{o.client} · {o.demand_id} '
                f'<span style="color:{JMAN_PURPLE}">{o.match_score*100:.0f}% match</span></div>'
                + _bar("Skill fit", int(o.skill_fit * 100))
                + _bar("Availability", int(o.availability_fit * 100))
                + _bar("Practice fit", int(o.coe_fit * 100)),
                unsafe_allow_html=True)

        if p.risks:
            st.markdown('<div style="font-size:12px;font-weight:800;color:#b45309;'
                        'margin:10px 0 2px">RISKS</div>', unsafe_allow_html=True)
            for r in p.risks[:3]:
                st.markdown(f'<div style="font-size:12px;color:#92400e">'
                            f'⚠ {r.risk_type.replace("_", " ").title()} ({r.severity})</div>',
                            unsafe_allow_html=True)

    st.divider()
    d1, d2 = st.columns(2)
    with d1:
        if st.button("👤 Open full Employee 360 page →", type="primary",
                     width='stretch', key=f"drawer_full_{emp_id}"):
            st.session_state.profile_emp = emp_id
            st.switch_page("pages/7_Employee_360.py")
    with d2:
        if st.button("Close", width='stretch', key=f"drawer_close_{emp_id}"):
            st.rerun()
