# Workforce Decision Operating System (WDOS)

**A decision-support system for evidence-driven resource management — not a dashboard.**

WDOS turns eight fragmented data sources (employee rosters, project allocations, skill matrices, pipeline CRM, timesheets, WSR health data) into a single decision loop. Every screen answers *what happened, why, what to do, what happens if you do it,* and *why you should trust it* — and the output of each use case enables a specific business decision.

It covers all five deliverables in the Problem Statement: a skill-and-competency Resource Recommendation Engine, a Project Health & Efficiency Monitor, a "Can We Take This On?" demand forecast, a 6-month pipeline outlook, and a live Current-State Allocation Report. An optional LLM layer (OpenRouter/Groq) explains and summarises in plain English but **never** ranks, scores, or decides — all mathematics is deterministic.

---

## WDOS is a platform, not a point tool

Underneath the resourcing app is a **domain-agnostic Decision Operating System** —
*resourcing is its first application.* Five reusable, contract-bound layers do the work:

1. **Trust Engine** — validate-first data trust (fragmented sources → clean, typed, rule-encoded).
2. **Decision Kernel** — deterministic multi-criteria scoring with hard constraints + evidence chains.
3. **Evidence & Explainability** — every score carries its reasons; no black boxes.
4. **Strategic Advisor** — *maths decides, language explains* — and a guard test proves the AI can never feed back into the maths.
5. **Decision Journal** — immutable audit + structured override governance, with no hidden learning loop.

Re-point *supply, demand, and constraints* and the same substrate serves procurement,
capital allocation, support routing, or account assignment. See
**[docs/WDOS_Decision_OS_Platform.md](docs/WDOS_Decision_OS_Platform.md)** for the full
platform thesis and **[docs/WDOS_Capabilities_OnePager.md](docs/WDOS_Capabilities_OnePager.md)**
for the one-page summary.

---

## Problem Statement Coverage

Every Problem Statement deliverable maps to a decision-oriented feature:

| # | Deliverable | Where in WDOS | Decision it enables |
|---|-------------|---------------|---------------------|
| **1a** | Resource Recommendation Engine | **Decision Hub** — 3-layer skill match, evidence chain, what-if simulator | Replace negotiation-based staffing with evidence; surface hire-vs-redeploy |
| **1b** | Project Health & Efficiency Monitor | **Project Health** — overrunning, ramp-down, WSR RAG root-cause | Intervene early; release hidden capacity before it becomes an escalation |
| **2a** | Demand Forecast (New Projects) | **Can We Take This On?** — required FTE vs available, shortfall by COE | Say yes/no to new work with data; quantify redeploy vs hire |
| **2b** | 6-Month Pipeline Outlook | **Executive Dashboard** — P25/P50/P75 supply-demand gap by COE | Proactive hiring/redeployment before capacity pressure hits |
| **3** | Current-State Allocation Report | **Allocation Report** — utilisation bands, upcoming availability, shadow resources | Spot reallocation opportunities without manager knowledge |

Data gaps are flagged explicitly, per the Problem Statement: e.g. `timesheet.is_billable` is 100% empty in source, so billability uses a structural proxy (BAU vs non-BAU) plus shadow-resource detection, with a proposed production fix surfaced in the UI.

---

## Architecture

### The OS Loop

WDOS is not a dashboard — it is an operating system loop. Every interaction completes one full cycle:

```mermaid
flowchart LR
    O["🔍 Observe\nTrust Engine\n8 validated datasets"] --> R["🎯 Recommend\nDecision Engine\n3-layer skill match"]
    R --> S["⚡ Simulate\nDecision Simulator\nwhat-if consequences"]
    S --> A["✅ Approve\nDecision Hub UI\nCONFIRM button"]
    A --> T["📝 Track\nDecision Memory\nSQLite audit log"]
    T --> AU["🔎 Audit\nExplainability Engine\nRIS score + fingerprint"]
    AU --> L["🧭 Govern\nDecision Journal\noverride taxonomy"]
    L -->|"informs humans & reporting — NOT the model (ADR-009)"| O
```

> **Note on the loop:** the Decision Journal records every decision and override for
> audit, governance, and reporting. It deliberately does **not** feed back into scoring —
> the engine's `history` factor is an inert placeholder, and `tests/test_advisor_boundary.py`
> proves the advisory layer has no write path into the deterministic engine. "Learning"
> here means *the organisation* learns from reports, not that the model self-trains.

### Component Architecture

```mermaid
graph TB
    subgraph Sources["Data Sources (read-only)"]
        E[employee_details.csv]
        P[project_details.csv]
        AL[allocation_details.csv]
        TS[timesheet_details.csv]
        SK[Skill_Data.xlsx]
        PL[Pipeline_Details.xlsx]
        WS[Weekly_Status.csv]
    end

    subgraph Trust["Trust Layer"]
        TL[Loaders\nnormalise + parse]
        TV[Validators\npure validation functions]
        TE[Trust Engine\norchestrator]
        PQ[(data/validated/\n*.parquet)]
        TL --> TV --> TE --> PQ
    end

    subgraph Intel["Intelligence Layer"]
        SI[SupplyIntelligence\nbench + capacity]
        DI[DemandIntelligence\n3-tier catalog]
        SK2[SkillIntelligence\nS-matrix + COE avg]
    end

    subgraph Decision["Decision Layer"]
        DE[DecisionEngine\nscoring weights\ngrade hard-block\nfragmentation penalty]
        DS[DecisionSimulator\npure what-if model]
        DM[DecisionMemory\nSQLite audit log]
    end

    subgraph Analytics["Analytics Layer"]
        EE[ExplainabilityEngine\nRIS score]
        FE[ForecastEngine\nP25/P50/P75 gaps]
        RI[RiskIntelligence\nBURNOUT / SPE / RESIGNATION]
        ILP[ILPOptimizer\nCP-SAT planning mode]
    end

    subgraph App["Application Layer"]
        OR[WDOSApp\nOrchestrator]
    end

    subgraph Presentation["Presentation Layer"]
        HUB[Decision Hub\nStreamlit]
        DASH[Executive Dashboard\nStreamlit]
        API[FastAPI\nREST / Swagger]
    end

    Sources --> Trust
    PQ --> Intel
    Intel --> Decision
    Decision --> Analytics
    Analytics --> App
    Intel --> App
    App --> Presentation
```

### Skill Matching — Three Layers

```mermaid
flowchart TD
    Q[required_skills from demand] --> L1{Layer 1\nExact match\nin S-matrix?}
    L1 -->|yes| SCORE_A[Track A score\nhigh confidence]
    L1 -->|no| L2{Layer 2\nTF-IDF char n-gram\nthreshold 0.40}
    L2 -->|match| SCORE_A
    L2 -->|no match| L3{Layer 3\nMiniLM semantic\nthreshold 0.60}
    L3 -->|match + 0.80 discount| SCORE_A
    L3 -->|no match| SCORE_B[Track B\nCOE average surrogate\nlow confidence — never 0]
    SCORE_A --> COMPOSITE[Composite score\nskill×0.35 + coe×0.25\ngrade×0.20 + avail×0.15\nhistory×0.05]
    SCORE_B --> COMPOSITE
```

---

## Data Handling

### Raw Data Files

Raw data files are **never committed to Git**. They are read-only at runtime.

| File | Size | Notes |
|------|------|-------|
| `01. employee_details.csv` | 62 KB | 665 employees, SCD2-like |
| `02. project_details.csv` | 351 KB | 2,039 unique projects |
| `03. Project_Allocation_Details.csv` | 3 MB | 13,764 active allocations (91.9% BAU) |
| `04. timesheet_details.csv` | 31 MB | Dates 100% corrupt — row order ≠ temporal |
| `05. Skill_Data.xlsx` | 2.7 MB | S-matrix: 286 employees × 281 subskills |
| `06. Competency_Details.xlsx` | 42 KB | COE-subskill mapping |
| `07. Pipeline_Details.xlsx` | 495 KB | 293 demands, 3-tier confidence |
| `09. Weekly_Status.csv` | 14 MB | 5 RAG status columns per project-week |

Raw data files are included in the repository at `data/source/`. No path configuration is required.

### Key Business Rules

| Rule | Value | Why |
|------|-------|-----|
| BAU Activity filter | `type_of_project != 'BAU Activity'` | 12,669/13,764 active allocations are overhead codes; without this, utilisation appears at 2,600% |
| Sentinel end dates | `{2030-12-31, 2030-09-30, 2035-12-31}` | Open-ended Managed Services — excluded from release calendar |
| Grade hard-block | `grade_tier < required_grade_min → score = 0` | Prevents junior staff appearing as candidates for senior roles |
| Track B minimum | COE average surrogate, never 0 | 756 employees without skill assessments remain visible |
| Date parsing | `dayfirst=True` | Source data uses DD-MM-YYYY format |

---

## Quick Start

### With pip

```bash
cd Hackathon

# Install dependencies
pip install -r requirements.txt

# (Optional) enable the AI layer
cp .env.example .env        # then add your OpenRouter key

# Run the app (Streamlit UI)
python -m streamlit run ui/app.py

# Run API in a separate terminal
python -m uvicorn api.routes:app --reload --port 8000
```

> On Windows, `streamlit`/`uvicorn` may not be on PATH — always use `python -m streamlit` / `python -m uvicorn`.

### With uv

```bash
cd Hackathon
uv sync

uv run streamlit run ui/app.py
uv run uvicorn api.routes:app --reload --port 8000
```

### Pages (sidebar)

| Page | Use Case | What it does |
|------|----------|--------------|
| Home | — | Decision-first landing: what needs deciding today |
| **Decision Hub** | 1a | Ranked candidates + evidence + what-if simulator |
| **Executive Dashboard** | 2b | RIS health, revenue-at-risk, 6-month forecast |
| **Project Health** | 1b | Overrunning / ramp-down / delivery-risk projects |
| **Allocation Report** | 3 | Utilisation, upcoming availability, shadow resources |
| **Can We Take This On?** | 2a | Capacity verdict for selected pipeline demands |
| **AI Copilot** | — | Plain-English Q&A over live workforce data |

| Service | URL |
|---------|-----|
| WDOS App (all pages) | http://localhost:8501 |
| API (Swagger) | http://localhost:8000/docs |

---

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `WDOS_LOG_LEVEL` | No | `INFO` | `DEBUG \| INFO \| WARNING \| ERROR` |
| `OPENROUTER_API_KEY` | No | — | Enables the AI layer (explanations, briefings, NL Q&A). Features degrade gracefully if absent. |
| `TRANSFORMERS_CACHE` | No | HuggingFace default | Model cache dir for MiniLM (Layer 3 semantic) |
| `WDOS_DAILY_BILLING_RATE` | No | `600` | Blended day-rate (GBP) behind **every** £ figure. See "Financial assumption" below. |

The AI layer calls OpenRouter (OpenAI-compatible) and automatically rotates across free models, falling through on rate limits — so it works on a zero-credit key. Raw data is at `data/source/` — no path configuration required. See [.env.example](.env.example).

### Financial assumption (read this before quoting any £ figure)

The source dataset contains **no rate card**, so every monetary figure WDOS shows —
cost-of-delay, weekly revenue at risk, idle-bench opportunity cost, Employee 360
opportunity value — derives from a **single transparent placeholder**: a blended
**£600/day** (£3,000/week at 100% FTE). It is *not* extracted from the data, and it
is the single source of truth in [config/settings.py](config/settings.py)
(`DAILY_BILLING_RATE_GBP`). Re-point WDOS to a firm's real blended rate with **no code
change**:

```powershell
$env:WDOS_DAILY_BILLING_RATE = "850"; streamlit run ui/app.py
```

All headline numbers (e.g. £12,750/wk at risk, £393k/wk opportunity cost) scale
linearly with this rate.

> **Persistence note:** the Decision Journal uses **SQLite** as a zero-config demo
> persistence layer. It is correct and durable for a single-writer demo; a production
> deployment swaps it for **PostgreSQL / Azure SQL** (the journal is accessed only
> through `core/memory/decision_memory.py`, so this is a connector change, not a
> rewrite).

---

## API Reference

The FastAPI server exposes the full platform with Swagger UI at `/docs`.

| Method | Endpoint | Description | UC |
|--------|----------|-------------|----|
| `GET` | `/health` | System health + RIS score | — |
| `GET` | `/ris` | RIS components (h_capacity, h_demand, h_delivery, h_pipeline) | — |
| `GET` | `/demands` | Priority-ordered action queue | — |
| `GET` | `/demands/{id}/recommend` | Ranked candidates for a demand | 1a |
| `POST` | `/demands/{id}/simulate` | What-if simulation | 1a |
| `POST` | `/decisions` | Record a decision | 1a |
| `GET` | `/decisions/{id}/timeline` | Decision history for a demand | 1a |
| `GET` | `/decisions/acceptance-rate` | Recommendation acceptance rate by COE | 1a |
| `GET` | `/project-health` | Overrunning / ramp-down / delivery-risk projects | 1b |
| `POST` | `/capacity-check` | "Can we take this on?" verdict for chosen demands | 2a |
| `GET` | `/forecast` | Supply-demand gap forecast | 2b |
| `GET` | `/allocation/report` | Current-state allocation report + billability gap | 3 |
| `GET` | `/allocation/shadow` | Shadow resources (time logged without allocation) | 3 |
| `GET` | `/risk` | Full risk assessment | — |
| `GET` | `/supply/snapshot` | Current workforce capacity snapshot | — |
| `GET` | `/data/fingerprint` | Data quality summary | — |

---

## Running Tests

```bash
# With uv
uv run pytest tests/test_business_assertions.py -v

# With pip
python -m pytest tests/test_business_assertions.py -v
```

All 21 tests covering 9 business assertions run in ~17 seconds.

| Test Class | Assertion |
|-----------|-----------|
| `TestBAUFilter` | 12,669/13,764 active allocations are BAU; 996 non-BAU current |
| `TestBenchRate` | 130 bench / 640 delivery = 20.3% bench rate |
| `TestConfirmedDemand` | 13 confirmed demands; CONFIRMED appears first in queue |
| `TestSkillMatrix` | 286 assessed employees; 7 COE rows in avg matrix |
| `TestGradeHardBlock` | Grade-blocked candidates never returned |
| `TestTrackConsistency` | Track B never returns 0; always LOW confidence |
| `TestWSRHealth` | 5 RAG columns present; NO_COLOR > GREEN > AMBER |
| `TestSentinelDates` | Managed Services employees never appear on bench |
| `TestRISScore` | RIS in [40, 80]; all components positive; weights sum to 1.0 |

---

## Repository Structure

```
Hackathon/
├── api/
│   └── routes.py              # FastAPI endpoints (Swagger at /docs)
├── application/
│   └── orchestrator.py        # WDOSApp — single entry point, DI container
├── config/
│   ├── settings.py            # All constants, auto-creates runtime dirs
│   └── logging_config.py
├── core/
│   ├── ports.py               # Domain dataclasses + Protocol interfaces
│   ├── exceptions.py
│   ├── trust/                 # Data validation + Parquet output
│   │   ├── loaders.py
│   │   ├── validators.py
│   │   └── trust_engine.py
│   ├── supply/                # Bench + capacity intelligence
│   ├── demand/                # 3-tier demand catalog
│   ├── skill/                 # S-matrix + TF-IDF + MiniLM three-layer matching
│   ├── decision/              # Multi-criteria scoring, grade hard-block (UC1a)
│   ├── simulation/            # Pure what-if model
│   ├── memory/                # SQLite decision audit log
│   ├── explainability/        # RIS score (h_capacity/demand/delivery/pipeline)
│   ├── forecasting/           # P25/P50/P75 gap scenarios (UC2b)
│   ├── risk/                  # BURNOUT / SPE / RESIGNATION / CONCENTRATION
│   ├── project_health/        # Overrunning / ramp-down / WSR root-cause (UC1b)
│   ├── allocation/            # Current-state report + shadow detection (UC3)
│   └── llm/                   # OpenRouter wrapper — explain/summarise only
├── optimisation/
│   └── ilp_optimizer.py       # OR-Tools CP-SAT + greedy fallback
├── ui/
│   ├── app.py                 # Streamlit home / entry point
│   ├── _wdos.py               # Shared @st.cache_resource + @st.cache_data wrappers
│   ├── _components.py         # Shared enterprise CSS + helpers
│   └── pages/
│       ├── 1_Decision_Hub.py        # UC1a: candidates + evidence + simulator
│       ├── 2_Executive_Dashboard.py # UC2b: RIS + forecast + revenue-at-risk
│       ├── 3_Project_Health.py      # UC1b: overrun / ramp-down / delivery risk
│       ├── 4_Allocation_Report.py   # UC3: utilisation + availability + shadow
│       ├── 5_Capacity_Check.py      # UC2a: "can we take this on?"
│       └── 6_AI_Copilot.py          # Plain-English Q&A over live data
├── tests/
│   └── test_business_assertions.py   # 21 tests, 9 business assertions
├── data/
│   ├── source/                # 8 raw data files (read-only input)
│   ├── validated/             # Parquet files from Trust Engine (git-ignored)
│   └── cache/                 # SQLite + logs (git-ignored)
├── docs/                      # Problem statement, process, slides, Q&A (reference)
├── requirements.txt           # Pinned dependencies
├── pyproject.toml             # uv / PEP 517 with optional extras
├── .env.example               # Environment variable documentation
└── .gitignore
```

---

## RIS Score

The Resourcing Intelligence Score (0–100) is a composite health indicator:

```
RIS = 100 × (0.30 × h_capacity + 0.30 × h_demand + 0.25 × h_delivery + 0.15 × h_pipeline)
```

| Component | Weight | Measures |
|-----------|--------|---------|
| `h_capacity` | 30% | Bench rate health (target 10–20%) + over-allocation penalty |
| `h_demand` | 30% | Confirmed demand FTE vs bench capacity + urgency pressure |
| `h_delivery` | 25% | WSR project health across scope/schedule/quality/csat/team |
| `h_pipeline` | 15% | Pipeline diversity, data completeness, confirmation rate |

| Score | Label |
|-------|-------|
| ≥ 90 | EXCELLENT |
| ≥ 75 | HEALTHY |
| ≥ 60 | MODERATE RISK |
| ≥ 45 | HIGH RISK |
| < 45 | CRITICAL |

Current value on this dataset: **69.6 / 100 (MODERATE RISK)**. Weakest component: Pipeline (h_pipeline = 0.21 — most demands lack COE categorisation).

---

## License

Proprietary. Internal use only.
