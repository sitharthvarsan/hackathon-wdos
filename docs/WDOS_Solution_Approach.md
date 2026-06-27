# WDOS — Workforce Decision Operating System
### Solution Logic & Ideology — for team & judge review

**One-line pitch:** We did not build another resourcing *dashboard*. We built a *decision operating system* — every screen ends in a recommended action, backed by evidence, that a resource manager can defend.

---

## 1. The Problem (as we read it)

The firm has flat revenue despite high delivery volume. The root cause is not a lack of data — it is that **staffing decisions are made on negotiation and relationships, not evidence**:

- People are matched on **job title and grade**, not actual skills and competencies.
- **Over-allocation and silent project extensions** quietly remove people from the available pool.
- There is **no forward view** of whether capacity can meet the pipeline.
- There is **no live picture** of who is allocated where, at what utilisation, or whether the work is billable.

The brief is explicit: the output of every use case must **enable a specific business decision** — submissions are judged on *decision quality*, not technical sophistication. That single sentence shaped our entire design.

---

## 2. Our Ideology — five principles

**1. Decision-first, not report-first.**
Every screen answers: *What happened? Why? What should I do? What happens if I do it? Why should I trust it?* If a screen does not end in a decision, it does not ship.

**2. Evidence over black-box.**
Every recommendation carries its full evidence chain (skill fit, practice match, seniority, availability, history). The RM team must be able to *understand and defend* every number to a delivery partner. No unexplainable scores.

**3. Maths is deterministic. Language is AI.**
All scoring, ranking, forecasting and optimisation is **deterministic and reproducible**. The LLM layer *only* explains, summarises, and answers in plain English — it **never** ranks, scores, forecasts, or decides. This keeps the system trustworthy and auditable while still being human-friendly.

**4. Honesty about data gaps.**
Where the data is incomplete, we **flag it explicitly and propose a production fix**, rather than fabricating numbers. The brief rewards this; faking it is a disqualifier in our eyes.

**5. Usable without technical knowledge.**
Plain business language throughout — "Decision Readiness", "Verified vs Estimated Skills", "Staff freeing up in 30 days" — not "composite_score" or "Track A/B".

---

## 3. How We Solve Each Use Case

We address **all five** Problem-Statement deliverables, each as a dedicated decision tool.

### UC 1a — Resource Recommendation Engine  →  *Decision Hub*
For every pipeline demand we produce a **ranked list of available people matched on verified skills and competencies**, with a transparent score and flagged gaps.

- **Three-layer skill match** so nobody is invisible:
  1. *Exact match* against the skill matrix (highest confidence).
  2. *Lexical match* (TF-IDF character n-grams) for spelling/phrasing variants.
  3. *Semantic match* (MiniLM embeddings) for meaning-level similarity, at a discount.
  - If none apply, a **Centre-of-Excellence average surrogate** is used (labelled "Estimated Skills") so the ~750 people without a formal skill assessment still appear — never scored zero.
- **Composite score** = Skill 35% · Practice 25% · Seniority 20% · Availability 15% · History 5%.
- **Grade hard-block:** juniors never surface for senior roles.
- **Hire-vs-redeploy signal:** when no suitable internal candidate exists, we flag it.
- **What-if simulator:** preview the consequence of an assignment (utilisation, fragmentation, revenue protected) *before* committing.
- **Decision enabled:** replace negotiation-based staffing with evidence; surface hiring needs early.

### UC 1b — Project Health & Efficiency Monitor  →  *Project Health*
We scan every active project for three actionable signals, each with the decision attached:

- **Overrunning** — past planned end date but staff still allocated → *confirm extension & re-baseline, or close and release capacity.*
- **Ramp-down** — ending within 30 days → *pre-plan redeployment of the releasing people before they hit the bench.*
- **Delivery risk** — recent Weekly Status Reports show amber/red on scope, schedule, quality, CSAT, or team → *intervene on the specific failing dimension before it becomes an escalation.* (We use the **worst status across recent weeks**, because the latest single week is usually unreported.)
- **Decision enabled:** intervene early; release hidden capacity before it becomes an escalation.

### UC 2a — "Can We Take This On?"  →  *Capacity Check*
Select a set of pipeline demands and get an **evidence-based yes/no**: total FTE required, headcount equivalent, available delivery capacity, and the shortfall — broken down by practice area where the data allows.
- **Decision enabled:** say yes/no to new work with data; quantify redeploy-vs-hire.

### UC 2b — 6-Month Pipeline Outlook  →  *Executive Dashboard*
Supply-vs-demand gap by practice area at 3- and 6-month horizons, under **conservative / base / optimistic** scenarios (P25/P50/P75), flagging shortages and surpluses.
- **Decision enabled:** proactive hiring and redeployment before capacity pressure becomes acute.

### UC 3 — Current-State Allocation Report  →  *Allocation Report*
A live view of who is allocated where: utilisation bands (over / full / partial / bench), who is **freeing up soon**, and **shadow resources** (people logging time on projects with no formal allocation — uncosted effort).
- **Decision enabled:** spot reallocation opportunities directly, without relying on manager knowledge.

---

## 4. The "Operating System" Loop

WDOS is a closed loop, not a set of disconnected reports:

```
Observe  →  Recommend  →  Simulate  →  Approve  →  Track  →  Audit  →  Learn
(validated   (evidence-    (what-if     (manager   (audit   (health   (acceptance
 data)        based rank)   preview)     confirm)   log)     score)    rate feeds
                                                                       back in)
```

Every confirmed decision is written to an audit log; the system learns which recommendations get accepted and feeds that back as a (small, 5%) history signal.

---

## 5. Foundation: the Trust Engine

Nothing is trusted until it is validated. Eight raw sources (employees, projects, allocations, timesheets, skills, competencies, pipeline, weekly status) pass through a **validation layer** that detects missing keys, duplicates, impossible FTE, corrupt dates, and broken joins — then writes clean, typed data to fast columnar storage. Key business rules are encoded here, e.g.:

- **Filter out "BAU Activity"** allocations (~92% of rows are overhead codes; without this, utilisation reads as 2,600%).
- **SOW-signed is a hard constraint** — we separate **confirmed** demand from speculative pipeline.
- **Sentinel end-dates** (open-ended managed services) are excluded from the release calendar.

---

## 6. Honest Data Gaps (and our proposed fixes)

| Gap | Reality | How we handle it | Production fix |
|-----|---------|------------------|----------------|
| `timesheet.is_billable` | 100% empty in source | Billability uses a structural proxy (BAU = overhead, non-BAU = billable) + **shadow-resource detection** | Make the billable flag mandatory at submission; back-fill from SOW lines |
| Pipeline practice-area (COE) tags | Sparse on many demands | Capacity Check falls back to the total pool and **flags the uncategorised portion** | Mandatory COE on every pipeline request |
| Role-mix templates | Only D&D Tactical Build is defined | Forecast uses historical allocation patterns | Derive & confirm templates per project type with delivery leads |

We surface these gaps **inside the product**, not just in documentation.

---

## 7. Why This Wins

- **Complete coverage** — all five deliverables, each as a decision tool, not a chart.
- **Defensible** — every recommendation is explainable to a partner.
- **Trustworthy** — deterministic maths; the AI only translates, never decides.
- **Honest** — data gaps are flagged with fixes, exactly as the brief asks.
- **Usable** — plain business language, no jargon, one-click navigation.

---

## 8. Scope & Limitations (full transparency)

- The "headcount by **role**" decomposition for new projects is currently expressed by FTE and practice area; full role-level decomposition is the natural next step once role-mix templates are confirmed.
- Forecast accuracy is bounded by pipeline data quality (COE tagging, start-date confirmation).
- The AI layer is optional — the entire deterministic system works with no API key; AI features degrade gracefully if absent.

---

## 9. What We're Asking the Team / Judges to Approve

1. The **ideology**: decision-support over dashboards; deterministic maths + explain-only AI.
2. The **scope**: addressing all five use cases, with the honest gap-flagging approach.
3. The **direction** for the final stretch: wiring confirmed role-mix templates into the forecast and Capacity Check for true role-level headcount answers.

*Prepared for review. Feedback welcome before we proceed to final polish.*
