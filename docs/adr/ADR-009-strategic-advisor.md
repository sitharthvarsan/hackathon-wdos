# ADR-009 — Parallel Strategic Advisor Layer

**Status:** Accepted (implemented) · **Date:** 2026-06-26
**Decision class:** Reversible — the advisory layer is parallel, read-only, and removable.
**Supersedes/Relates to:** the "maths decides, language explains" principle established across WDOS.

---

## 1. Executive Summary

We introduce a **Strategic Advisor** as the formal name and contract for WDOS's
parallel, read-only AI layer. It interprets deterministic outputs, captures
override governance, and generates portfolio-level business intelligence. It
**never** writes back into the Trust Engine, Decision Engine, optimisation, or
scoring. ~70% of it already existed (LLM explainer, Decision Journal,
explainability); this ADR completes it with **Business Exception governance**,
**Candidate Compare**, and a **deterministic Portfolio Analytics** module that
the AI narrates.

The one element of the original proposal that was **rejected as worded** was an
Enterprise Policy layer that "influences explanations but not optimisation" —
a governance anti-pattern that relocates bias from the auditable optimiser into
unauditable narrative. Policy is deferred to Phase 2 as auditable constraints.

---

## 2. Decision

| Item | Decision |
|---|---|
| Business Exception (structured override taxonomy) | **Implemented** (MVP) |
| Candidate Compare (narrate deterministic evidence) | **Implemented** (MVP) |
| Decision Journal enhancements (governance fields) | **Implemented** (MVP) |
| Portfolio Analytics + AI narration ("Decision Strategist") | **Implemented** (MVP) |
| Guard test: no write path into the engine | **Implemented** (MVP) |
| Enterprise Policy engine | **Deferred to Phase 2** (as auditable constraints) |
| User Preferences layer | **Deferred to Phase 2** (UI-only store) |
| Dynamic learning / adaptive memory / preference-based ranking | **Rejected** |
| Policy that shapes narrative but not optimisation | **Rejected** |

---

## 3. Context

The deterministic pipeline (Trust → Decision → Explainability → Hub → APIs →
Audit) is complete and authoritative. The Decision Engine must remain
deterministic, explainable, reproducible, and unbiased by any AI component.

Verified at review time:
- `core/llm/llm_engine.py` is already read-only (explains/summarises only).
- `core/memory/decision_memory.py` is already an immutable Decision Journal with
  override capture and acceptance-rate reporting.
- `core/decision/decision_engine.py`'s `history` factor is an **inert `0.5`
  placeholder** — there is **no feedback loop** today.

So this is consolidation + completion, not a new parallel engine.

---

## 4. Architecture

```
Enterprise Data → Trust Engine → Decision Engine → Explainability → Decision Hub → APIs → Audit
                                      │ (deterministic, authoritative)
                                      ▼  reads only
              ┌───────────────────────────────────────────────────────────┐
              │              STRATEGIC ADVISOR (parallel, read-only)        │
              │  reads:  decision outputs · evidence · risk · forecast ·    │
              │          portfolio · decision journal · user questions      │
              │  writes: executive narrative · comparisons · override       │
              │          governance records · strategic observations        │
              │  NEVER writes → Trust/Decision/Forecast/Optimisation/Scoring│
              └───────────────────────────────────────────────────────────┘
```

**Dependency rule:** one-way only. Enforced by `tests/test_advisor_boundary.py`.

---

## 5. What was built

### 5.1 Business Exception (governance)
`core/memory/decision_memory.py`
- New taxonomy `BUSINESS_REASONS` (CLIENT_CONTINUITY, CRITICAL_DELIVERY,
  MANAGER_JUDGEMENT, RESOURCE_UNAVAILABLE, COMMERCIAL_DECISION, SKILL_SPECIALISM,
  OTHER) and `DECISION_TYPES` (ACCEPT, EXCEPTION).
- `record_decision(...)` now captures `decision_type` + `business_reason`;
  `get_override_breakdown()` reports overrides by reason.
- Backward-compatible SQLite migration (ALTER TABLE for existing DBs).
- **Never** feeds scoring — governance/reporting only.

UI: Decision Hub approve panel requires a structured reason when the chosen
candidate ≠ the top recommendation.

### 5.2 Candidate Compare
`core/llm/llm_engine.compare_candidates()` + `orchestrator.compare_candidates()`
- Narrates the **already-computed** evidence chains of two candidates. The LLM is
  explicitly instructed never to recompute scores; deterministic fallback if the
  LLM is unavailable.
- UI: a "Compare" action on each alternative candidate in the Decision Hub.

### 5.3 Portfolio Analytics — the "Decision Strategist" (deterministic)
`core/strategy/portfolio_analytics.py`
- **All numbers deterministic**, composed from existing engine outputs:
  - Cost of delay / revenue at risk (from `cost_of_indecision`).
  - **Opportunity cost = idle-bench revenue** (FTE on the bench × rate) — the
    supply-side flip of cost-of-delay. (We rejected an aggregate-pool
    "unfulfillable" definition because it was structurally ~£0 and misleading.)
  - Capacity outlook (from the Forecast Engine; unknown COEs filtered).
  - 6-month hiring gap (from forecast shortages).
  - Demand pressure by practice/client; concentration risk (from Risk Engine).
- `core/llm/llm_engine.narrate_portfolio()` turns the pre-computed facts into an
  executive narrative — **numbers in, prose out**. Hard figures are rendered in
  the UI deterministically; the AI only writes the connective sentences.

UI: "Strategic Advisor — Business Consequences" section on the Executive
Dashboard.

### 5.4 Guard test (the invariant, enforced)
`tests/test_advisor_boundary.py` (5 tests, all passing):
- Decision Engine imports **no** advisory module (`core.llm`, `core.memory`,
  `core.strategy`, `core.explainability`, `openai`).
- DecisionEngine constructor accepts no memory/advisor/llm dependency.
- `history` evidence factor stays inert (`raw_score == 0.5`).
- Recommendations are reproducible across identical calls.
- **Recording an override does not change subsequent recommendations.**

---

## 6. Responsible AI Review

- Core invariant preserved and now **machine-enforced**: maths decides, language
  explains. The advisor cannot bias the engine — proven by test, not asserted.
- Portfolio figures are deterministic; the LLM is structurally prevented from
  producing business numbers (it receives pre-computed facts and is instructed to
  quote, not compute). The biggest hallucination surface (executive numbers) is
  therefore closed.
- Override capture turns shadow decisions into governable, reportable data
  without any learning loop.

---

## 7. Trade-offs & Risks

| Risk | Mitigation |
|---|---|
| Scope creep (policy/preferences) | Deferred to Phase 2 |
| Narrative bias via policy | Rejected; policy must be auditable constraints |
| Silent feedback regression (journal → history) | Guard test `AB-02`/`AB-03` |
| LLM overreach (computing not explaining) | Pre-computed facts + prompt contract + deterministic fallback |
| Perception of AI theatre | Positioned as consolidation; numbers are math |

---

## 8. Phase 2 (not in this ADR's implementation)

- **Enterprise Policy** as explicit, auditable **soft constraints inside the
  deterministic engine** (with change history + RBAC) — never as narrative nudges.
- **User Preferences** in a UI-only store the core never imports.

---

## 9. Judge & Production View

- Judge story: "We don't just explain decisions — we show their business
  consequences, and we can prove the AI never touches the maths."
- Production: the Phase-2 framing (policy as auditable constraints) is also the
  correct enterprise product framing, not merely a hackathon concession.

---

## 10. Final Recommendation

**Accept the principle; formalise, don't rebuild.** Ship Business Exception +
Compare + Portfolio Analytics (AI-narrated) + the guard test. Defer Policy and
Preferences. Keep the Decision Engine byte-for-byte unchanged — verified by
`tests/test_advisor_boundary.py`.
