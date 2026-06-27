# WDOS as a Platform — the Decision Operating System

### Beyond the problem statement: a reusable substrate for evidence-based decisions

---

## The thesis

The hackathon asked for a resourcing tool. We built one — but underneath it we built
something more reusable: a **Decision Operating System**. Resourcing is the *first
application* running on a domain-agnostic decision substrate.

> **The insight:** almost every operational decision in a services business has the
> same shape — *match scarce, skilled supply to time-bound, valuable demand, under
> hard constraints, with evidence you can defend and an audit you can trust.*
> Resourcing is one instance. So are procurement, capital allocation, support
> routing, and account assignment. WDOS separates the **reusable decision machinery**
> from the **domain it happens to serve**.

This is what makes the work *lasting*: the resourcing app could be replaced tomorrow,
and the platform underneath would still be valuable.

---

## Two layers: Platform vs Application

```
┌──────────────────────────────────────────────────────────────────┐
│  APPLICATION  (domain-specific — "Workforce Resourcing")           │
│  supply=employees · demand=pipeline · constraints=grade/SOW/BAU    │
│  pages: Decision Hub · Project Health · Allocation · Employee 360  │
├──────────────────────────────────────────────────────────────────┤
│  PLATFORM  (domain-agnostic — the "Decision OS")                   │
│  1. Trust Engine        validate-first data trust                  │
│  2. Decision Kernel     multi-criteria scoring + hard constraints  │
│  3. Evidence & Explain  every score carries its reasons            │
│  4. Strategic Advisor   deterministic decision + explain-only AI   │
│  5. Decision Journal     immutable audit + override governance     │
└──────────────────────────────────────────────────────────────────┘
```

The boundary is real and enforced in code (`core/ports.py` contracts;
`tests/test_advisor_boundary.py` proves the AI layer cannot write into the maths).

---

## The five reusable platform capabilities

Each already exists in the repo, each is domain-agnostic, and each is reusable on its own.

### 1. Trust Engine — *validate-first data trust*
`core/trust/`
Raw, messy sources → a validation layer that detects missing keys, duplicates,
impossible values, corrupt dates, broken joins → clean, typed columnar storage with
business rules encoded once. **The pattern is domain-agnostic**: any organisation
drowning in fragmented spreadsheets needs a trust layer before it can decide anything.
*(Today the connectors are schema-specific; the productization step is config-driven
schema mapping — see "Path to multi-tenant" below.)*

### 2. Decision Kernel — *defensible multi-criteria scoring*
`core/decision/decision_engine.py`
A weighted, deterministic scoring function with **hard constraints** (e.g. grade
block) and a full **evidence chain** per result. Swap the factors and weights and the
same kernel ranks suppliers, projects, agents, or territories. Deterministic and
reproducible by construction.

### 3. Evidence & Explainability — *no black boxes*
`core/explainability/`
Every decision carries *why*: factor-by-factor evidence, a composite health score
(RIS), and a data fingerprint. Reusable wherever a human must defend a machine's
recommendation to a stakeholder.

### 4. Strategic Advisor — *deterministic decision + explain-only AI (the novel IP)*
`core/llm/` + `core/strategy/` + `tests/test_advisor_boundary.py`
The most transferable idea in the whole project: **the maths decides; the language
model only explains and narrates pre-computed numbers — and a guard test proves it can
never feed back into the maths.** This is a reusable *Responsible-AI pattern* for any
regulated or high-stakes decision domain, not a resourcing feature.

### 5. Decision Journal — *audit + override governance*
`core/memory/decision_memory.py`
Immutable record of every recommendation, the human's final call, and a **structured
business-exception taxonomy** for overrides. Turns shadow decisions into governable,
reportable intelligence — with **no learning loop** (overrides never bias future
scoring). Reusable as a governance spine for any decision system.

---

## How the same platform serves other domains

The application layer is thin. Re-point supply, demand, and constraints and the
substrate is unchanged:

| Domain | Supply | Demand | Constraints | Unchanged platform |
|---|---|---|---|---|
| **Resourcing** (today) | employees + skills | pipeline projects | grade, SOW, BAU | all 5 layers |
| Procurement | suppliers + capabilities | purchase requirements | budget, compliance | all 5 layers |
| Capital allocation | budget pools | candidate initiatives | risk, mandate | all 5 layers |
| Support routing | agents + skills | tickets | SLA, language | all 5 layers |
| Account assignment | reps + expertise | accounts | territory, seniority | all 5 layers |

Same Trust Engine, same Decision Kernel, same Advisor boundary, same audit — only the
factors, weights, and connectors change.

---

## Why this satisfies the four tests

- **Reusable** — the platform layers are domain-agnostic and contract-bound; the
  resourcing specifics live in a thin application layer.
- **Reproducible** — deterministic core (proven by `test_advisor_boundary.py`:
  identical inputs → identical outputs); one boot path.
- **Scalable** — stateless deterministic core behind an API (`api/routes.py`);
  columnar parquet store; the UI is presentation only, not the scale path.
- **Beyond the obvious** — we didn't just answer the brief; we extracted the *decision
  machinery* into a reusable OS, and we made Responsible-AI a *provable property*, not
  a slogan.

---

## Path to multi-tenant reuse (the honest next step)

Today's one gap to "any firm, zero code change" is that the Trust Engine connectors are
schema-specific. The productization step is a **config-driven schema map** (a YAML that
names each source's columns), after which a new organisation onboards by editing config,
not code. The architecture already isolates this: only `core/trust/loaders.py` is
schema-aware; everything above it speaks the validated, typed contract.

---

## One-line positioning

> **WDOS is a Decision Operating System. Workforce resourcing is its first application —
> built on a reusable trust-decide-explain-govern substrate, with a Responsible-AI
> boundary that is proven by test, not promised in a slide.**
