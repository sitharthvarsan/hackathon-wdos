# WDOS — Enterprise UI/UX Rearchitecture Review

*Presentation-layer audit and redesign architecture. Scope: UI/UX, navigation, workflows, visualization, storytelling. The backend is treated as a fixed, validated source of truth — nothing below duplicates or alters any calculation.*

*Grounded in a full read of `ui/app.py`, all 7 pages, `ui/_wdos.py`, `ui/_components.py`, the orchestrator facade, and the raw datasets. Every claim below cites the file/line it comes from.*

---

## 0. Executive Summary — the honest verdict

WDOS's backend exposes **29 facade methods**. The UI consumes **17 of them**. The other 12 — including the complete decision-governance suite, the data-trust fingerprint, and the ILP planning optimiser — are invisible. The app also contains **zero charts** (only tables, metric cards, and CSS bars), **three fabricated numbers** that violate the project's own "never invent insights" rule, and **two business calculations living in Streamlit** that violate the presentation-only architecture.

The good news: the strongest asset (Decision Hub's select → evidence → simulate → approve → journal loop) is genuinely enterprise-grade, and most of the highest-value fixes are **pure UI work that consumes backend outputs that already exist**.

**The one-line thesis of this review:** WDOS doesn't need prettier dashboards — it needs to *show the parts of itself it already built*: governance, trust, risk worklist, the release calendar, and planning mode.

---

## 1. Integrity violations — fix before anything else (Phase 0)

These contradict WDOS's own Responsible-AI/no-fake-insights principles. A judge who spots one loses trust in every other number.

| # | Violation | Where | Fix |
|---|---|---|---|
| V1 | **Fabricated KPI**: "Delivery Risk: Medium → Low" in the Impact Simulator is hard-coded (`delivery_before = "Medium" if ris.ris_score < 70 else "Low"`) — it is not computed by any engine and always "improves" | `1_Decision_Hub.py:436-437, 458, 483` | Remove the row, or replace with a real simulator output (`employee_over_allocated_after`, `demands_losing_top_candidate` count) |
| V2 | **Hard-coded employee in an AI preset**: "🧑 Why EMP816?" assumes EMP816 is the top recommendation — it may not be, and the answer will confidently narrate a stale premise | `6_AI_Copilot.py:86` | Build the preset dynamically from the live top demand's actual top recommendation |
| V3 | **Business logic computed in Streamlit**: `can_deliver = ris.h_delivery >= 0.70 and snap.over_allocated_count < 200` (Q1) and `can_accept = snap.bench_count >= 20 and snap.bench_rate >= 0.08` (Q2) are verdict thresholds invented in the UI | `2_Executive_Dashboard.py:103, 132` | Either move thresholds into `config/settings.py` (single source of truth) or label the verdict "heuristic view" — today it presents as engine output |
| V4 | **Simulator ignores real durations**: revenue estimate hard-codes `weeks = 8.0` even though the pipeline's `Number of Weeks` column exists in the raw data | `decision_simulator.py:144` (backend, flagged not fixed here) | Presentation fix: caption the figure "assumes 8-week engagement where duration not specified" so the number is honest on screen |
| V5 | **Fake decision timeline steps**: "Allocation Updated / Forecast Recalculated / Audit Logged" render as workflow steps but only "Audit Logged" actually happens (`record_decision`); allocation and forecast are never touched | `1_Decision_Hub.py:551-583` | Relabel to what really happens ("Logged to Decision Journal ✓ · Allocation update: manual follow-up in JIN") — honesty is a feature here |

---

## 2. Complete UI / UX / Dashboard Audit (Task 1, 3, 15)

### Scorecard

| Page | Exec daily use? | RM daily use? | DM value? | CTO 30-sec clarity? | Judge wow? | Verdict |
|---|---|---|---|---|---|---|
| Home (`app.py`) | ~ | ~ | ✗ | ✓ | ~ | **Merge** into Command Center — 80% duplicates Exec Dashboard |
| 1 Decision Hub | ✗ | ✓✓ | ~ | ✓ | ✓✓ | **Keep — flagship.** Refine interactions |
| 2 Executive Dashboard | ✓ | ~ | ~ | ✓ | ✓ | **Promote** to Command Center (absorb Home); move Strategic Advisor to top |
| 3 Project Health | ✗ | ✓ | ✓✓ | ✓ | ~ | **Keep.** Add project→people links, filters |
| 4 Allocation Report | ✗ | ✓✓ | ✓ | ~ | ~ | **Keep.** Its row-click→360 is the best interaction in the app; add timeline view |
| 5 Capacity Check | ✓ | ~ | ✓ | ✓ | ~ | **Keep.** It's an island — needs a "carry into Decision Hub" bridge |
| 6 AI Copilot | ~ | ~ | ~ | ✓ | ✓ | **Modernize** — native `st.chat_message`/`st.chat_input`, dynamic presets |
| 7 Employee 360 | ✗ | ✓✓ | ✓ | ✓ | ✓✓ | **Keep — most polished page.** Make reachable from everywhere |

### Detailed findings per page

**Home (`app.py`)** — A decision-first hero ("You have 13 confirmed demands waiting") is the right instinct, but the page then repeats the same 5 KPIs the Exec Dashboard shows, and its right rail duplicates the sidebar navigation Streamlit already renders. Two pages both claiming to be "the morning view" is one too many. → Merge with Exec Dashboard into a single **Command Center**; the hero sentence survives as its headline.

**Decision Hub** — the strongest artifact in the app. The 5-step stepper, evidence bars with weights, exception governance (override reason picker, `BUSINESS_REASONS`), and the queue→case→simulate flow are genuinely SAP/ServiceNow-caliber ideas. Weaknesses:
- Every card in the 25-item queue carries its own `st.button("Select →")` + `st.rerun()` → full-page flash on every selection. → wrap queue + case panel in `st.fragment`.
- "Also consider: #2 EMP921 · 67%" chips are **dead UI** — rendered as HTML, not clickable (`1_Decision_Hub.py:279-292`).
- The compare feature only compares vs the top pick; alternatives can't be compared with each other.
- No **demand ageing** — nothing tells the RM "this confirmed demand has been waiting 45 days" (data exists in raw pipeline `Request Received`, not loaded — see §4).
- `cost_of_indecision` is recomputed with a per-session `st.session_state.confirmed` dict — good idea (live protected-revenue counter), correctly implemented.

**Executive Dashboard** — the 5-Questions framing is excellent and should survive. Weaknesses: RIS banner + KPI row duplicate Home; the **Strategic Advisor block (the best executive content — cost of delay, idle-bench opportunity cost, "the matching problem in one line") is buried at the very bottom** below two tables; the forecast is a plain table where a diverging gap-bar tells the story in one glance; Q1/Q2 verdicts are UI-side heuristics (V3); Q5's priority list is assembled in the page (acceptable as *presentation* of backend counts, but the thresholds `> 5`, `> 50` should live in config).

**Project Health** — a true worklist (each item carries "Decision: …" — exactly the problem statement's "decision it enables"). Weaknesses: overrunning tab renders up to 40 HTML cards with no sort/filter/search; project cards don't link to *who is on the project* (no Project 360); ramp-down table lists releasing staff but offers no "match these people to pipeline" action, despite the Decision Hub being one click away.

**Allocation Report** — the honest data-gap tab is a differentiator; keep it. The "Freeing Up Soon" tab is a sorted table of `days_to_free` — this is literally a **release timeline rendered as a table**; §6 upgrades it.

**Capacity Check** — clean verdict card. But after "✓ Yes — capacity exists… assign people in the Decision Hub", the user must navigate manually and re-find the demands. One `st.button` + `st.session_state` handoff fixes an obvious dead end.

**AI Copilot** — hand-rolled HTML chat bubbles instead of `st.chat_message` / `st.chat_input` (loses streaming affordance, auto-scroll, a11y); both the form path and preset path call `app.chat()` directly, deliberately bypassing `cached_chat` (comment says "bypass stale cache") — pick one strategy; presets are strong *content* (keep them).

**Employee 360** — the readiness gauge, verified-vs-estimated skill honesty, best-fit opportunities with "Open in Decision Hub →" cross-link: this is the model for what every page should feel like. Only gap: reachable solely via sidebar or the Allocation table click; §6 adds a global person-search and `st.dialog` quick-peek.

---

## 3. Hidden value already in the backend, invisible in the UI (Task 1)

Confirmed by grep: **zero** UI references to any of these.

| # | Backend capability | Where it lives | What it unlocks | Effort |
|---|---|---|---|---|
| H1 | **Decision Journal analytics** — `get_all_decisions`, `get_acceptance_rate`, `get_override_breakdown`, `get_outcome_distribution`, `get_timeline` | `decision_memory.py:141-239`, facade `acceptance_rate`/`override_breakdown` | A complete **Audit Trail / Governance page**: every decision, who made it, exception rate, override reasons. This is the "no hidden learning loop" story judges reward — currently invisible | Pure UI |
| H2 | **`data_fingerprint()`** — per-dataset quality summary (rows, issues by severity, actions taken) | `explainability_engine.py:231`, facade `data_fingerprint` | A **Data Trust page**: the Trust-Engine story told in the product instead of only in PDFs | Pure UI |
| H3 | **Individual risk items** — 214 risk objects (burnout, over-allocation, SPE, resignation) each with severity + description + employee/project | `risk_intelligence.py`, facade `risk_report()` | Today only *counts* surface (Home metrics, Exec Q1). A **Risk Watchlist** worklist page — filterable, linking each item to Employee 360 / Project Health — turns a number into actions | Pure UI |
| H4 | **ILP Planning Mode** — CP-SAT optimal bulk assignment across all demands | `optimisation/ilp_optimizer.py` (orphaned — imported nowhere) | A **"Plan the Quarter" button**: optimally staff every confirmed demand at once, then show the plan for approval. Contrast one-at-a-time vs optimal = a demo moment | UI + thin facade hook |
| H5 | **`simulate_all_candidates`** | `decision_simulator.py:162` | Side-by-side impact table of the top-3 candidates in one view instead of simulating one at a time | Pure UI |
| H6 | **`record_outcome` + outcome distribution** | `decision_memory.py:151, 217` | Close the loop: mark past decisions SUCCESS/STRUGGLED, show outcome stats in the Journal | Pure UI |
| H7 | **`forecast().get_shortage_coes()/get_surplus_coes()`** | `forecast_engine.py:114-120` | Direct "hire here / redeploy from here" pairing — the redeployment story in one panel | Pure UI |
| H8 | **`next_free_date` + `days_to_free` per employee** | already in the allocation DataFrame | The **Workforce Timeline** (§6) — no new backend needed | Pure UI |
| H9 | **Employee 360 `readiness_score`** | `employee_profile.py` | Shown only on the 360 page; surfacing it as a column in Allocation Report unifies the two pages' vocabulary | Pure UI |

## 4. Hidden insights in the raw data (Task 2) — honestly labelled

These are supported by the datasets but need a **small read-only backend accessor or loader field** (flagged, not silently built — per the no-logic-in-UI rule):

| Insight | Raw source | What's needed | Value |
|---|---|---|---|
| **Demand ageing** — days since a demand was requested; "confirmed and waiting 45 days" is a sharper urgency signal than overdue-vs-start-date alone | pipeline `Request Received` col (present in Forecast sheet, **not loaded** into `DemandRecord`) | 1 loader field + pass-through | High — sharpens Decision Hub urgency sort |
| **Real engagement duration** for simulator revenue | pipeline `Number of Weeks` (present, unused; simulator hard-codes 8) | 1 loader field | High — removes V4 |
| **Client priority & cluster views** | pipeline `Client Priority`, `Cluster` | 1–2 loader fields | Medium — exec lens |
| **EM (engagement manager) workload** | pipeline `EM` col | 1 loader field | Medium |
| **Bench ageing** — how long has each bench person been idle (accrued cost = days × daily rate) | last allocation end date per employee (allocation history) | small accessor | High — turns bench from a count into a cost story |
| **Skill concentration risk** — sub-skills where <3 people score ≥3 | existing S-matrix | small accessor | High — "single-point *skills*", complements SPE |
| **Cross-skilling candidates** — bench people one similarity-layer away from shortage-COE skills | existing S-matrix + forecast | accessor | Medium — growth story |
| **Client concentration** — top client's share of active FTE | project + allocation joins | accessor | Medium |
| **Utilisation trend** | timesheet (128K rows; currently only used for shadow detection) | accessor | Low-medium — trend needs careful date hygiene (known corrupt columns) |

**Recommendation:** implement the first two (demand ageing, real duration) — tiny, high-value, data already sitting in the file. Defer the rest; list them as "roadmap" in the demo narrative.

---

## 5. Information Architecture & Navigation redesign (Task 4)

Today: a flat 7-page sidebar plus a Home page that is itself a navigation menu. Redesign around **workflows**, using `st.navigation` + `st.Page` (modern API, sectioned sidebar, icons, no numbered filenames):

```
WDOS
├─ DECIDE
│   ⚡ Command Center      (merged Home + Exec Dashboard — the morning view)
│   🎯 Decision Hub        (the flagship workflow, unchanged role)
│   🧭 Capacity Check      (pre-sales verdict → bridges into Decision Hub)
├─ MONITOR
│   🩺 Project Health      (delivery worklist)
│   📋 Allocation & Bench  (current state + freeing-up)
│   ⚠️ Risk Watchlist      (NEW — H3: the 214 risk items as a filterable queue)
├─ PLAN
│   📅 Workforce Timeline  (NEW — §6: releases, demand starts, ramp-downs on one axis)
│   🔮 Forecast & Hiring   (redesigned forecast presentation)
│   🧠 Planning Mode       (NEW, stretch — H4: ILP quarter-planning)
├─ PEOPLE
│   👤 Employee 360
└─ GOVERN
    📜 Decision Journal    (NEW — H1: audit trail, acceptance rate, overrides)
    🛡️ Data Trust          (NEW — H2: fingerprint, quality reports, honesty ledger)
    🤖 AI Copilot
```

Why this shape: it mirrors the RM lifecycle in the problem statement (decide → monitor → plan), gives executives one landing surface, and makes the two invisible differentiators (governance + trust) first-class sections. Three of the four new pages are **pure consumers of existing backend methods**.

**Global interactions:** a sidebar person/demand search on every page (`st.selectbox` over `employee_ids()` + catalog) that opens `st.dialog` quick-peek with an "open full 360 →" button; every employee ID rendered anywhere becomes a link-button to the 360; every project ID links to Project Health filtered to it.

---

## 6. The Workforce Timeline (Tasks 6, 7) — the highest-impact new screen

All four data series already exist in backend outputs; this is pure composition:

| Swimlane | Source (existing) |
|---|---|
| 🟢 People freeing up | allocation df: `next_free_date`, `days_to_free` (0–90d window) |
| 🔵 Demands starting | demand catalog: `start_date`, tier, FTE |
| 🟠 Projects ramping down | project_health: `ramp_down` items (`days_delta`, headcount, FTE) |
| 🔴 Forecast shortage markers | forecast: shortage COEs at the 3-month and 6-month marks |

Rendering: **Altair Gantt** (`mark_bar` with `x`/`x2` on dates, `y` = swimlane; Altair ships with Streamlit — **no new dependency; plotly is NOT installed**) or, for full brand control, the app's existing HTML/CSS card idiom laid out on a week grid. Interactions: click a release → that person's 360 dialog; click a demand → Decision Hub with it pre-selected. Executive question answered in one glance: *"who comes free before each demand starts, and where do we still fall short?"* — the redeploy-before-hire story the problem statement asks for.

**Forecast page redesign** (replacing the plain table): per-COE **diverging gap bars** (supply − P50, red left / green right) with P25–P75 whiskers, plus a "Hiring timeline" strip derived from shortage COEs × horizon, plus the H7 shortage↔surplus redeployment pairing panel. A table remains available in an expander for the detail-oriented.

---

## 7. Visualization review (Task 8)

Current state: **the app has zero charts** — every visual is a metric card, an HTML/CSS progress bar, or a dataframe. The CSS evidence bars in Decision Hub are actually *good* (compact, branded); the gaps are aggregate views.

| Proposed | Where | Chart | Why | Verdict |
|---|---|---|---|---|
| Gap diverging bars | Forecast | Altair bar | One-glance shortage/surplus | ✅ build |
| Workforce Timeline | Plan section | Altair Gantt | §6 | ✅ build |
| COE capacity stacked bars (bench/engaged/over) | Command Center | Altair stacked bar | Replaces Q4 table scan | ✅ build |
| Demand funnel (PROBABILISTIC→HIGH→CONFIRMED, count + FTE) | Command Center / Capacity | 3 metric tiles or funnel bars | Pipeline conversion story; pure catalog aggregation | ✅ build (tiles) |
| Skill heatmap (COE × demanded skills) | Forecast/People | heatmap | Needs new accessor (§4) | ⏸ roadmap |
| Sankey (bench flow), Sunburst, Treemap | — | — | 17 COEs and no time-series history: a sorted bar beats all of these; they'd be decoration | ❌ reject — gimmick risk |

---

## 8. Streamlit modernization plan (Task 9, 10)

| Technique | Apply to | Effect |
|---|---|---|
| `st.navigation` + `st.Page` | whole app | Sectioned workflow nav (§5), clean page names, single entry point |
| `st.fragment` | Decision Hub queue, case panel, simulator; Copilot chat | Kills full-page flash on select/simulate — the single biggest perceived-speed win |
| `st.dialog` | Employee quick-peek, simulate-before-approve confirm, decision-confirmation | Progressive disclosure without navigation |
| `st.chat_message` / `st.chat_input` | AI Copilot | Native chat UX, streaming-ready |
| `st.toast` | After `record_decision` | "✓ EMP917 assigned — £3,000/wk protected" — feedback without a rerun banner |
| `st.status` | LLM calls (briefing, explain, compare) | Honest progress instead of frozen spinners |
| `st.segmented_control` | Queue filters (All/Confirmed/Overdue), forecast horizon | Tighter than radio |
| `st.popover` | Evidence factor details, "what's this score?" | Explainability-on-hover instead of page bloat |
| `dataframe` `column_config` (ProgressColumn) | Allocation %, scores in tables | In-table bars, no HTML |
| Session-state discipline | replace ad-hoc `st.rerun()` chains with fragment-scoped state | Fewer reruns, no flash |

**Interaction graph (Task 10):** Demand card → case panel (fragment) → candidate → simulate (fragment) → approve (dialog) → toast → Journal. Employee anywhere → 360 dialog → full 360. Project anywhere → Project Health filtered. Capacity verdict → "Stage these N demands in Decision Hub" → queue pre-filtered. Risk item → owning page. Timeline bar → 360/Hub.

---

## 9. Component & file plan (Task 20, 21)

```
ui/
├─ main.py                      # st.navigation entry point (replaces numbered-pages autoload)
├─ _wdos.py                     # unchanged (cache layer) + 3 new cached_ wrappers
│                               #   (cached_decisions, cached_fingerprint, cached_risk_items)
├─ _components.py               # + timeline_chart(), gap_bars(), funnel_tiles(), person_link()
├─ views/
│   ├─ command_center.py        # merged app.py + 2_Executive_Dashboard.py
│   ├─ decision_hub.py          # refactored with fragments (logic unchanged)
│   ├─ capacity_check.py        # + handoff button
│   ├─ project_health.py        # + filters, project→people links
│   ├─ allocation.py            # + timeline tab, readiness column
│   ├─ risk_watchlist.py        # NEW (consumes risk_report().critical/high/by_type)
│   ├─ workforce_timeline.py    # NEW (consumes alloc df + catalog + ramp_down + forecast)
│   ├─ forecast.py              # NEW presentation (consumes forecast())
│   ├─ employee_360.py          # unchanged + dialog variant
│   ├─ decision_journal.py      # NEW (consumes memory.get_all_decisions etc.)
│   ├─ data_trust.py            # NEW (consumes data_fingerprint())
│   └─ copilot.py               # native chat migration
```

Backend files touched: **none** for Phases 0–2 (except optionally `config/settings.py` for the V3 thresholds and a facade one-liner for ILP in Phase 3).

---

## 10. Judge-scored feature decisions (Task 14)

Scale 1–5. BV business value · IN innovation · TD technical difficulty (lower=easier) · PR production readiness · JA judge appeal.

| Feature | BV | IN | TD | PR | JA | Implement? | Reason |
|---|---|---|---|---|---|---|---|
| Kill fake KPIs (V1–V5) | 5 | – | 1 | 5 | 5 | **YES — first** | Integrity is the brand; a judge spotting a fake number is fatal |
| Decision Journal page | 5 | 4 | 1 | 5 | 5 | **YES** | Backend 100% built; governance is the differentiator no other team will have |
| Data Trust page | 4 | 4 | 1 | 5 | 4 | **YES** | Same — the trust story told in-product |
| Risk Watchlist | 5 | 3 | 2 | 5 | 4 | **YES** | Turns headline counts into a worklist; RM daily-use |
| Command Center merge | 4 | 2 | 2 | 4 | 4 | **YES** | Removes duplication; one morning view |
| Workforce Timeline | 5 | 5 | 3 | 4 | 5 | **YES** | The demo moment; pure composition of existing outputs |
| Forecast redesign (gap bars + hiring strip) | 4 | 3 | 2 | 4 | 4 | **YES** | Table → glanceable |
| Fragments/dialog/toast modernization | 3 | 2 | 2 | 4 | 3 | **YES** | Perceived speed; low risk |
| Copilot native chat | 3 | 2 | 1 | 4 | 3 | **YES** | Cheap polish |
| Capacity→Hub handoff | 4 | 2 | 1 | 5 | 3 | **YES** | Fixes a dead end |
| Multi-candidate simulate (H5) | 3 | 3 | 2 | 4 | 3 | **YES (P2)** | Backend exists |
| Demand ageing + real durations | 4 | 3 | 2* | 4 | 3 | **YES (P3)** | *Needs 2 loader fields — smallest justified backend touch |
| Planning Mode (ILP UI) | 4 | 5 | 3 | 3 | 5 | **STRETCH** | Killer demo, but OR-Tools latency + result-review UX needs care; only if time remains |
| Bench ageing / skill concentration / cross-skilling | 4 | 4 | 3 | 3 | 3 | **NO (roadmap)** | Needs new accessors; narrate as roadmap instead |
| Sankey/sunburst/treemap | 1 | 2 | 3 | 2 | 2 | **NO** | Decoration at this data scale |
| Utilisation trends from timesheet | 3 | 3 | 4 | 2 | 3 | **NO (roadmap)** | Known-corrupt date columns make trends risky to defend |

---

## 11. Phased implementation plan (Task 22) — demo-safe checkpoints

Each phase leaves the app fully working; stop after any phase and the demo is safe.

**Phase 0 — Integrity & dead-ends (~2h).** V1–V5 fixes; clickable alternative chips; Capacity→Hub handoff; dynamic Copilot preset. *No structural change.*

**Phase 1 — Surface the hidden backend (~1 day).** `st.navigation` IA (§5); merge Home+Exec into Command Center (Strategic Advisor promoted to top); new Decision Journal, Data Trust, Risk Watchlist pages (all pure consumers); toasts on decisions.

**Phase 2 — Plan section & polish (~1–1.5 days).** Workforce Timeline (Altair); Forecast redesign; fragments in Decision Hub; `st.dialog` quick-peek 360; native chat in Copilot; multi-candidate simulate.

**Phase 3 — Stretch (~1 day, only if time).** Demand ageing + real durations (2 loader fields); Planning Mode (ILP) behind a "beta" flag.

**Risk note:** a big-bang rewrite this close to judging is the main danger. The phase boundaries exist so the demo is never broken; Phase 0+1 alone deliver most of the judge-visible value.

---

## 12. Final architecture statement (Task 23)

WDOS's UI becomes a **thin, workflow-sectioned shell (DECIDE / MONITOR / PLAN / PEOPLE / GOVERN)** over the unchanged deterministic engine: every screen opens with the decision it enables, every number is a backend output (verifiably — no arithmetic in pages beyond formatting), every entity (person, demand, project, risk, decision) is clickable and leads to its 360/worklist, and the two previously invisible pillars — **governed decisions and trusted data** — get first-class surfaces. The AI remains a narrator with a visible boundary. Nothing in the presentation layer computes; everything in the backend that deserves an audience finally gets one.
