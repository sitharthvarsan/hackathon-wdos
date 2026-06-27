"""
Central configuration for the Workforce Decision Operating System.

All constants, file paths, business rules, scoring weights, and mappings
live here. No hardcoded values anywhere else in the codebase.
"""
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Final


# ---------------------------------------------------------------------------
# Repository root  (Hackathon/)
# config/settings.py is at <root>/config/settings.py
# so parent.parent == repository root
# ---------------------------------------------------------------------------

ROOT_DIR: Final[Path] = Path(__file__).parent.parent
DATA_DIR: Final[Path] = ROOT_DIR / "data"

# Raw source data lives inside the repo at data/source/
EXTERNAL_DIR: Final[Path] = DATA_DIR / "source"

# Runtime-generated directories (git-ignored)
VALIDATED_DIR: Final[Path] = DATA_DIR / "validated"
REPORTS_DIR: Final[Path] = DATA_DIR / "validated" / "reports"
CACHE_DIR: Final[Path] = DATA_DIR / "cache"
LOG_DIR: Final[Path] = DATA_DIR / "cache" / "logs"

# SQLite audit log
MEMORY_DB_PATH: Final[Path] = CACHE_DIR / "decision_memory.db"

# Ensure runtime directories exist on import
for _d in (VALIDATED_DIR, REPORTS_DIR, CACHE_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Financial assumptions  (single source of truth for every £ figure in WDOS)
#
# IMPORTANT: the source dataset contains NO rate card. £600/day is a transparent
# placeholder blended day-rate, not a figure derived from the data. Every
# revenue/cost number in the product (cost-of-delay, opportunity cost, weekly
# revenue at risk, Employee 360 opportunity value) is derived from these three
# constants — so a firm can re-point WDOS to its own blended rate without
# touching code, e.g.:
#
#     $env:WDOS_DAILY_BILLING_RATE = "850"; streamlit run ui/app.py
#
# The assumption is also surfaced in-product so it is never silently trusted.
# ---------------------------------------------------------------------------

DAILY_BILLING_RATE_GBP: Final[float] = float(os.getenv("WDOS_DAILY_BILLING_RATE", "600"))
WORKING_DAYS_PER_WEEK: Final[int] = 5
WEEKS_PER_YEAR: Final[int] = 52
# Revenue one full-time-equivalent (100% FTE) generates per week at the rate above.
WEEKLY_RATE_PER_FTE_GBP: Final[float] = DAILY_BILLING_RATE_GBP * WORKING_DAYS_PER_WEEK


# ---------------------------------------------------------------------------
# Raw source file registry
# ---------------------------------------------------------------------------

RAW_FILES: Final[dict[str, Path]] = {
    "employee":    EXTERNAL_DIR / "01. 260624 employee_details.csv",
    "project":     EXTERNAL_DIR / "02. 260624 project_details.csv",
    "allocation":  EXTERNAL_DIR / "03. 260623_Project_Allocation_Details.csv",
    "timesheet":   EXTERNAL_DIR / "04. 260624 timesheet_details_2026.csv.csv",
    "skill":       EXTERNAL_DIR / "05. 260624 Skill_Data.xlsx",
    "competency":  EXTERNAL_DIR / "06. 260623_Competency_Details.xlsx",
    "pipeline":    EXTERNAL_DIR / "07. 260624_Pipeline_Details.xlsx",
    "wsr":         EXTERNAL_DIR / "09. 260624_Project_Weekly_Status_Details.csv.csv",
}

# Validated Parquet paths produced by the Trust Engine
VALIDATED_FILES: Final[dict[str, Path]] = {
    name: VALIDATED_DIR / f"{name}.parquet"
    for name in RAW_FILES
}


# ---------------------------------------------------------------------------
# Critical business rules
# ---------------------------------------------------------------------------

BAU_PROJECT_TYPE: Final[str] = "BAU Activity"

# These end-dates are placeholders for open-ended Managed Services contracts.
# They must NOT be used as real end dates in supply/release calculations.
SENTINEL_END_DATES: Final[frozenset[str]] = frozenset({
    "2030-12-31", "2030-09-30", "2035-12-31",
})

# Delivery department name as stored in employee_details
DELIVERY_DEPARTMENT: Final[str] = "Delivery"

# WSR: project_id uses hyphen (CLIENT_NNN-NNN); project table uses underscore.
# The Trust Engine normalises WSR project_ids to underscore format on load.
WSR_PID_FIX: Final[bool] = True

# Timesheet date column is 100 % corrupt (Excel MM:SS export artefact).
# Mark as known-corrupt and exclude from any temporal analysis.
TIMESHEET_DATE_CORRUPT: Final[bool] = True


# ---------------------------------------------------------------------------
# COE canonical mapping
# Raw data contains 15+ spelling variants; all collapse to 7 canonical names.
# ---------------------------------------------------------------------------

COE_CANONICAL: Final[dict[str, str]] = {
    # Data Engineering
    "Data Engineering":       "Data Engineering",
    "Data Engg":              "Data Engineering",
    "DE":                     "Data Engineering",
    # Data Science
    "Data Science":           "Data Science",
    "Data Science & AI":      "Data Science",
    "DS":                     "Data Science",
    # Full Stack
    "Full Stack":             "Full Stack",
    # Techops & Automation
    "Techops & Automation":   "Techops & Automation",
    "Techops & automation":   "Techops & Automation",
    "TechOps":                "Techops & Automation",
    # Power BI & Consulting (analytics/BI)
    "Power BI & Consulting":  "Power BI & Consulting",
    "Data Analytics":         "Power BI & Consulting",
    "DA":                     "Power BI & Consulting",
    # Consulting
    "Consulting":             "Consulting",
    "consulting":             "Consulting",
    "Solution Consulting":    "Consulting",
    "SC":                     "Consulting",
    "GTM":                    "Consulting",
    # Solution Engineering
    "Solution Engineering":   "Solution Engineering",
    "Solution Engg":          "Solution Engineering",
    "SE":                     "Solution Engineering",
    # Technical Solution Architecture
    "Technical Solution Architecture":  "Technical Solution Architecture",
    "Tech Solution Architecture":       "Technical Solution Architecture",
    "TSA":                              "Technical Solution Architecture",
}

ALL_COES: Final[tuple[str, ...]] = (
    "Data Engineering",
    "Data Science",
    "Full Stack",
    "Techops & Automation",
    "Power BI & Consulting",
    "Consulting",
    "Solution Engineering",
    "Technical Solution Architecture",
)


# ---------------------------------------------------------------------------
# Job name → integer grade tier
# Used for grade-matching in the Decision Engine.
# ---------------------------------------------------------------------------

JOB_GRADE_TIER: Final[dict[str, int]] = {
    "Intern":                          0,
    "Trainee Software Engineer":        0,
    "Software Engineer":                1,
    "Solutions Enabler":                1,
    "Senior Software Engineer":         2,
    "Associate Consultant":             2,
    "Senior Associate Consultant":      2,
    "Consultant":                       3,
    "Solutions Consultant":             3,
    "Senior Consultant":                4,
    "Senior Solutions Consultant":      4,
    "Manager":                          5,
    "Principal":                        6,
    "Principal Technology Architect":   6,
    "Technology Solutions Architect":   6,
    "Technical Solutions Architect":    6,
    "Principal Data Scientist":         6,
    "Principal Consultant":             6,
    "Principal Architect":              6,
    "Associate Partner":                7,
    "Partner":                          8,
    "Leadership":                       8,
}


# ---------------------------------------------------------------------------
# Pipeline: demand confidence tiers and probability priors
# These are BUSINESS PRIORS — not calibrated win rates.
# Every output that uses these must label them as such.
# ---------------------------------------------------------------------------

DEMAND_PROBABILITY_PRIOR: Final[dict[str, float]] = {
    # Values confirmed from actual pipeline data (deal_stage_hubspot column)
    "SOW Confirmed":          0.95,   # sow_signed="Yes" — legal commitment
    "Signed":                 0.95,   # Same as SOW Confirmed
    "Deal Won":               0.80,
    "SOW Pending Signature":  0.75,
    "SOW with Customer":      0.70,
    "Propose & Negotiate":    0.65,
    "Build the Proposition":  0.55,
    "Build the proposition":  0.55,   # Case variant seen in data
    "Make it Real":           0.50,
    "Scoping Approval":       0.50,
    "Opportunity Inception":  0.30,
    "Replacement":            0.40,
    "Unknown":                0.50,
}

# Pipeline role abbreviation → grade tier
PIPELINE_ROLE_GRADE: Final[dict[str, int]] = {
    "P":   6,   # Principal
    "M":   5,   # Manager
    "SC":  4,   # Senior Consultant
    "C":   3,   # Consultant
    "SA":  2,   # Senior Analyst
    "A":   1,   # Analyst
    "T":   0,   # Trainee
    "SSE": 2,   # Senior Software Engineer
    "TSA": 6,   # Technical Solutions Architect
}


# ---------------------------------------------------------------------------
# Decision Engine scoring weights
# Must sum to 1.0.
# ---------------------------------------------------------------------------

SCORING_WEIGHTS: Final[dict[str, float]] = {
    "skill_match":  0.35,
    "coe_match":    0.25,
    "grade_match":  0.20,
    "availability": 0.15,
    "history":      0.05,
}

assert abs(sum(SCORING_WEIGHTS.values()) - 1.0) < 1e-9, "Scoring weights must sum to 1.0"


# ---------------------------------------------------------------------------
# Fragmentation and at-risk penalties
# ---------------------------------------------------------------------------

FRAGMENTATION_BASE_PROJECTS: Final[int] = 2
FRAGMENTATION_PENALTY_PER_PROJECT: Final[float] = 0.10
FRAGMENTATION_MIN: Final[float] = 0.50
AT_RISK_PENALTY: Final[float] = 0.85          # Employee on CRITICAL_RED project


# ---------------------------------------------------------------------------
# Hire threshold by grade tier band (configurable per COE in future)
# ---------------------------------------------------------------------------

HIRE_THRESHOLD: Final[dict[str, float]] = {
    "0-1": 0.70,
    "2-4": 0.60,
    "5+":  0.45,
}


# ---------------------------------------------------------------------------
# RIS (Resourcing Intelligence Score) component weights
# Must sum to 1.0.
# ---------------------------------------------------------------------------

RIS_WEIGHTS: Final[dict[str, float]] = {
    "capacity":  0.30,
    "demand":    0.30,
    "delivery":  0.25,
    "pipeline":  0.15,
}

assert abs(sum(RIS_WEIGHTS.values()) - 1.0) < 1e-9, "RIS weights must sum to 1.0"

RIS_LABELS: Final[list[tuple[float, str]]] = [
    (90.0, "EXCELLENT"),
    (75.0, "HEALTHY"),
    (60.0, "MODERATE RISK"),
    (45.0, "HIGH RISK"),
    (0.0,  "CRITICAL"),
]


# ---------------------------------------------------------------------------
# Forecast recency weights
# ---------------------------------------------------------------------------

FORECAST_RECENCY_WEIGHTS: Final[dict[str, float]] = {
    "within_12m": 2.0,
    "within_24m": 1.0,
    "older":      0.5,
}


# ---------------------------------------------------------------------------
# MiniLM skill matching (semantic fallback — Layer 3)
# ---------------------------------------------------------------------------

MINILM_MODEL: Final[str] = "all-MiniLM-L6-v2"
MINILM_SIMILARITY_THRESHOLD: Final[float] = 0.60
MINILM_CONFIDENCE_DISCOUNT: Final[float] = 0.80   # Semantic match is less certain than lexical

TFIDF_SIMILARITY_THRESHOLD: Final[float] = 0.40
EXACT_MATCH_WEIGHT: Final[float] = 1.00


# ---------------------------------------------------------------------------
# Data validation thresholds
# ---------------------------------------------------------------------------

MAX_FTE_PCT: Final[float] = 200.0     # Any allocation_by_percentage above this is impossible
MIN_FTE_PCT: Final[float] = 0.0
MAX_SKILL_SCORE: Final[float] = 5.0
MIN_SKILL_SCORE: Final[float] = 0.0
MAX_HOURS_PER_TIMESHEET_ROW: Final[float] = 24.0
CLIENT_CONCENTRATION_WARN: Final[float] = 0.20   # >20 % of hours = concentration risk
CLIENT_CONCENTRATION_CRITICAL: Final[float] = 0.30
