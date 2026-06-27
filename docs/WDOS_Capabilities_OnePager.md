# WDOS — Capabilities at a Glance

### A Decision Operating System. Workforce resourcing is its first application.

---

**The problem.** Flat revenue despite high delivery, because staffing is decided on
relationships and job titles — not evidence. People are matched on grade, not skills;
silent over-allocation and project extensions hide true availability; there is no
forward view of capacity vs pipeline.

**The shift.** WDOS replaces dashboards-that-describe with a **decision loop that
recommends, simulates, approves, and audits** — and extracts the reusable decision
machinery into a platform.

---

## What it does (all five Problem-Statement deliverables)

| Capability | Decision it enables |
|---|---|
| **Resource Recommendation** — 3-layer skill match + evidence + what-if | Staff on verified skills, not negotiation; surface hire-vs-redeploy |
| **Project Health Monitor** — overrun / ramp-down / WSR risk | Intervene early; release hidden capacity before escalation |
| **Capacity Check** — required vs available FTE | Say yes/no to new work with data |
| **6-Month Outlook** — P25/P50/P75 supply-demand gap | Hire and redeploy before pressure hits |
| **Allocation Report** — utilisation, availability, shadow resources | Rebalance without relying on manager memory |
| **Employee 360°** — one-screen profile to staffing decision | Decide about a person without leaving the page |
| **Strategic Advisor** — portfolio cost-of-delay & opportunity cost | See the business consequences, not just the recommendation |

---

## What makes it different (beyond the obvious)

1. **Decision-first, not report-first** — every screen ends in a defensible action.
2. **Maths decides, language explains** — all scoring/forecasting/optimisation is
   deterministic and reproducible; the LLM only narrates pre-computed numbers and
   **cannot feed back into the maths — proven by an automated guard test.**
3. **Honest about data gaps** — e.g. `is_billable` is empty in source, so billability
   uses a transparent structural proxy with the fix surfaced in-product.
4. **Governance built in** — every override is captured with a structured business
   reason; immutable audit; no hidden learning loop.
5. **A platform, not a point tool** — Trust Engine, Decision Kernel, Evidence,
   Advisor boundary, and Audit are domain-agnostic and reusable for procurement,
   capital allocation, support routing, and more.

---

## The numbers it surfaces (live, deterministic)

- **£12,750/week** revenue at risk from unstaffed confirmed demand (≈ £663k/yr)
- **£393,000/week** opportunity cost of idle bench capacity
- *Idle supply and unstaffed demand at the same time — the matching problem WDOS closes.*

---

## Architecture in one line

**Enterprise data → Trust Engine → Decision Engine → Explainability → Decision Hub →
APIs → Audit**, with a **parallel, read-only Strategic Advisor** that explains but never
decides.

---

## The four tests, answered

| Reusable | Reproducible | Scalable | Beyond the obvious |
|---|---|---|---|
| Domain-agnostic platform layers behind `core/ports.py` contracts | Deterministic core — identical inputs, identical outputs (tested) | Stateless core behind a FastAPI layer; columnar storage | Decision machinery extracted into a reusable OS; Responsible-AI proven by test, not slogan |

> **WDOS doesn't just answer the brief — it turns "right people on the right projects"
> into a reusable operating system for evidence-based decisions.**
