"""
Resource Calendar — an Outlook/Teams-style month view of workforce events.

Every chip is an existing backend fact drawn on a calendar: people whose
allocations end (green), pipeline demands starting (purple), projects ramping
down and releasing their team (amber). Pick any day to inspect it and act —
open the person's 360 drawer or stage the demand in the Decision Hub.
Presentation only: no calculation happens here.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import calendar as _cal
from datetime import date, timedelta
import pandas as pd
import streamlit as st
from ui._wdos import get_app, cached_allocation_report, cached_project_health
from ui._components import inject_css, page_header, JMAN_PURPLE
from ui._drawer import open_employee_drawer

st.set_page_config(page_title="WDOS | Resource Calendar", page_icon="📆", layout="wide")
inject_css()

app = get_app()
today = date.today()

page_header("Resource Calendar",
            "Month view of releases, demand starts and team ramp-downs — capacity at a glance",
            "📆")

# ── MONTH NAVIGATION ─────────────────────────────────────────────────────────
if "cal_offset" not in st.session_state:
    st.session_state.cal_offset = 0

nav1, nav2, nav3, nav4, _sp = st.columns([0.6, 0.6, 0.9, 1.6, 3])
if nav1.button("◀ Prev", width='stretch'):
    st.session_state.cal_offset -= 1
    st.rerun()
if nav2.button("Next ▶", width='stretch'):
    st.session_state.cal_offset += 1
    st.rerun()
if nav3.button("📍 Today", width='stretch'):
    st.session_state.cal_offset = 0
    st.rerun()

_m0 = today.month - 1 + st.session_state.cal_offset
view_year, view_month = today.year + _m0 // 12, _m0 % 12 + 1
month_first = date(view_year, view_month, 1)
month_last = date(view_year, view_month, _cal.monthrange(view_year, view_month)[1])
nav4.markdown(f'<div style="font-size:20px;font-weight:900;color:#140A45;padding-top:2px">'
              f'{month_first:%B %Y}</div>', unsafe_allow_html=True)

# ── COLLECT EVENTS FOR THE VISIBLE MONTH (existing backend outputs only) ─────
GREEN, PURPLE, AMBER = "#059669", JMAN_PURPLE, "#d97706"
events: dict[date, list[dict]] = {}

def _add(d: date, color: str, text: str, kind: str, ident: str, detail: str):
    events.setdefault(d, []).append(
        {"color": color, "text": text, "kind": kind, "id": ident, "detail": detail})

alloc = cached_allocation_report(app)
for r in alloc[alloc["days_to_free"] >= 0].itertuples(index=False):
    d = pd.to_datetime(r.next_free_date).date()
    if month_first <= d <= month_last:
        _add(d, GREEN, f"🟢 {r.employee_id} free", "emp", str(r.employee_id),
             f"{r.employee_id} · {r.job_name} · {r.coe} — allocation ends, fully available")

for dm in app.demand.get_catalog():
    if dm.start_date and month_first <= dm.start_date <= month_last:
        _add(dm.start_date, PURPLE, f"🟣 {dm.demand_id}", "dem", dm.demand_id,
             f"{dm.demand_id} · {dm.client_id} · {dm.required_coe} · "
             f"{dm.fte_required:.0f}% FTE · {dm.confidence_tier} — demand starts")

for item in cached_project_health(app).ramp_down:
    d = today + timedelta(days=int(item.days_delta))
    if month_first <= d <= month_last:
        _add(d, AMBER, f"🟠 {item.project_id} ends", "proj", str(item.project_id),
             f"{item.project_id} · {item.client_id} — releases {item.headcount} staff "
             f"({item.total_fte:.0f}% FTE)")

n_ev = sum(len(v) for v in events.values())
k1, k2, k3, k4 = st.columns(4)
k1.metric("Events this month", n_ev)
k2.metric("People freeing", sum(1 for v in events.values() for e in v if e["kind"] == "emp"))
k3.metric("Demands starting", sum(1 for v in events.values() for e in v if e["kind"] == "dem"))
k4.metric("Projects ramping down", sum(1 for v in events.values() for e in v if e["kind"] == "proj"))

# ── MONTH GRID ───────────────────────────────────────────────────────────────
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
head = "".join(f'<div style="font-size:11px;font-weight:800;color:#9ca3af;'
               f'text-transform:uppercase;padding:4px 6px">{d}</div>' for d in DOW)

cells = ""
for week in _cal.Calendar(firstweekday=0).monthdatescalendar(view_year, view_month):
    for d in week:
        in_month = (d.month == view_month)
        is_today = (d == today)
        wknd = d.weekday() >= 5
        bg = "#fff" if in_month else "#fafafa"
        if wknd and in_month: bg = "#faf9fe"
        border = f"2px solid {JMAN_PURPLE}" if is_today else "1px solid #EAE7F4"
        daynum_c = JMAN_PURPLE if is_today else ("#140A45" if in_month else "#c4c4c4")
        chips = ""
        for e in events.get(d, [])[:3]:
            chips += (f'<div style="font-size:9.5px;font-weight:700;color:#fff;'
                      f'background:{e["color"]};border-radius:5px;padding:1px 5px;'
                      f'margin-top:2px;white-space:nowrap;overflow:hidden;'
                      f'text-overflow:ellipsis" title="{e["detail"]}">{e["text"]}</div>')
        extra = len(events.get(d, [])) - 3
        if extra > 0:
            chips += f'<div style="font-size:9px;color:#6b7280;margin-top:1px">+{extra} more</div>'
        cells += (f'<div style="background:{bg};border:{border};border-radius:10px;'
                  f'min-height:86px;padding:5px 7px">'
                  f'<div style="font-size:12px;font-weight:800;color:{daynum_c}">{d.day}</div>'
                  f'{chips}</div>')

st.markdown(
    f'<div style="display:grid;grid-template-columns:repeat(7,1fr);gap:5px;margin-top:6px">'
    f'{head}{cells}</div>',
    unsafe_allow_html=True)
st.caption("🟢 person's allocation ends (available from that day) · "
           "🟣 pipeline demand starts (staff needed) · 🟠 project ramp-down (team released). "
           "Hover a chip for details; inspect any day below to act on it.")

st.divider()

# ── DAY INSPECTOR — pick a day, act on its events ────────────────────────────
ic1, _ic2 = st.columns([1, 3])
with ic1:
    default_day = today if month_first <= today <= month_last else month_first
    inspect = st.date_input("Inspect a day", value=default_day,
                            min_value=month_first, max_value=month_last)

day_events = events.get(inspect, [])
if not day_events:
    st.info(f"No workforce events on {inspect:%A %d %B}.")
else:
    st.markdown(f'<div class="sec" style="margin-top:0">{inspect:%A %d %B} — '
                f'{len(day_events)} event(s)</div>', unsafe_allow_html=True)
    for i, e in enumerate(day_events[:12]):
        ec1, ec2 = st.columns([5, 1])
        with ec1:
            st.markdown(f"""<div class="wc" style="margin:3px 0;padding:8px 14px">
              <span style="color:{e['color']};font-weight:800">●</span>
              <span style="color:#374151;font-size:13px"> {e['detail']}</span>
            </div>""", unsafe_allow_html=True)
        with ec2:
            if e["kind"] == "emp":
                if st.button("👤 360°", key=f"cal_{i}", width='stretch'):
                    open_employee_drawer(e["id"])
            elif e["kind"] == "dem":
                if st.button("🎯 Staff it", key=f"cal_{i}", width='stretch'):
                    st.session_state.staged_demands = [e["id"]]
                    st.session_state.sel_demand = e["id"]
                    st.switch_page("pages/1_Decision_Hub.py")
            else:
                if st.button("🩺 Project", key=f"cal_{i}", width='stretch'):
                    st.switch_page("pages/3_Project_Health.py")
