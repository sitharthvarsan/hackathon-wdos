"""
Data Trust — the Trust Engine's story, told inside the product.

Every number in WDOS rests on 8 validated datasets. This page shows exactly
what was loaded, what problems were found, how each was handled, and what is
honestly NOT computable — so any stakeholder can judge data confidence without
leaving the app. Pure consumer of data_fingerprint() and the quality reports.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import pandas as pd
import streamlit as st
from ui._wdos import get_app
from ui._components import inject_css, page_header, kpi_help

st.set_page_config(page_title="WDOS | Data Trust", page_icon="🛡️", layout="wide")
inject_css()

app = get_app()
fp = app.data_fingerprint()
reports = app.engine.get_all_reports()

page_header("Data Trust",
            "What was loaded, what was wrong, how it was fixed — and what we honestly can't compute",
            "🛡️")

st.markdown("""
<div style="background:#faf5ff;border:1px solid #e9d5ff;border-radius:8px;padding:10px 14px;
            font-size:13px;color:#7617A2;margin-bottom:6px">
  <b>The golden rule:</b> WDOS never edits the source files. Loaders fix data in memory,
  validators only report, and every issue below is logged with the action taken —
  transparent, auditable, reversible.
</div>
""", unsafe_allow_html=True)

# ── HEADLINE ─────────────────────────────────────────────────────────────────
conf = fp.get("data_confidence_label", "—")
conf_color = {"GOOD": "#065f46", "REVIEW NEEDED": "#92400e", "CRITICAL": "#991b1b"}.get(conf, "#374151")

m1, m2, m3, m4 = st.columns(4)
m1.metric("Datasets Validated", len(fp.get("datasets", [])))
m2.metric("Source Rows Processed", f"{fp.get('total_source_rows', 0):,}")
m3.metric("Critical Issues", fp.get("overall_critical", 0),
          "handled before any calculation", delta_color="inverse")
m4.markdown(f"""<div class="wc">
  <div class="hero-num" style="color:{conf_color};font-size:26px">{conf}</div>
  <div class="hero-label">Overall Data Confidence</div>
  <div style="font-size:11px;color:#9ca3af;margin-top:2px">validated {str(fp.get('validated_at', ''))[:16].replace('T', ' ')}</div>
</div>""", unsafe_allow_html=True)
with m4:
    kpi_help("data_confidence")

st.divider()

# ── PER-DATASET CARDS ────────────────────────────────────────────────────────
st.markdown('<div class="sec" style="margin-top:0">The 8 datasets</div>', unsafe_allow_html=True)

STATUS_STYLE = {
    "OK":       ("#d1fae5", "#065f46", "✓ Clean"),
    "HIGH":     ("#fef3c7", "#92400e", "⚠ Gaps flagged"),
    "CRITICAL": ("#fee2e2", "#991b1b", "⚠ Critical handled"),
}

cols = st.columns(4)
for i, ds in enumerate(fp.get("datasets", [])):
    bg, fg, label = STATUS_STYLE.get(ds["overall_status"], ("#eef0f4", "#4b5563", ds["overall_status"]))
    with cols[i % 4]:
        st.markdown(f"""<div class="wc" style="margin:4px 0">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <span style="font-weight:800;color:#111827;text-transform:capitalize">{ds['dataset']}</span>
            <span style="background:{bg};color:{fg};padding:2px 8px;border-radius:20px;
                         font-size:10px;font-weight:800">{label}</span>
          </div>
          <div style="font-size:22px;font-weight:900;color:#374151;margin:4px 0">{ds['rows']:,}<span style="font-size:12px;font-weight:500;color:#9ca3af"> rows</span></div>
          <div style="font-size:11px;color:#6b7280">
            {ds['critical']} critical · {ds['high']} high · {ds['medium']} medium · {ds['info']} info
          </div>
        </div>""", unsafe_allow_html=True)

st.divider()

# ── ISSUE DETAIL ─────────────────────────────────────────────────────────────
st.markdown('<div class="sec" style="margin-top:0">Every issue, and what was done about it</div>',
            unsafe_allow_html=True)
st.caption("From the machine-generated quality reports (`data/validated/reports/*.json`). "
           "Severity reflects business impact; the Action column shows how the pipeline handled it.")

SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
issue_rows = []
for name, rep in reports.items():
    for iss in rep.issues:
        issue_rows.append({
            "Dataset": name.title(),
            "Severity": iss.severity,
            "Check": iss.check.replace("_", " ").title(),
            "What was found": iss.description,
            "Action taken": iss.action.replace("_", " ").title(),
        })
issue_rows.sort(key=lambda r: SEV_ORDER.get(r["Severity"], 5))

def _sev_style(val):
    return {
        "CRITICAL": "background-color:#fee2e2;color:#991b1b;font-weight:700",
        "HIGH":     "background-color:#fef3c7;color:#92400e;font-weight:700",
        "MEDIUM":   "color:#4b5563",
        "INFO":     "color:#9ca3af",
    }.get(val, "")

idf = pd.DataFrame(issue_rows)
st.dataframe(idf.style.map(_sev_style, subset=["Severity"]),
             hide_index=True, width='stretch', height=420)

# ── HONESTY LEDGER ───────────────────────────────────────────────────────────
st.divider()
st.markdown('<div class="sec" style="margin-top:0">The honesty ledger — what WDOS refuses to fake</div>',
            unsafe_allow_html=True)

gap = app.billability_data_gap()
h1, h2 = st.columns(2)
with h1:
    st.markdown(f"""<div class="wc wc-crit">
      <div style="font-weight:800;color:#991b1b">Billability — not computable</div>
      <div style="font-size:13px;color:#374151;margin-top:6px">{gap.get('issue', 'is_billable flag is null in the timesheet data.')}</div>
      <div style="font-size:12px;color:#6b7280;margin-top:6px"><b>Rather than invent a figure,</b> WDOS discloses the gap and proposes the production fix: {gap.get('proposed_fix', 'enforce the billable flag at timesheet entry.')}</div>
    </div>""", unsafe_allow_html=True)
with h2:
    st.markdown("""<div class="wc wc-warn">
      <div style="font-weight:800;color:#92400e">Assumptions, stated openly</div>
      <div style="font-size:13px;color:#374151;margin-top:6px">
        · All £ figures use a <b>£600/day blended rate</b> — a configurable assumption, not the client rate card.<br>
        · Employees without individual skill assessments are scored on their practice-area average
          (always labelled <i>Estimated</i>, never presented as verified).<br>
        · Missing deal stages receive a neutral 50% probability prior.
      </div>
    </div>""", unsafe_allow_html=True)

st.caption("Compare `data/source/` (originals, byte-for-byte untouched) with `data/validated/` "
           "(clean parquet copies) to verify none of the source data was ever modified.")
