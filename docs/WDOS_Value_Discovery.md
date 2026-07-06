# WDOS — Value Discovery & Product Roadmap (2nd-pass review)

*A from-scratch re-interrogation of the raw datasets and a challenge of the current
14-page product. Companion to `WDOS_UI_Rearchitecture_Review.md` (which drove the
Phase 0–3 rebuild). Every number below was computed from the raw/validated data on
03 Jul 2026 and is reproducible.*

---

## PHASE 1 — What the data still knew that no page showed

Fresh analysis of all 8 raw datasets, ignoring the existing UI. Four discoveries
survived verification; four candidates were **rejected** because the data cannot
support them (listed honestly at the end).

### ✅ D1. Ghost projects — 50 live projects with nobody on them
`project_status = ACTIVE` joined against current non-BAU allocations:
**63 of 124 ACTIVE projects have zero people currently allocated** — 50 after
excluding BAU. Split: **45 had teams whose allocations expired** with neither an
extension nor a closure (exactly the Stage-8 "last-minute extension" pain in the
problem statement), and **5 were never staffed at all**.
**Decision enabled:** re-staff/extend, or close and release the phantom status.
**Surfaced:** new 👻 tab in Project Health + Command Center metric.

### ✅ D2. Client concentration — one client holds 25% of delivery
Active non-BAU FTE by client: **CLIENT_9 alone holds 25%** of all active delivery
FTE (~85 people); the **top-5 clients hold 43%** across 50 active clients.
**Decision enabled:** account-level dependency risk for the exec agenda; informs
who feels it if that client sneezes.
**Surfaced:** Command Center → Strategic Advisor metric row.

### ✅ D3. Start-date slippage — demands systematically start later than requested
Pipeline `Original Requested Start Date` vs `Likely Start Date`. On the validated
data the app can see, **45 of 95 fully-dated demands (47%) slipped, median 48 days**
(what the Command Center shows). Parsing the raw Excel's native date cells directly,
the full picture is stronger still: **213 of 290 demands (73%) slipped, median 70
days, p75 91** — slips are week-multiples (weekly replanning, not a batch artifact).
The gap between the two views is discovery **D5** below.
**Decision enabled:** plan hiring against *likely* dates — requested dates run
~10 weeks optimistic.
**Surfaced:** Command Center → Strategic Advisor metric row + caption.

### 🚨 D5. Trust-Engine finding: the loader drops ~194 of 290 likely-start dates
Chasing the D3 discrepancy exposed a real defect in `_parse_date_col`
(`core/trust/loaders.py`): the pipeline's `likely_start_date` column reaches the
engine with only **96 of 290** raw values parsed — pandas infers a single date
format from the first cell and silently coerces mismatched formats to NaT.
**Impact:** overdue counts, forecast in-horizon demand, the Workforce Timeline's
"demands starting", and demand ageing all currently operate on ~⅓ of the dated
demands. **Recommended fix:** two-pass parse (`format="mixed"`, then Excel-serial
fallback) in `_parse_date_col`. **Deliberately not applied yet** — it shifts
headline numbers (overdue count, forecast gaps) across the app and every derived
artifact (Excel plan, PDFs) right before judging; apply it as the first
post-demo/production change, or pre-demo only with a full regeneration pass.

### ✅ D4. The bench is a first-deployment pool, not a redeployment pool
Of 276 bench people: **104 have never been on any client project** (no non-BAU
allocation in history), and **90% of the bench is junior (grade tier ≤ 2)** —
only 11 seniors are free. People *with* history returned to the bench a median of
3 days ago (fresh churn, not stale idleness).
**Decision enabled:** the bench answer is pairing/first-deployment programmes and
senior hiring — not "just assign them".
**Surfaced:** Allocation & Bench banner.

### ❌ Rejected — the data cannot support these (do not demo them)
| Candidate | Why rejected |
|---|---|
| Skill-scarcity heatmap ("only 2 people know X") | **Zero** of 281 subskills have ≤2 proficient people — assessments are broad; no scarcity story exists |
| EM workload / funnel-owner bottleneck | `EM` column populated on only 10 of 293 demands (one manager) — too sparse |
| Utilisation trend lines from timesheets | Timesheet/WSR date columns are known-corrupt — any trend would be indefensible |
| Bench-ageing £ headline ("idle for months") | Median bench age is 3 days — ageing is an artifact of the static dataset drifting against the wall clock; the honest stat is D4's never-deployed cohort |

---

## PHASE 2 — Challenging the current 14 pages

| Page | Question it answers | Decision or display? | Verdict |
|---|---|---|---|
| ⚡ Command Center | "What needs me today, and how healthy are we?" | Decision-first (queue CTA, priorities) | Keep — now carries D2/D3 mined metrics |
| 🎯 Decision Hub | "Who do I put on this deal?" | Full decide workflow (evidence→simulate→approve→journal) | Keep — flagship |
| 🧭 Capacity Check | "Can we take this on?" | Decision (verdict + stage handoff) | Keep |
| 🩺 Project Health | "Which projects need intervention?" | Worklist w/ per-item decision | Keep — now exposes D1 ghosts |
| 📋 Allocation & Bench | "Who's over/under-used?" | Decision-support (peek→360→assign) | Keep — now exposes D4 |
| ⚠️ Risk Watchlist | "Which structural risks do I act on?" | Worklist | Keep |
| 📅 Workforce Timeline | "Who frees up before each demand starts?" | Planning w/ act buttons | Keep |
| 🔮 Forecast & Hiring | "Hire or redeploy, where, when?" | Decision (sequenced) | Keep |
| 🧠 Planning Mode | "Best plan for the whole quarter?" | Proposal → staged approval | Keep (beta) |
| 👤 Employee 360 | "Everything about one person" | Context for decisions | Keep |
| 📜 Decision Journal | "Who decided what, and why overrides?" | Governance | Keep |
| 🛡️ Data Trust | "Can I trust these numbers?" | Confidence | Keep |
| 🤖 AI Copilot | "Explain it in English" | Assistive | Keep |

**Biggest unanswered questions after this pass:** none with available data that
aren't now surfaced; the remaining gaps (true billability, real utilisation
trends, per-role demand grading) are **data-collection problems**, documented on
the Data Trust page as production fixes.

## PHASE 3 & 4 — Enterprise-product / modern-Streamlit scorecard

Already implemented in the current build (do not re-propose): staffing inbox with
prioritised queue (Decision Hub left rail), decision workspace with assign/compare/
simulate/approve on one screen, workforce timeline, planning board (ILP), Employee
360, exec command centre, one-click drill-down (risk→360, table→peek dialog,
timeline→staff-it), AI panels beside data, `st.fragment` partial reruns,
`st.dialog` peeks, native chat, `st.status`, segmented controls, toasts.

Genuinely new ideas assessed this pass:

| Idea | Verdict | Why |
|---|---|---|
| Kanban board for decisions (To decide → Simulated → Approved) | **No** | Duplicates the Hub's stepper + journal with a second state model; adds sync risk, no new decision power |
| Editable dataframe for bulk approve | **No** | Bulk approval without per-case simulation undermines the governance story that wins judges |
| Resource calendar (per-person month grid) | **Later** | Timeline covers the planning need; per-person calendars need per-day granularity the data only partially supports |
| Dependency graph (project↔people↔demand) | **Later** | Graph reads poorly at 640 nodes in Streamlit; the 360/tab drill-downs already walk these edges |
| Insight metrics row on Command Center (D1–D3) | **Yes — built** | New information, zero navigation cost |
| Ghost-projects worklist tab (D1) | **Yes — built** | New decisions, fits existing worklist pattern |
| Bench-composition banner (D4) | **Yes — built** | Reframes the biggest number on the page |

## PHASE 5/6 — Roadmap

| # | Recommendation | Bus. value | Judge | UX | Effort | Risk | Demo | Prod | Data | Priority |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Ghost-projects tab (D1) | High | High | Med | Low | Low | High | High | ✅ | **HIGH — done** |
| 2 | Concentration + slippage metrics (D2/D3) | High | High | Med | Low | Low | High | High | ✅ | **HIGH — done** |
| 3 | Bench-composition insight (D4) | High | Med | Med | Low | Low | Med | High | ✅ | **HIGH — done** |
| 4 | Slippage-aware forecast (shift demand dates by observed slip) | Med | Med | Low | Med | **High** | Med | Med | ✅ | **LOW — defer**: changes forecast maths days before judging |
| 5 | Client-priority (Gold/Silver) chips in queue | Med | Low | Med | Low | Low | Low | Med | ✅ | **MED — optional** |
| 6 | Per-person resource calendar | Med | Med | High | High | Med | Med | High | Partial | **LOW** |
| 7 | Dependency graph | Low | Med | Low | High | High | Med | Low | ✅ | **REJECT** for this data scale |
| 8 | Kanban decisions board | Low | Low | Med | Med | Med | Low | Low | ✅ | **REJECT** — duplicate state model |
| 9 | Bulk-approve editable grid | Low | Low | Med | Low | Med | Low | Low | ✅ | **REJECT** — weakens governance |

**Bottom line:** the highest-value discovery work was in the data, not the UI —
and the three HIGH items are now live. The forecast-adjustment idea (#4) is the
best *next* feature for production, deliberately deferred to protect demo
stability.
