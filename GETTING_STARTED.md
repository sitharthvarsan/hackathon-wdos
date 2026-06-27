# Getting Started — WDOS (Workforce Decision Operating System)

This guide takes you from a fresh clone to a running dashboard in under 5 minutes.
It is written for judges, evaluators, and anyone running this project for the first time.

---

## What you will have running at the end

| What | Where | Needs |
|------|-------|-------|
| Streamlit dashboard (8 pages) | http://localhost:8501 | Always |
| FastAPI + Swagger UI | http://localhost:8000/docs | Optional second terminal |
| 26 automated tests | Terminal output | Optional verification |

---

## Prerequisites

| Requirement | Minimum | Notes |
|------------|---------|-------|
| Python | **3.10 or later** | Tested on 3.10 – 3.14. Check with `python --version` |
| pip | Any recent | Comes with Python |
| RAM | 2 GB free | Trust Engine loads ~50 MB of source data on boot |
| Disk | 500 MB free | Dependencies + model weights if MiniLM enabled |
| Internet | Optional | Only needed to fetch AI explanations (OpenRouter / Groq) |

---

## Step 1 — Get the project

If you received a zip file, extract it and `cd` into the folder:

```
cd Hackathon
```

If you cloned from git:

```
git clone <repo-url>
cd Hackathon
```

---

## Step 2 — Create a virtual environment

**You should create a virtual environment.** It keeps these dependencies isolated from your system Python and prevents version conflicts.

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

> If you get a policy error on Windows, run this first:
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

You will see `(.venv)` at the start of your terminal prompt — that confirms the environment is active. Run every command below inside this environment.

---

## Step 3 — Install dependencies

```
pip install -r requirements.txt
```

This installs Streamlit, FastAPI, pandas, scikit-learn, OR-Tools, and the OpenAI SDK. It takes 1–3 minutes on first run.

Expected output (abbreviated):

```
Collecting streamlit==1.58.0
Collecting fastapi==0.138.0
Collecting pandas==3.0.3
Collecting scikit-learn==1.9.0
Collecting ortools==9.15.6755
...
Successfully installed streamlit-1.58.0 fastapi-0.138.0 pandas-3.0.3 ...
```

### Optional — semantic skill matching (Layer 3)

The skill matcher has three layers. Layers 1 and 2 (exact + TF-IDF) work with the base install. Layer 3 (MiniLM semantic embeddings) requires additional packages:

```
pip install sentence-transformers torch
```

If you skip this, the app starts fine and logs: `Layer 3 (MiniLM) disabled — Layer 1+2 active`.

---

## Step 4 — Set up API keys (optional but recommended)

The AI explanation and narrative features use OpenRouter (primary) with Groq as an automatic fallback. **The app runs fully without any API key** — scoring, recommendations, health scores, and all dashboards work. Only the AI text boxes show "AI unavailable" placeholders.

Copy the example file:

```
cp .env.example .env          # macOS / Linux
copy .env.example .env        # Windows
```

Open `.env` and fill in your keys:

```
OPENROUTER_API_KEY=sk-or-xxxxxxxxxxxx
GROQ_API_KEY=gsk_xxxxxxxxxxxx
```

- **OpenRouter key** — free tier works. Get one at https://openrouter.ai/keys
- **Groq key** — free tier works. Get one at https://console.groq.com/keys

You only need one. If both are present, OpenRouter is tried first and Groq is the automatic fallback on rate limits.

> The `.env` file is git-ignored and never committed. Do not paste keys anywhere else.

---

## Step 5 — Check that data files are present

The source data files must be in `data/source/`. Run:

```
python -c "
import os
files = os.listdir('data/source')
print(f'{len(files)} files found:')
for f in sorted(files): print(' ', f)
"
```

Expected output — you should see 8 files:

```
8 files found:
  01. 260624 employee_details.csv
  02. 260624 project_details.csv
  03. 260623_Project_Allocation_Details.csv
  04. 260624 timesheet_details_2026.csv.csv
  05. 260624 Skill_Data.xlsx
  06. 260623_Competency_Details.xlsx
  07. 260624 Pipeline_Details.xlsx
  09. 260624 Weekly_Status.csv
```

If any file is missing, the Trust Engine will raise a `FileNotFoundError` on boot with the exact filename.

---

## Step 6 — Run the dashboard

```
python -m streamlit run ui/app.py
```

> Always use `python -m streamlit` (not just `streamlit`) on Windows to avoid PATH issues.

The terminal will show the boot sequence (see "What to expect in the terminal" below), then Streamlit's own startup message:

```
  You can now view your Streamlit app in your browser.

  Local URL: http://localhost:8501
  Network URL: http://192.168.x.x:8501
```

Open http://localhost:8501 in your browser. The dashboard loads immediately — no page refresh needed.

---

## Step 7 — (Optional) Run the FastAPI server

Open a **second terminal**, activate the same virtual environment, and run:

```
python -m uvicorn api.routes:app --reload --port 8000
```

Then open http://localhost:8000/docs in your browser for the Swagger UI. You can call every endpoint interactively — no Postman or curl required.

---

## What to expect in the terminal

When the app boots, the Trust Engine processes all 8 data sources, then each intelligence layer initialises. Here is the real output from a boot on this dataset:

```
21:05:02  INFO   application.orchestrator — === WDOS BOOT START ===

21:05:02  INFO   core.trust.trust_engine — Trust Engine -- starting load and validate

21:05:02  INFO   core.trust.loaders — Loading employee file: 01. employee_details.csv
21:05:03  INFO   core.trust.loaders — Employee loaded: 1042 rows, 437 with grade_tier=-1
21:05:03  WARNING core.trust.trust_engine — [EMPLOYEE] HIGH: ['MISSING_JOB_NAME_ACTIVE', 'MISSING_DEPARTMENT_ACTIVE']
21:05:03  INFO   core.trust.trust_engine — [EMPLOYEE] 1042 rows | CRITICAL=0 HIGH=2 MEDIUM=1 INFO=2

21:05:03  INFO   core.trust.loaders — Loading project file: 02. project_details.csv
21:05:03  INFO   core.trust.loaders — Project loaded: 2052 rows | 34 BAU | 16 sentinel end dates
21:05:03  ERROR  core.trust.trust_engine — [PROJECT] CRITICAL: ['DUPLICATE_PROJECT_ID']
21:05:03  INFO   core.trust.trust_engine — [PROJECT] 2052 rows | CRITICAL=1 HIGH=0 MEDIUM=0 INFO=2

21:05:03  INFO   core.trust.loaders — Loading allocation file: 03. Project_Allocation_Details.csv
21:05:03  INFO   core.trust.loaders — Allocation active filter: 31969 raw -> 13764 active (is_allocation_active=1)
21:05:03  INFO   core.trust.loaders — Allocation BAU join: 12669 of 13764 active allocations are BAU Activity (92.0%)
21:05:03  INFO   core.trust.loaders — Allocation date filter: 13663 current of 13764 active
21:05:03  WARNING core.trust.trust_engine — [ALLOCATION] HIGH: ['BLANK_EMPLOYEE_ID']
21:05:03  INFO   core.trust.trust_engine — [ALLOCATION] 13764 rows | CRITICAL=0 HIGH=1 MEDIUM=0 INFO=1

21:05:03  INFO   core.trust.loaders — Loading timesheet file: 04. timesheet_details_2026.csv
21:05:04  INFO   core.trust.loaders — Timesheet loaded: 128526 rows
21:05:04  WARNING core.trust.trust_engine — [TIMESHEET] HIGH: ['BILLABLE_FLAG_ALL_NULL']
21:05:04  INFO   core.trust.trust_engine — [TIMESHEET] 128526 rows | CRITICAL=0 HIGH=1 MEDIUM=0 INFO=0

21:05:04  INFO   core.trust.loaders — Loading skill file: 05. Skill_Data.xlsx
21:05:08  INFO   core.trust.loaders — Skill loaded: 82211 rows, 286 employees, 281 unique subskills
21:05:08  INFO   core.trust.trust_engine — [SKILL] 82211 rows | CRITICAL=0 HIGH=0 MEDIUM=1 INFO=1

21:05:08  INFO   core.trust.loaders — Loading competency file: 06. Competency_Details.xlsx
21:05:08  INFO   core.trust.loaders — Loading pipeline file: 07. Pipeline_Details.xlsx
21:05:08  INFO   core.trust.loaders — Loading WSR file: 09. Weekly_Status.csv

21:05:25  INFO   core.trust.trust_engine — Trust Engine complete in 5.59s
21:05:25  INFO   core.trust.trust_engine — Quality: 1 CRITICAL | 5 HIGH across 8 datasets
21:05:25  INFO   core.trust.trust_engine —   Employees:       1042
21:05:25  INFO   core.trust.trust_engine —   Delivery dept:   640
21:05:25  INFO   core.trust.trust_engine —   Non-BAU current: 994 allocations
21:05:25  INFO   core.trust.trust_engine —   Engaged emps:    531
21:05:25  INFO   core.trust.trust_engine —   SOW confirmed:   7 demands

21:05:25  INFO   core.supply.supply_intelligence — Supply capacity computed: 1042 employees | 640 Delivery | 131 bench
21:05:25  INFO   core.demand.demand_intelligence — Demand catalog: 293 total | 13 CONFIRMED | 5 HIGH | 73 overdue
21:05:25  INFO   core.explainability.explainability_engine — RIS: 69.4/100 (MODERATE RISK) | h_cap=0.607 h_dem=0.875 h_del=0.872 h_pip=0.209

21:05:25  INFO   application.orchestrator — === WDOS BOOT COMPLETE in 5601ms | RIS=69.4 MODERATE RISK | bench=131/20.5% ===
```

### Reading the logs

| Log line | What it means |
|----------|---------------|
| `CRITICAL: ['DUPLICATE_PROJECT_ID']` | Known data quality issue — project IDs appear twice in source. WDOS de-dupes automatically; it does not crash. |
| `HIGH: ['BILLABLE_FLAG_ALL_NULL']` | `is_billable` column is 100% empty in the source data. WDOS uses a structural proxy (BAU vs non-BAU) and surfaces this gap in the UI. |
| `HIGH: ['MISSING_JOB_NAME_ACTIVE']` | Some active employees have no job title in source. Flagged for transparency. |
| `131 bench` | Employees in Delivery with 0 active non-BAU projects right now. |
| `RIS: 69.4/100 (MODERATE RISK)` | The current Resourcing Intelligence Score for this workforce snapshot. |
| `BOOT COMPLETE in 5601ms` | Total cold-start time. Subsequent page loads are fast — the engine is cached. |

> **WARNING and ERROR lines are expected** — they are data quality observations from the Trust Engine, not application errors. The app runs correctly despite them. All known issues are surfaced transparently in the UI.

---

## Engine health check (terminal only, no browser needed)

If you want to confirm the engine works before opening a browser, run:

```
python -m pytest tests/ -v --tb=short -q
```

Or boot the engine directly and print a live summary:

```python
# save as check.py and run: python check.py
import sys, logging
sys.path.insert(0, ".")
logging.disable(logging.CRITICAL)   # suppress boot logs for clean output

from application.orchestrator import WDOSApp
app = WDOSApp()
app.boot()

snap  = app._supply.get_snapshot()
ris   = app._explainability.compute_ris()
stats = app._demand.get_summary_stats()

print("=" * 50)
print(f"  RIS Score   : {ris.ris_score}/100  ({ris.label})")
print(f"  Bench       : {snap.bench_count} employees  ({round(snap.bench_rate*100,1)}%)")
print(f"  Confirmed   : {int(stats['confirmed'])} demands awaiting decisions")
print(f"  Total demand: {int(stats['total'])} pipeline items")
print("=" * 50)
```

Expected output:

```
==================================================
  RIS Score   : 69.4/100  (MODERATE RISK)
  Bench       : 131 employees  (20.5%)
  Confirmed   : 13 demands awaiting decisions
  Total demand: 293 pipeline items
==================================================
```

---

## Quick verification — run the tests

Before exploring the dashboard, you can verify the engine is working correctly:

```
python -m pytest tests/ -v
```

Expected output:

```
tests/test_business_assertions.py::TestBAUFilter::test_bau_allocation_count PASSED
tests/test_business_assertions.py::TestBAUFilter::test_non_bau_current_allocations PASSED
tests/test_business_assertions.py::TestBenchRate::test_bench_count PASSED
tests/test_business_assertions.py::TestBenchRate::test_bench_rate_within_expected_range PASSED
tests/test_business_assertions.py::TestConfirmedDemand::test_confirmed_demand_count PASSED
tests/test_business_assertions.py::TestSkillMatrix::test_assessed_employee_count PASSED
tests/test_business_assertions.py::TestGradeHardBlock::test_grade_blocked_candidate_never_returned PASSED
tests/test_business_assertions.py::TestRISScore::test_ris_in_expected_range PASSED
...
tests/test_advisor_boundary.py::TestNoWritePath::test_decision_engine_does_not_import_advisory_modules PASSED
tests/test_advisor_boundary.py::TestDeterminism::test_recording_an_override_does_not_change_scores PASSED

26 passed in 22s
```

All 26 tests must pass. If any fail, check that `data/source/` has all 8 files and the virtual environment is active.

---

## API quick demo (without a browser)

With the FastAPI server running (`python -m uvicorn api.routes:app --reload --port 8000`), try these from a second terminal:

**System health and RIS score:**

```
curl http://localhost:8000/health
```

```json
{
  "status": "healthy",
  "ris_score": 69.4,
  "ris_label": "MODERATE RISK",
  "bench_count": 131,
  "bench_rate_pct": 20.5,
  "confirmed_demands": 13
}
```

**Top candidate recommendations for a demand:**

```
curl "http://localhost:8000/demands/D001/recommend?top_k=3"
```

```json
[
  {
    "employee_id": "E0042",
    "composite_score": 0.812,
    "rank": 1,
    "confidence": "HIGH",
    "evidence": [
      {"factor": "skill",       "raw_score": 0.91, "weight": 0.35, "weighted_score": 0.319},
      {"factor": "coe_fit",     "raw_score": 1.00, "weight": 0.25, "weighted_score": 0.250},
      {"factor": "seniority",   "raw_score": 0.75, "weight": 0.20, "weighted_score": 0.150},
      {"factor": "availability","raw_score": 0.62, "weight": 0.15, "weighted_score": 0.093},
      {"factor": "history",     "raw_score": 0.50, "weight": 0.05, "weighted_score": 0.025}
    ]
  }
]
```

**Priority demand queue:**

```
curl http://localhost:8000/demands
```

**6-month capacity forecast:**

```
curl http://localhost:8000/forecast
```

> On Windows PowerShell, replace `curl` with `Invoke-RestMethod` or use the Swagger UI at http://localhost:8000/docs instead.

---

## Dashboard pages — where to look first

| Page | Sidebar label | What to try |
|------|--------------|-------------|
| **Home** | Home | Shows live RIS score, pending decisions count, revenue at risk |
| **Decision Hub** | Decision Hub | Type a demand ID (e.g. `D001`) → see ranked candidates with evidence bars → hit Simulate → Approve |
| **Executive Dashboard** | Executive Dashboard | See portfolio health, 6-month outlook, Strategic Advisor cost-of-delay and opportunity cost |
| **Project Health** | Project Health | Filter by RED/AMBER — shows overrunning projects and WSR root cause |
| **Allocation Report** | Allocation Report | Click any employee row → navigates to their Employee 360° profile |
| **Can We Take This On?** | Capacity Check | Select one or more pipeline demands → get a capacity verdict |
| **Employee 360°** | Employee 360° | Search an employee ID or arrive via Allocation Report row click |

---

## Troubleshooting

**`streamlit: command not found`**
Use `python -m streamlit run ui/app.py` — never rely on the bare command on Windows.

**`ModuleNotFoundError: No module named 'streamlit'`**
Your virtual environment is not active. Run `.venv\Scripts\Activate.ps1` (Windows) or `source .venv/bin/activate` (Mac/Linux) and try again.

**`FileNotFoundError: data/source/...`**
A source file is missing from `data/source/`. Verify all 8 files are present (Step 5 above).

**App loads but AI boxes say "AI unavailable"**
No API key is set. This is expected. All scoring, charts, and recommendations work without it. Add an OpenRouter or Groq key to `.env` to enable AI narration (Step 4 above).

**WARNING / ERROR lines in terminal on boot**
These are data quality observations, not crashes. See "Reading the logs" above. The app runs correctly.

**`sentence_transformers` import warning**
Layer 3 semantic skill matching is disabled. Install with `pip install sentence-transformers torch` or ignore — Layers 1 and 2 cover the majority of skill matches.

---

## Financial assumption — read before quoting any £ figure

The source dataset contains **no rate card**. Every monetary figure in the app (£12,750/week revenue at risk, £393,000/week opportunity cost) is derived from a single transparent placeholder: **£600/day blended day-rate**. This is documented in `config/settings.py` as `DAILY_BILLING_RATE_GBP` and is configurable without any code change:

```powershell
# Windows PowerShell
$env:WDOS_DAILY_BILLING_RATE = "850"
python -m streamlit run ui/app.py
```

```bash
# macOS / Linux
WDOS_DAILY_BILLING_RATE=850 python -m streamlit run ui/app.py
```

All monetary numbers scale linearly from this one constant.

---

## Full command reference

```
# Activate environment (do this first in every new terminal)
.venv\Scripts\Activate.ps1          # Windows
source .venv/bin/activate           # macOS / Linux

# Install (first time only)
pip install -r requirements.txt

# Run dashboard
python -m streamlit run ui/app.py

# Run API (second terminal, same environment)
python -m uvicorn api.routes:app --reload --port 8000

# Run all tests
python -m pytest tests/ -v

# Run only guard tests (proves AI cannot touch the maths)
python -m pytest tests/test_advisor_boundary.py -v

# Boot engine and print summary (no UI — see "Engine health check" section above)
```
