"""
Workforce Timeline — releases, demand starts and ramp-downs on one axis.

Answers the planning question no table can: "who comes free BEFORE each demand
starts — and where do we still fall short?" Every event is an existing backend
output (allocation report, demand catalog, project health, forecast); this page
only draws them on a shared time axis. Redeploy before you hire.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import date, timedelta
import altair as alt
import pandas as pd
import streamlit as st
from ui._wdos import (get_app, cached_allocation_report, cached_project_health,
                      cached_forecast)
from ui._components import inject_css, page_header, weekly_rev, JMAN_PURPLE, kpi_help
from ui._drawer import open_employee_drawer

st.set_page_config(page_title="WDOS | Workforce Timeline", page_icon="📅", layout="wide")
inject_css()

app = get_app()
today = date.today()

page_header("Workforce Timeline",
            "People freeing up · demands starting · projects ramping down — one axis, one plan",
            "📅")

wc1, wc2 = st.columns([1.2, 1])
with wc1:
    window = st.segmented_control("Planning window", [30, 60, 90], default=60,
                                  format_func=lambda d: f"Next {d} days")
with wc2:
    view = st.segmented_control("View", ["Events", "Gantt"], default="Events",
                                help="Events = when things happen · Gantt = how long they run")
window = window or 60
view = view or "Events"
horizon = today + timedelta(days=window)

# ── COLLECT EVENTS (all from existing backend outputs) ───────────────────────
LANE_RELEASE = "🟢 People freeing up"
LANE_DEMAND  = "🔵 Demands starting"
LANE_RAMP    = "🟠 Projects ramping down"

events: list[dict] = []

# 1) People freeing up — allocation report (next_free_date / days_to_free)
alloc = cached_allocation_report(app)
freeing = alloc[(alloc["days_to_free"] >= 0) & (alloc["days_to_free"] <= window)]
for r in freeing.itertuples(index=False):
    d = pd.to_datetime(r.next_free_date).date()
    events.append({
        "date": d, "lane": LANE_RELEASE, "who": str(r.employee_id),
        "detail": f"{r.employee_id} · {r.job_name} · {r.coe} · frees {d:%d %b}",
        "qty": 100.0, "group": str(r.coe),
    })

# 2) Demands starting — demand catalog
catalog = app.demand.get_catalog()
for dm in catalog:
    if dm.start_date and today <= dm.start_date <= horizon:
        events.append({
            "date": dm.start_date, "lane": LANE_DEMAND, "who": dm.demand_id,
            "detail": (f"{dm.demand_id} · {dm.client_id} · {dm.required_coe} · "
                       f"{dm.fte_required:.0f}% FTE · {dm.confidence_tier} · "
                       f"starts {dm.start_date:%d %b}"),
            "qty": float(dm.fte_required), "group": dm.confidence_tier,
        })

# 3) Projects ramping down — project health report
health = cached_project_health(app)
for item in health.ramp_down:
    end = today + timedelta(days=int(item.days_delta))
    if today <= end <= horizon:
        events.append({
            "date": end, "lane": LANE_RAMP, "who": str(item.project_id),
            "detail": (f"{item.project_id} · {item.client_id} · releases "
                       f"{item.headcount} staff ({item.total_fte:.0f}% FTE) on {end:%d %b}"),
            "qty": float(item.total_fte), "group": str(item.client_id),
        })

n_rel  = sum(1 for e in events if e["lane"] == LANE_RELEASE)
n_dem  = sum(1 for e in events if e["lane"] == LANE_DEMAND)
n_ramp = sum(1 for e in events if e["lane"] == LANE_RAMP)
fte_in  = sum(e["qty"] for e in events if e["lane"] != LANE_DEMAND)
fte_out = sum(e["qty"] for e in events if e["lane"] == LANE_DEMAND)

k1, k2, k3, k4 = st.columns(4)
k1.metric("People freeing up", n_rel, f"in {window} days")
k2.metric("Demands starting", n_dem, f"{fte_out:.0f}% FTE needed")
k3.metric("Projects ramping down", n_ramp, "capacity returning")
k4.metric("Capacity balance", f"{fte_in - fte_out:+,.0f}% FTE",
          "releases + ramp-downs vs incoming demand", delta_color="off")
with k4:
    kpi_help("capacity_balance")

# ── TIMELINE CHART ───────────────────────────────────────────────────────────
if not events:
    st.info(f"No workforce events in the next {window} days. Extend the window above.")
else:
    edf = pd.DataFrame(events)
    edf["date"] = pd.to_datetime(edf["date"])

    lane_colors = {LANE_RELEASE: "#059669", LANE_DEMAND: "#7617A2", LANE_RAMP: "#d97706"}
    base = alt.Chart(edf).mark_circle(opacity=0.75).encode(
        x=alt.X("date:T", title=None,
                scale=alt.Scale(domain=[str(today), str(horizon)]),
                axis=alt.Axis(format="%d %b", grid=True)),
        y=alt.Y("lane:N", title=None, sort=[LANE_DEMAND, LANE_RELEASE, LANE_RAMP]),
        size=alt.Size("qty:Q", legend=None, scale=alt.Scale(range=[60, 600])),
        color=alt.Color("lane:N", legend=None,
                        scale=alt.Scale(domain=list(lane_colors), range=list(lane_colors.values()))),
        tooltip=[alt.Tooltip("detail:N", title="Event"),
                 alt.Tooltip("date:T", title="Date", format="%d %b %Y"),
                 alt.Tooltip("qty:Q", title="FTE %", format=".0f")],
    ).properties(height=240)

    today_rule = alt.Chart(pd.DataFrame({"d": [str(today)]})).mark_rule(
        color="#111827", strokeDash=[4, 3]).encode(x="d:T")

    if view == "Events":
        st.altair_chart(base + today_rule, use_container_width=True)
        st.caption("Bubble size = FTE involved. Dashed line = today. "
                   "Purple = demand needing staff · green = person freeing up · amber = project releasing its team. "
                   "A purple bubble with no green/amber bubble to its LEFT is a staffing gap in the making.")
    else:
        # ── GANTT VIEW — durations as bars, click a bar for details + actions ─
        grows: list[dict] = []
        # Active projects (from the trust-validated project table, display only)
        try:
            pj = app.engine.get("project")
            pj = pj[(pj["project_status"].astype(str).str.upper() == "ACTIVE")
                    & ~pj["is_bau"].fillna(False)
                    & ~pj["is_sentinel_end"].fillna(False)].drop_duplicates("project_id")
            ps = pd.to_datetime(pj["project_start_date"], errors="coerce")
            pe = pd.to_datetime(pj["project_end_date"], errors="coerce")
            mask = ps.notna() & pe.notna() & (pe >= pd.Timestamp(today)) & (ps <= pd.Timestamp(horizon))
            for (_, row), s_, e_ in sorted(
                    zip(pj[mask].iterrows(), ps[mask], pe[mask]), key=lambda t: t[2])[:18]:
                grows.append({
                    "uid": f"P|{row.project_id}", "kind": "🏗 Active project",
                    "label": f"{row.project_id}",
                    "start": max(s_, pd.Timestamp(today) - pd.Timedelta(days=3)),
                    "end": e_,
                    "detail": f"{row.project_id} · {row.client_id} · ends {e_:%d %b %Y}",
                })
        except Exception:
            pass
        # Pipeline demands: start → start + real duration (4-week bar when unspecified)
        for dm in catalog:
            if dm.start_date and today <= dm.start_date <= horizon:
                dur = dm.duration_weeks or 4
                grows.append({
                    "uid": f"D|{dm.demand_id}", "kind": "🎯 Pipeline demand",
                    "label": f"{dm.demand_id} · {dm.client_id}"[:34],
                    "start": pd.Timestamp(dm.start_date),
                    "end": pd.Timestamp(dm.start_date) + pd.Timedelta(weeks=dur),
                    "detail": (f"{dm.demand_id} · {dm.client_id} · {dm.fte_required:.0f}% FTE · "
                               f"{dm.confidence_tier} · {dur:.0f} wks"
                               + ("" if dm.duration_weeks else " (default length)")),
                })
        # People: busy runway until they free up
        for r in freeing.sort_values("days_to_free").head(20).itertuples(index=False):
            end_ = pd.to_datetime(r.next_free_date)
            grows.append({
                "uid": f"E|{r.employee_id}", "kind": "👤 Allocation ends",
                "label": f"{r.employee_id} · {str(r.coe)[:16]}",
                "start": pd.Timestamp(today), "end": end_,
                "detail": f"{r.employee_id} · {r.job_name} · frees {end_:%d %b %Y}",
            })

        if not grows:
            st.info("Nothing to draw in this window.")
        else:
            gdf = pd.DataFrame(grows)
            pick = alt.selection_point(name="pick", fields=["uid"], on="click")
            gantt = alt.Chart(gdf).mark_bar(cornerRadius=4).encode(
                x=alt.X("start:T", title=None, axis=alt.Axis(format="%d %b"),
                        scale=alt.Scale(domain=[str(today - timedelta(days=3)), str(horizon)])),
                x2="end:T",
                y=alt.Y("label:N", sort=alt.EncodingSortField("start"), title=None),
                color=alt.Color("kind:N", title=None,
                                scale=alt.Scale(domain=["🏗 Active project", "🎯 Pipeline demand", "👤 Allocation ends"],
                                                range=["#3F138D", "#A11CC5", "#059669"]),
                                legend=alt.Legend(orient="top")),
                opacity=alt.condition(pick, alt.value(1.0), alt.value(0.55)),
                tooltip=[alt.Tooltip("detail:N", title="Item"),
                         alt.Tooltip("start:T", title="From", format="%d %b"),
                         alt.Tooltip("end:T", title="To", format="%d %b")],
            ).add_params(pick).properties(height=max(260, 17 * len(gdf)))

            sel_uid = None
            try:
                ev = st.altair_chart(gantt + today_rule, use_container_width=True,
                                     on_select="rerun", key="gantt_sel")
                pts = (ev.selection.get("pick") or []) if ev and ev.selection else []
                if pts:
                    sel_uid = pts[0].get("uid")
            except Exception:
                st.altair_chart(gantt + today_rule, use_container_width=True)

            st.caption("Click a bar to open its details. Indigo = live project · "
                       "magenta = incoming demand (bar length = real engagement duration "
                       "where the pipeline specifies one) · green = how long a person is still booked.")

            if sel_uid:
                srow = gdf[gdf["uid"] == sel_uid].iloc[0]
                dc1, dc2 = st.columns([4, 1])
                with dc1:
                    st.markdown(f"""<div class="wc" style="margin:4px 0;padding:10px 14px">
                      <b>{srow['kind']}</b> — {srow['detail']}
                    </div>""", unsafe_allow_html=True)
                with dc2:
                    kind_code, ident = sel_uid.split("|", 1)
                    if kind_code == "E":
                        if st.button("👤 360°", key="gantt_act", width='stretch'):
                            open_employee_drawer(ident)
                    elif kind_code == "D":
                        if st.button("🎯 Staff it", key="gantt_act", width='stretch'):
                            st.session_state.staged_demands = [ident]
                            st.session_state.sel_demand = ident
                            st.switch_page("pages/1_Decision_Hub.py")
                    else:
                        if st.button("🩺 Health", key="gantt_act", width='stretch'):
                            st.switch_page("pages/3_Project_Health.py")

    # ── FORECAST MARKERS ─────────────────────────────────────────────────────
    try:
        fc = cached_forecast(app)
        for months, gaps in ((3, fc.horizon_3m), (6, fc.horizon_6m)):
            if window >= months * 30:
                shortages = [g for g in gaps if g.risk_level == "SHORTAGE"]
                if shortages:
                    names = ", ".join(g.coe for g in shortages[:4])
                    st.warning(f"📍 **{months}-month mark:** forecast shortage in {len(shortages)} "
                               f"practice(s) — {names}. Plan hiring/redeployment before then "
                               f"(details in Forecast & Hiring).")
    except Exception:
        pass

    st.divider()

    # ── NEXT EVENTS — ACTIONABLE LIST ────────────────────────────────────────
    st.markdown('<div class="sec" style="margin-top:0">Next 10 events — act on them now</div>',
                unsafe_allow_html=True)
    upcoming = sorted(events, key=lambda e: e["date"])[:10]
    for i, e in enumerate(upcoming):
        col_e, col_a = st.columns([5, 1])
        color = lane_colors[e["lane"]]
        with col_e:
            st.markdown(f"""<div class="wc" style="margin:3px 0;padding:8px 14px">
              <span style="color:{color};font-weight:800">{e['date']:%d %b}</span>
              <span style="color:#374151;font-size:13px"> — {e['detail']}</span>
            </div>""", unsafe_allow_html=True)
        with col_a:
            if e["lane"] == LANE_RELEASE:
                if st.button("👤 360°", key=f"tl_{i}", width='stretch',
                             help=f"Open {e['who']} — pre-assign them before they hit the bench"):
                    st.session_state.profile_emp = e["who"]
                    st.switch_page("pages/7_Employee_360.py")
            elif e["lane"] == LANE_DEMAND:
                if st.button("🎯 Staff it", key=f"tl_{i}", width='stretch',
                             help="Open this demand in the Decision Hub"):
                    st.session_state.staged_demands = [e["who"]]
                    st.session_state.sel_demand = e["who"]
                    st.switch_page("pages/1_Decision_Hub.py")
            else:
                if st.button("🩺 Project", key=f"tl_{i}", width='stretch'):
                    st.switch_page("pages/3_Project_Health.py")

    st.caption(f"≈ £{weekly_rev(fte_out):,.0f}/week of demand starts inside this window — "
               "matching releases to demands here is the redeploy-before-hire play.")
