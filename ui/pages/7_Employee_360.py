"""
Employee 360° Intelligence — the flagship Resource-Manager workspace.

Everything a RM needs to make a staffing decision about one person, on one
screen: who they are, what they're good at (verified), where they've worked,
how busy they are, when they free up, which pipeline opportunities fit them,
and what risks to watch — plus an AI summary. All data is assembled from the
existing intelligence layers (no new business logic).
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import streamlit as st
from ui._wdos import get_app, cached_employee_360, cached_employee_ids
from ui._components import inject_css, page_header, JMAN_PURPLE, JMAN_MAGENTA, JMAN_INDIGO

st.set_page_config(page_title="WDOS | Employee 360", page_icon="👤", layout="wide")
inject_css()

# ── page-specific premium styling ────────────────────────────────────────────
st.markdown(f"""<style>
.e360-card {{ background:#fff; border:1.5px solid #E5E1F2; border-radius:18px;
  padding:18px 20px; margin:8px 0; box-shadow:0 4px 18px rgba(118,23,162,.06);
  transition:box-shadow .18s ease, transform .18s ease; }}
.e360-card:hover {{ box-shadow:0 10px 30px rgba(118,23,162,.12); transform:translateY(-1px); }}
.e360-avatar {{ width:84px; height:84px; border-radius:22px;
  background:linear-gradient(135deg,{JMAN_INDIGO},{JMAN_PURPLE} 60%,{JMAN_MAGENTA});
  color:#fff; display:flex; align-items:center; justify-content:center;
  font-size:30px; font-weight:900; letter-spacing:-1px;
  box-shadow:0 8px 22px rgba(118,23,162,.30); }}
.e360-sectitle {{ font-size:13px; font-weight:800; color:{JMAN_INDIGO};
  letter-spacing:.4px; margin:2px 0 10px; display:flex; align-items:center; gap:7px; }}
.e360-kv {{ display:flex; justify-content:space-between; padding:5px 0;
  border-bottom:1px dashed #EAE7F4; font-size:13px; }}
.e360-kv .k {{ color:#6b7280; }}
.e360-kv .v {{ color:#140A45; font-weight:700; text-align:right; }}
.e360-bar-bg {{ background:#EAE7F4; border-radius:99px; height:9px; margin-top:4px; overflow:hidden; }}
.e360-bar-fill {{ height:9px; border-radius:99px;
  background:linear-gradient(90deg,{JMAN_PURPLE},{JMAN_MAGENTA}); }}
.e360-gauge {{ width:120px; height:120px; border-radius:50%; display:flex;
  align-items:center; justify-content:center; margin:0 auto; }}
.e360-gauge-inner {{ width:92px; height:92px; border-radius:50%; background:#fff;
  display:flex; flex-direction:column; align-items:center; justify-content:center; }}
.e360-chip {{ display:inline-block; padding:4px 12px; border-radius:20px;
  font-size:11px; font-weight:800; letter-spacing:.3px; }}
.e360-tl {{ border-left:2.5px solid #E5E1F2; padding:2px 0 14px 16px; margin-left:8px;
  position:relative; }}
.e360-tl-dot {{ width:11px; height:11px; border-radius:50%; position:absolute; left:-6.5px; top:3px;
  background:linear-gradient(135deg,{JMAN_PURPLE},{JMAN_MAGENTA}); box-shadow:0 0 0 3px #f3e8ff; }}
.e360-opp {{ background:linear-gradient(135deg,#faf5ff,#fdf4ff); border:1.5px solid #e9d5ff;
  border-radius:14px; padding:14px 16px; margin:8px 0; }}
</style>""", unsafe_allow_html=True)

app = get_app()

# ── icons (inline outline SVG — no emojis) ───────────────────────────────────
def _svg(path: str, size: int = 16, color: str = JMAN_PURPLE) -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round">{path}</svg>')

IC_USER   = _svg('<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>')
IC_SKILL  = _svg('<path d="M12 20V10"/><path d="M18 20V4"/><path d="M6 20v-4"/>')
IC_STAR   = _svg('<path d="M12 2l3 7 7 .5-5.5 4.5L18 21l-6-4-6 4 1.5-7L2 9.5 9 9z"/>')
IC_HIST   = _svg('<path d="M3 3v5h5"/><path d="M3.05 13A9 9 0 1 0 6 5.3L3 8"/><path d="M12 7v5l4 2"/>')
IC_ALLOC  = _svg('<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M9 3v18"/><path d="M3 9h6"/>')
IC_TARGET = _svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>')
IC_ALERT  = _svg('<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4"/><path d="M12 17h.01"/>', color="#b45309")
IC_AI     = _svg('<path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/><circle cx="12" cy="12" r="3.2"/>', color=JMAN_MAGENTA)

# ── chip helpers (semantic colours) ──────────────────────────────────────────
def chip(text: str, kind: str) -> str:
    palette = {
        "bench":   ("#d1fae5", "#065f46"), "available": ("#d1fae5", "#065f46"),
        "allocated": ("#dbeafe", "#1e40af"), "ok": ("#d1fae5", "#065f46"),
        "watch":   ("#fef3c7", "#92400e"), "risk": ("#fef3c7", "#92400e"),
        "critical": ("#fee2e2", "#991b1b"), "over": ("#fee2e2", "#991b1b"),
        "brand":   ("#f3e8ff", JMAN_PURPLE), "ready": ("#d1fae5", "#065f46"),
        "limited": ("#fef3c7", "#92400e"), "committed": ("#eef0f4", "#4b5563"),
    }
    bg, fg = palette.get(kind, ("#eef0f4", "#4b5563"))
    return f'<span class="e360-chip" style="background:{bg};color:{fg}">{text}</span>'


def bar(label: str, score_0_5: int, sub: str) -> str:
    pct = int(max(0, min(5, score_0_5)) / 5 * 100)
    return (f'<div style="margin:8px 0">'
            f'<div style="display:flex;justify-content:space-between;font-size:13px">'
            f'<span style="color:#374151;font-weight:600">{label}</span>'
            f'<span style="color:{JMAN_PURPLE};font-weight:700;font-size:12px">{sub}</span></div>'
            f'<div class="e360-bar-bg"><div class="e360-bar-fill" style="width:{pct}%"></div></div></div>')


def fit_bar(label: str, value_0_1: float) -> str:
    pct = int(max(0, min(1, value_0_1)) * 100)
    return (f'<div style="margin:5px 0">'
            f'<div style="display:flex;justify-content:space-between;font-size:11px">'
            f'<span style="color:#6b7280">{label}</span>'
            f'<span style="color:{JMAN_PURPLE};font-weight:700">{pct}%</span></div>'
            f'<div class="e360-bar-bg" style="height:6px"><div class="e360-bar-fill" style="height:6px;width:{pct}%"></div></div></div>')


# ═════════════════════════════════════════════════════════════════════════════
page_header("Employee 360° Intelligence",
            "Everything you need to make a staffing decision about one person — on one screen",
            "👤")

# ── employee selector (pre-filled from Allocation Report click) ───────────────
ids = cached_employee_ids(app)
preselect = st.session_state.get("profile_emp")
default_idx = ids.index(preselect) if preselect in ids else 0

sel_col, _ = st.columns([2, 3])
with sel_col:
    emp_id = st.selectbox("Select an employee", ids, index=default_idx,
                          help="Type to search by employee ID")
st.session_state.profile_emp = emp_id

p = cached_employee_360(app, emp_id)
if p is None:
    st.error(f"No profile found for {emp_id}.")
    st.stop()

# bench/risk chip kinds
bench_kind = {"Bench": "bench", "Allocated": "allocated", "Over-allocated": "over"}.get(p.bench_status, "allocated")
risk_kind = {"OK": "ok", "Watch": "watch", "At risk": "risk", "Critical": "critical"}.get(p.risk_status, "ok")
ready_kind = {"Ready now": "ready", "Limited": "limited", "Committed": "committed"}.get(p.readiness_label, "committed")
ready_color = {"ready": "#059669", "limited": "#d97706", "committed": "#6b7280"}[ready_kind]
initials = p.employee_id.replace("EMP", "E")[:3]

left, centre, right = st.columns([1.05, 1.55, 1.25], gap="medium")

# ═════════════════════ LEFT — SUMMARY ════════════════════════════════════════
with left:
    avail_txt = (f"{p.next_free_date:%d %b %Y}" if p.next_free_date else "Open-ended")
    bill_txt = (f"{p.billability_pct:.0f}%" if p.billability_pct is not None else "—")
    status_chip = chip("Resigning", "critical") if p.is_resigning else chip("Active", "ok")

    st.markdown(f"""<div class="e360-card">
      <div style="display:flex;gap:14px;align-items:center">
        <div class="e360-avatar">{initials}</div>
        <div>
          <div style="font-size:22px;font-weight:900;color:#140A45;line-height:1.1">{p.employee_id}</div>
          <div style="font-size:13px;color:{JMAN_PURPLE};font-weight:700;margin-top:2px">{p.designation}</div>
          <div style="font-size:12px;color:#6b7280;margin-top:2px">{p.coe} · {p.location}</div>
        </div>
      </div>
      <div style="margin-top:14px">
        <div class="e360-kv"><span class="k">Practice (COE)</span><span class="v">{p.coe}</span></div>
        <div class="e360-kv"><span class="k">Experience at JMAN</span><span class="v">{p.tenure_years} yrs</span></div>
        <div class="e360-kv"><span class="k">Grade tier</span><span class="v">{p.grade_tier}</span></div>
        <div class="e360-kv"><span class="k">Department</span><span class="v">{p.department}</span></div>
        <div class="e360-kv"><span class="k">Employment</span><span class="v">{status_chip}</span></div>
      </div>
    </div>""", unsafe_allow_html=True)

    # capacity card
    st.markdown(f"""<div class="e360-card">
      <div class="e360-sectitle">{IC_USER} CAPACITY &amp; AVAILABILITY</div>
      <div class="e360-kv"><span class="k">Current allocation</span><span class="v">{p.current_allocation_pct:.0f}%</span></div>
      <div class="e360-kv"><span class="k">Spare capacity</span><span class="v">{p.remaining_fte:.0f}%</span></div>
      <div class="e360-kv"><span class="k">Active projects</span><span class="v">{p.active_project_count}</span></div>
      <div class="e360-kv"><span class="k">Billability</span><span class="v">{bill_txt}</span></div>
      <div class="e360-kv"><span class="k">Utilisation</span><span class="v">{chip(p.bench_status, bench_kind)}</span></div>
      <div class="e360-kv"><span class="k">Free from</span><span class="v">{avail_txt}</span></div>
    </div>""", unsafe_allow_html=True)

    # readiness gauge + risk
    gauge_bg = (f"conic-gradient({ready_color} {p.readiness_score*3.6:.0f}deg, #EAE7F4 0deg)")
    st.markdown(f"""<div class="e360-card" style="text-align:center">
      <div class="e360-sectitle" style="justify-content:center">{IC_TARGET} DECISION READINESS</div>
      <div class="e360-gauge" style="background:{gauge_bg}">
        <div class="e360-gauge-inner">
          <div style="font-size:30px;font-weight:900;color:{ready_color};line-height:1">{p.readiness_score}</div>
          <div style="font-size:10px;color:#9ca3af">/ 100</div>
        </div>
      </div>
      <div style="margin-top:10px">{chip(p.readiness_label, ready_kind)} {chip("Risk: "+p.risk_status, risk_kind)}</div>
      <div style="font-size:11px;color:#9ca3af;margin-top:8px">Blend of spare capacity &amp; verified-skill confidence</div>
    </div>""", unsafe_allow_html=True)

# ═════════════════════ CENTRE — SKILLS / COMPETENCIES / HISTORY ══════════════
with centre:
    # Skills
    if p.skills:
        track_note = ("" if p.skill_track == "A" else
                      '<div style="font-size:11px;color:#92400e;background:#fef3c7;border-radius:6px;'
                      'padding:5px 8px;margin-bottom:8px">Estimated from practice area — not individually assessed yet.</div>')
        bars = "".join(bar(s.name, s.score, s.level) for s in p.skills)
        verified_badge = chip("Verified skills", "brand") if p.skill_track == "A" else chip("Estimated", "limited")
        st.markdown(f"""<div class="e360-card">
          <div class="e360-sectitle">{IC_SKILL} SKILLS INTELLIGENCE &nbsp; {verified_badge}</div>
          {track_note}{bars}
        </div>""", unsafe_allow_html=True)
    else:
        st.markdown(f"""<div class="e360-card">
          <div class="e360-sectitle">{IC_SKILL} SKILLS INTELLIGENCE</div>
          <div style="font-size:13px;color:#6b7280">No individual skill assessment on record for this employee.
          Recommendations use the practice-area (COE) average as a surrogate, so they are never scored zero —
          but a formal assessment would sharpen every match.</div>
        </div>""", unsafe_allow_html=True)

    # Competencies
    if p.competencies_assessed and p.competencies:
        cbars = "".join(bar(c.name, c.score, ("Demonstrated" if c.demonstrated else f"Level {c.score}/5"))
                        for c in p.competencies)
        st.markdown(f"""<div class="e360-card">
          <div class="e360-sectitle">{IC_STAR} CONSULTING COMPETENCIES</div>{cbars}
        </div>""", unsafe_allow_html=True)
    else:
        st.markdown(f"""<div class="e360-card">
          <div class="e360-sectitle">{IC_STAR} CONSULTING COMPETENCIES</div>
          <div style="font-size:13px;color:#6b7280">Competency assessment not yet completed for this employee.
          Only a subset of the workforce has been assessed against the five JMAN consulting competencies.</div>
        </div>""", unsafe_allow_html=True)

    # Project history
    hist_stats = (f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px">'
                  f'{chip(str(p.total_projects)+" projects", "brand")} '
                  f'{chip("Avg "+str(p.avg_project_duration_days)+"d", "allocated")} '
                  f'{chip(str(p.repeat_clients)+" repeat clients", "ok")} '
                  f'{chip("Now: "+p.current_client, "watch")}</div>')
    if p.industries:
        hist_stats += (f'<div style="font-size:11px;color:#9ca3af;margin-bottom:10px">'
                       f'Domains: {", ".join(p.industries[:6])}</div>')
    rows = ""
    for h in p.project_history[:8]:
        s = f"{h.start:%b %Y}" if h.start else "—"
        e = ("present" if h.is_current else (f"{h.end:%b %Y}" if h.end else "—"))
        dur = f"{h.duration_days}d" if h.duration_days else "—"
        st_kind = "ok" if str(h.status).upper().startswith("COMPLET") else ("allocated" if h.is_current else "committed")
        rows += (f'<div class="e360-tl"><div class="e360-tl-dot"></div>'
                 f'<div style="display:flex;justify-content:space-between;align-items:flex-start">'
                 f'<div><div style="font-weight:700;font-size:13px;color:#140A45">{h.client} &middot; {h.project_id}</div>'
                 f'<div style="font-size:11px;color:#6b7280">{h.role} · {h.coe} · {s} – {e} · {dur} · {h.allocation_pct:.0f}%</div></div>'
                 f'{chip(h.status.title(), st_kind)}</div></div>')
    if not rows:
        rows = '<div style="font-size:13px;color:#6b7280">No project history on record.</div>'
    st.markdown(f"""<div class="e360-card">
      <div class="e360-sectitle">{IC_HIST} PROJECT HISTORY</div>{hist_stats}{rows}
    </div>""", unsafe_allow_html=True)

# ═════════════════════ RIGHT — ALLOCATION / OPPS / RISK / AI ═════════════════
with right:
    # Current allocation
    if p.current_allocations:
        arows = ""
        for a in p.current_allocations[:6]:
            rel = f"{a.release_date:%d %b %Y}" if a.release_date else "Open-ended"
            d2r = (f" · {a.days_to_release}d" if a.days_to_release is not None and a.days_to_release >= 0 else "")
            arows += (f'<div class="e360-kv"><span class="k">{a.client} · {a.project_id}</span>'
                      f'<span class="v">{a.allocation_pct:.0f}% · {rel}{d2r}</span></div>')
        team_txt = ", ".join(p.current_team[:8]) if p.current_team else "—"
        st.markdown(f"""<div class="e360-card">
          <div class="e360-sectitle">{IC_ALLOC} CURRENT ALLOCATION</div>{arows}
          <div class="e360-kv"><span class="k">Reporting manager</span><span class="v">{p.current_manager}</span></div>
          <div style="font-size:11px;color:#9ca3af;margin-top:8px">Team: {team_txt}</div>
        </div>""", unsafe_allow_html=True)
    else:
        st.markdown(f"""<div class="e360-card">
          <div class="e360-sectitle">{IC_ALLOC} CURRENT ALLOCATION</div>
          <div style="font-size:13px;color:#065f46;font-weight:600">On the bench — fully available to deploy now.</div>
          <div class="e360-kv" style="margin-top:6px"><span class="k">Reporting manager</span><span class="v">{p.current_manager}</span></div>
        </div>""", unsafe_allow_html=True)

    # Opportunities
    st.markdown(f'<div class="e360-sectitle" style="margin-top:6px">{IC_TARGET} BEST-FIT PIPELINE OPPORTUNITIES</div>',
                unsafe_allow_html=True)
    for o in p.opportunities[:4]:
        track_lbl = "Verified" if o.track == "A" else "Estimated"
        st.markdown(f"""<div class="e360-opp">
          <div style="display:flex;justify-content:space-between;align-items:flex-start">
            <div><div style="font-weight:800;font-size:14px;color:#140A45">{o.client}</div>
            <div style="font-size:11px;color:#6b7280">{o.demand_id} · {o.coe} · {o.fte_required:.0f}% FTE</div></div>
            <div style="text-align:right"><div style="font-size:20px;font-weight:900;color:{JMAN_PURPLE}">{o.match_score*100:.0f}%</div>
            <div style="font-size:9px;color:#9ca3af">match · {track_lbl}</div></div>
          </div>
          {fit_bar("Skill fit", o.skill_fit)}{fit_bar("Availability", o.availability_fit)}{fit_bar("Practice fit", o.coe_fit)}
          <div style="font-size:11px;color:#374151;margin-top:6px">£{o.weekly_revenue:,.0f}/wk · {o.recommendation}</div>
        </div>""", unsafe_allow_html=True)
        if st.button(f"Open {o.demand_id} in Decision Hub →", key=f"opp_{o.demand_id}",
                     use_container_width=True):
            st.session_state.sel_demand = o.demand_id
            st.switch_page("pages/1_Decision_Hub.py")

    if not p.opportunities:
        st.caption("No open confirmed/high-confidence demands to match against right now.")

    # Risk intelligence
    st.markdown(f'<div class="e360-sectitle" style="margin-top:6px">{IC_ALERT} RISK INTELLIGENCE</div>',
                unsafe_allow_html=True)
    RISK_KIND = {"CRITICAL": "critical", "HIGH": "risk", "MEDIUM": "watch"}
    if p.risks:
        for r in p.risks:
            k = RISK_KIND.get(r.severity, "watch")
            nice = r.risk_type.replace("_", " ").title()
            st.markdown(f"""<div class="e360-card" style="padding:10px 14px;margin:6px 0">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <span style="font-weight:700;font-size:13px;color:#140A45">{nice}</span>{chip(r.severity, k)}</div>
              <div style="font-size:11px;color:#6b7280;margin-top:3px">{r.description}</div>
            </div>""", unsafe_allow_html=True)
    else:
        st.markdown('<div class="e360-card" style="padding:10px 14px">'
                    '<span style="font-size:13px;color:#065f46;font-weight:600">No structural risks flagged.</span></div>',
                    unsafe_allow_html=True)

    # AI summary
    st.markdown(f'<div class="e360-sectitle" style="margin-top:6px">{IC_AI} AI SUMMARY</div>',
                unsafe_allow_html=True)
    if st.button("✨ Generate AI staffing summary", use_container_width=True, type="primary",
                 key="ai_summary_btn"):
        top_skills = ", ".join(f"{s.name} ({s.level})" for s in p.skills[:6]) or "no assessed skills"
        top_opp = (f"{p.opportunities[0].client} ({p.opportunities[0].match_score*100:.0f}% match)"
                   if p.opportunities else "none open")
        risks_txt = ", ".join(f"{r.risk_type} ({r.severity})" for r in p.risks) or "none"
        q = (
            f"Give a 4-sentence staffing summary for employee {p.employee_id}, a {p.designation} "
            f"in {p.coe} based in {p.location} with {p.tenure_years} years at the firm. "
            f"They are currently {p.current_allocation_pct:.0f}% allocated across {p.active_project_count} "
            f"projects ({p.bench_status}), with {p.remaining_fte:.0f}% spare capacity, "
            f"free from {p.next_free_date or 'open-ended'}. Verified strengths: {top_skills}. "
            f"Best-fit opportunity: {top_opp}. Risks: {risks_txt}. "
            f"Explain their strongest skills, what projects best fit them, when they become available, "
            f"and whether to allocate them now. Be specific and decisive."
        )
        with st.spinner("Generating summary..."):
            try:
                ans = app.chat(q)
            except Exception as e:
                ans = f"AI unavailable: {e}"
        st.markdown(f"""<div class="e360-card" style="background:linear-gradient(135deg,#faf5ff,#fdf4ff);border-color:#e9d5ff">
          <div style="font-size:13px;line-height:1.6;color:#140A45">{ans}</div>
          <div style="font-size:10px;color:#9ca3af;margin-top:8px">AI explains; it never scores or ranks — that is the deterministic engine.</div>
        </div>""", unsafe_allow_html=True)
