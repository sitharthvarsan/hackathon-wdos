"""Shared enterprise UI design system for WDOS — JMAN-branded (purple)."""
from __future__ import annotations
import streamlit as st
from datetime import date

# Financial assumptions have a single source of truth in config.settings.
# The UI must never define its own rate — every £ figure (backend and UI) scales
# from DAILY_BILLING_RATE_GBP so a firm can re-point WDOS to its real blended rate
# via the WDOS_DAILY_BILLING_RATE env var without touching code.
from config.settings import DAILY_BILLING_RATE_GBP, WORKING_DAYS_PER_WEEK

# ── JMAN brand palette (official spec — deep navy → purple → magenta) ─────────
# Single source of truth for every brand colour on the dashboard. The whole UI
# re-themes from this block; pages reference the role aliases below, never raw hex.
JMAN_NAVY       = "#0F0956"   # Deep Navy        — darkest, gradient anchor
JMAN_PRIMARY    = "#1A0C6F"   # Primary Purple   — deep brand base
JMAN_VIOLET     = "#3F138D"   # Brand Violet     — dark interactive
JMAN_ACCENT     = "#571596"   # Accent Purple    — mid gradient
JMAN_BRIGHT     = "#7617A2"   # Bright Purple    — primary interactive (buttons/scores/links)
JMAN_MAGENTA    = "#A11CC5"   # Highlight Magenta— accent
JMAN_LAVENDER   = "#C4BFDD"   # Soft Lavender    — tints, borders, tracks
JMAN_HIGHLIGHT  = "#C24FDD"   # bright glow (lightened magenta, for radial highlights)
JMAN_INK        = "#140A45"   # near-black navy-purple text
JMAN_MIST       = "#F5F3FB"   # soft lavender-tinted canvas
JMAN_BORDER     = "#E5E1F2"   # light lavender card border
JMAN_TRACK      = "#EAE7F4"   # light lavender progress track

# Role aliases used throughout the CSS/pages (kept stable so the whole dashboard
# re-themes from this one block without touching every call site)
JMAN_INDIGO     = JMAN_NAVY       # gradient start
JMAN_PURPLE_DK  = JMAN_VIOLET     # dark purple
JMAN_PURPLE     = JMAN_BRIGHT     # primary purple

# Backward-compat aliases (older pages reference the green names) → now purple
JMAN_GREEN      = JMAN_PURPLE
JMAN_GREEN_DK   = JMAN_PURPLE_DK
JMAN_GREEN_BR   = JMAN_MAGENTA

ENTERPRISE_CSS = f"""
<style>
:root {{
  --jman:{JMAN_PURPLE}; --jman-dk:{JMAN_PURPLE_DK}; --jman-br:{JMAN_MAGENTA};
  --jman-navy:{JMAN_NAVY}; --jman-primary:{JMAN_PRIMARY}; --jman-accent:{JMAN_ACCENT};
  --jman-indigo:{JMAN_INDIGO}; --jman-hi:{JMAN_HIGHLIGHT}; --ink:{JMAN_INK};
  --jman-lav:{JMAN_LAVENDER}; --jman-border:{JMAN_BORDER}; --jman-track:{JMAN_TRACK};
}}

/* Give the page real breathing room so headers never clip under the toolbar */
.block-container {{ padding-top: 2.6rem !important; max-width: 1300px; }}
header[data-testid="stHeader"] {{ background: transparent; }}

/* ── Modern gradient page header (self-padded → never clips) ── */
.page-head {{
  position:relative; overflow:hidden;
  background:linear-gradient(115deg,{JMAN_NAVY} 0%,{JMAN_PRIMARY} 26%,{JMAN_VIOLET} 50%,{JMAN_ACCENT} 70%,{JMAN_BRIGHT} 88%,{JMAN_MAGENTA} 112%);
  border-radius:18px; padding:22px 26px; margin:0 0 16px;
  box-shadow:0 14px 38px rgba(15,9,86,.32);
}}
.page-head::after {{
  content:""; position:absolute; right:-50px; top:-60px; width:230px; height:230px;
  background:radial-gradient(circle,rgba(194,79,221,.30),transparent 70%); border-radius:50%;
}}
.page-head::before {{
  content:""; position:absolute; left:0; top:0; bottom:0; width:5px;
  background:rgba(194,79,221,.85);
}}
.ph-title {{ font-size:26px; font-weight:900; color:#fff; line-height:1.12; letter-spacing:-.3px; }}
.ph-icon  {{ margin-right:8px; }}
.ph-sub   {{ font-size:13.5px; color:rgba(255,255,255,.92); margin-top:5px; font-weight:500; }}

/* ── Cards ── */
.wc {{ background:#fff; border:1.5px solid {JMAN_BORDER}; border-radius:16px;
      padding:14px 18px; margin:6px 0;
      transition: box-shadow .18s ease, border-color .18s ease, transform .18s ease; }}
.wc:hover {{ box-shadow:0 8px 26px rgba(118,23,162,.14); border-color:{JMAN_MAGENTA}; transform:translateY(-1px); }}
.wc-sel  {{ border:2px solid var(--jman) !important; background:{JMAN_MIST}; }}
.wc-crit {{ border-left:4px solid #dc2626 !important; }}
.wc-warn {{ border-left:4px solid #f59e0b !important; }}
.wc-ok   {{ border-left:4px solid #10b981 !important; }}

/* ── Status chips (semantic colours kept; brand = purple) ── */
.chip {{ display:inline-block; padding:3px 10px; border-radius:20px;
        font-size:11px; font-weight:700; letter-spacing:.3px; margin:2px; }}
.chip-red    {{ background:#fee2e2; color:#991b1b; }}
.chip-amber  {{ background:#fef3c7; color:#92400e; }}
.chip-green  {{ background:#d1fae5; color:#065f46; }}
.chip-emerald{{ background:#d1fae5; color:#065f46; }}
.chip-blue   {{ background:#dbeafe; color:#1e40af; }}
.chip-purple {{ background:#f3e8ff; color:{JMAN_PURPLE}; }}
.chip-gray   {{ background:#eef0f4; color:#4b5563; }}
.chip-teal   {{ background:#ccfbf1; color:#0f766e; }}

/* ── Score display ── */
.score-giant {{ font-size:52px; font-weight:900; color:var(--jman); line-height:1; }}
.score-label {{ font-size:12px; color:#6b7280; font-weight:700; text-transform:uppercase;
               letter-spacing:.6px; margin-top:3px; }}
.score-sub   {{ font-size:14px; color:#374151; margin-top:4px; }}

/* ── Progress bars (brand = purple→magenta; semantic for low) ── */
.pb-row  {{ margin:7px 0; }}
.pb-head {{ display:flex; justify-content:space-between; font-size:13px; }}
.pb-name {{ color:#374151; font-weight:500; }}
.pb-val  {{ color:#6b7280; font-weight:600; font-size:12px; }}
.pb-bg   {{ background:{JMAN_TRACK}; border-radius:99px; height:7px; margin-top:3px; overflow:hidden; }}
.pb-g {{ background:linear-gradient(90deg,{JMAN_BRIGHT},{JMAN_MAGENTA}); height:7px; border-radius:99px; }}
.pb-b {{ background:linear-gradient(90deg,{JMAN_ACCENT},{JMAN_BRIGHT}); height:7px; border-radius:99px; }}
.pb-a {{ background:linear-gradient(90deg,#f59e0b,#d97706); height:7px; border-radius:99px; }}
.pb-r {{ background:linear-gradient(90deg,#f87171,#dc2626); height:7px; border-radius:99px; }}

/* ── Impact boxes ── */
.ib-before {{ background:#fffbeb; border:1px solid #fde68a; border-radius:10px; padding:14px; }}
.ib-after  {{ background:#ecfdf5; border:1px solid #86efac; border-radius:10px; padding:14px; }}
.ib-title  {{ font-size:10px; font-weight:800; letter-spacing:.8px; color:#9ca3af;
             text-transform:uppercase; margin-bottom:10px; }}
.ib-num    {{ font-size:22px; font-weight:800; }}
.ib-lbl    {{ font-size:12px; color:#6b7280; margin-top:1px; }}
.green-n   {{ color:#065f46; }}
.red-n     {{ color:#991b1b; }}
.gray-n    {{ color:#374151; }}

/* ── Section labels ── */
.sec {{ font-size:11px; font-weight:800; letter-spacing:.8px; color:#9ca3af;
       text-transform:uppercase; margin:14px 0 6px;
       border-bottom:1px solid {JMAN_TRACK}; padding-bottom:4px; }}

/* ── Hero stats on landing ── */
.hero-num   {{ font-size:40px; font-weight:900; line-height:1; }}
.hero-label {{ font-size:13px; color:#6b7280; font-weight:600; margin-top:2px; }}
.rev-big    {{ font-size:36px; font-weight:900; color:#991b1b; line-height:1; }}

/* ── Buttons (primary themed purple via config; add polish) ── */
.stButton > button {{ border-radius:10px; font-weight:600; transition:transform .12s ease, box-shadow .12s ease; }}
.stButton > button:hover {{ transform:translateY(-1px); box-shadow:0 6px 16px rgba(118,23,162,.22); }}
.stButton > button[kind="primary"] {{ background:linear-gradient(120deg,{JMAN_ACCENT},{JMAN_BRIGHT} 55%,{JMAN_MAGENTA}); border:none; }}

/* ── Tabs ── */
.stTabs [aria-selected="true"] {{ color:{JMAN_PURPLE} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background:{JMAN_PURPLE} !important; }}

/* ── Timeline ── */
.tl {{ border-left:2px solid {JMAN_BORDER}; padding:4px 14px; margin-left:6px;
      position:relative; font-size:13px; color:#374151; margin-bottom:4px; }}
.tl-dot       {{ width:9px;height:9px;background:#d1d5db;border-radius:50%;
                position:absolute;left:-5.5px;top:6px; }}
.tl-done .tl-dot   {{ background:{JMAN_MAGENTA}; }}
.tl-active .tl-dot {{ background:#f59e0b; }}
.tl-current .tl-dot{{ background:var(--jman); box-shadow:0 0 0 3px {JMAN_HIGHLIGHT}; }}
</style>
"""

FACTOR_LABELS = {
    "skill_match":  "Skill Fit",
    "coe_match":    "Practice Area Match",
    "grade_match":  "Seniority Match",
    "availability": "Availability",
    "history":      "Past Performance",
}

CONFIDENCE_META = {
    "HIGH":   ("Recommended",        "green",  "Strong evidence supports this assignment."),
    "MEDIUM": ("Worth Considering",  "blue",   "Good match with minor gaps."),
    "LOW":    ("Alternative Option", "amber",  "Estimated fit — limited skill data available."),
}

TIER_META = {
    "CONFIRMED":    ("Signed Deal",    "purple"),
    "HIGH":         ("Likely Deal",    "blue"),
    "PROBABILISTIC":("Possible Deal",  "gray"),
}


def inject_css():
    st.markdown(ENTERPRISE_CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "", icon: str = ""):
    """Modern JMAN-branded gradient page header (self-padded — never clips)."""
    ic = f'<span class="ph-icon">{icon}</span>' if icon else ""
    sub = f'<div class="ph-sub">{subtitle}</div>' if subtitle else ""
    st.markdown(
        f'<div class="page-head"><div class="ph-title">{ic}{title}</div>{sub}</div>',
        unsafe_allow_html=True,
    )


def chip(text: str, color: str = "gray") -> str:
    return f'<span class="chip chip-{color}">{text}</span>'


def pb(label: str, value: float, detail: str = "") -> str:
    w = max(0, min(100, int(value * 100)))
    fill = "pb-g" if value >= 0.75 else ("pb-b" if value >= 0.55 else ("pb-a" if value >= 0.35 else "pb-r"))
    pct = detail or f"{w}%"
    return (
        f'<div class="pb-row">'
        f'<div class="pb-head"><span class="pb-name">{label}</span><span class="pb-val">{pct}</span></div>'
        f'<div class="pb-bg"><div class="{fill}" style="width:{w}%"></div></div>'
        f'</div>'
    )


def rating(v: float) -> str:
    if v >= 0.90: return "Excellent"
    if v >= 0.75: return "Strong"
    if v >= 0.55: return "Good"
    if v >= 0.35: return "Fair"
    return "Limited"


def weekly_rev(fte: float) -> float:
    """Weekly revenue for a given FTE %, from the single centralised rate.
    Mirrors the backend formula in ExplainabilityEngine.cost_of_indecision()."""
    return fte / 100 * DAILY_BILLING_RATE_GBP * WORKING_DAYS_PER_WEEK


def urgency(demand) -> tuple[str, str, str]:
    """(level, chip_color, description)"""
    if demand.is_overdue:
        days = (date.today() - demand.start_date).days if demand.start_date else 0
        return "OVERDUE", "red", f"{days}d overdue" if days else "Overdue"
    if demand.confidence_tier == "CONFIRMED":
        if demand.start_date:
            days = (demand.start_date - date.today()).days
            if days <= 7:  return "URGENT",    "red",   f"Starts in {days}d"
            if days <= 21: return "THIS MONTH","amber", f"Starts in {days}d"
        return "ACTION NEEDED", "amber", "Start date TBC"
    if demand.confidence_tier == "HIGH":
        return "PIPELINE", "blue", f"{demand.probability:.0%} probability"
    return "WATCH", "gray", f"{demand.probability:.0%} probability"
