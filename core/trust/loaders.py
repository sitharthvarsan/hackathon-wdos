"""
Dataset-specific loaders.

Each loader:
  1. Reads the raw source file
  2. Normalises column names (lowercase, strip)
  3. Applies type coercions and business-rule transforms
  4. Returns a clean DataFrame ready for validation

Loaders do NOT filter rows (except is_allocation_active). Row filtering
decisions are reported by validators and applied by the Trust Engine.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from config.settings import (
    BAU_PROJECT_TYPE,
    COE_CANONICAL,
    DELIVERY_DEPARTMENT,
    JOB_GRADE_TIER,
    SENTINEL_END_DATES,
    WSR_PID_FIX,
    DEMAND_PROBABILITY_PRIOR,
    PIPELINE_ROLE_GRADE,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    def _clean(c: str) -> str:
        c = c.strip().lower()
        # Replace whitespace (including newlines/tabs) and special chars with underscore
        c = re.sub(r"[\s\(\)/\-\\]+", "_", c)
        # Collapse multiple underscores, strip trailing
        c = re.sub(r"_+", "_", c).strip("_")
        return c
    df.columns = [_clean(c) for c in df.columns]
    return df


def _parse_date_col(series: pd.Series, fmt: str | None = None) -> pd.Series:
    """Parse a date column, returning NaT on failure. Always returns date objects.
    dayfirst=True because source data uses DD-MM-YYYY (e.g. 31-12-2030)."""
    parsed = pd.to_datetime(series, format=fmt, errors="coerce", dayfirst=True)
    return parsed.dt.date


def _canonical_coe(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return "Unknown"
    return COE_CANONICAL.get(raw.strip(), raw.strip())


# ---------------------------------------------------------------------------
# Employee
# ---------------------------------------------------------------------------

def load_employee(path: Path) -> pd.DataFrame:
    logger.info("Loading employee file: %s", path.name)
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df = _normalise_columns(df)
    logger.debug("Employee raw columns: %s", list(df.columns))
    logger.debug("Employee raw shape: %s", df.shape)

    # Parse dates
    for col in ("date_of_join", "date_of_resignation"):
        if col in df.columns:
            df[col] = _parse_date_col(df[col])

    # Grade tier from job_name
    df["grade_tier"] = df.get("job_name", pd.Series(dtype=str)).map(
        lambda x: JOB_GRADE_TIER.get(str(x).strip(), -1) if pd.notna(x) else -1
    )

    # Resign flag
    df["is_resigning"] = df.get("date_of_resignation", pd.Series(dtype=object)).notna()

    # Active flag: account_status uses "1"/"0" (not "ACTIVE"/"INACTIVE")
    if "account_status" in df.columns:
        df["is_active_employee"] = df["account_status"].astype(str).str.strip() == "1"
    elif "is_active_version" in df.columns:
        df["is_active_employee"] = df["is_active_version"].astype(str).str.strip() == "1"
    else:
        df["is_active_employee"] = True

    logger.info("Employee loaded: %d rows, %d with grade_tier=-1",
                len(df), (df["grade_tier"] == -1).sum())
    return df


# ---------------------------------------------------------------------------
# Project
# ---------------------------------------------------------------------------

def load_project(path: Path) -> pd.DataFrame:
    logger.info("Loading project file: %s", path.name)
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df = _normalise_columns(df)
    logger.debug("Project raw columns: %s", list(df.columns))

    # Parse dates
    for col in ("project_start_date", "project_end_date"):
        if col in df.columns:
            df[col] = _parse_date_col(df[col])

    # Sentinel end date detection
    if "project_end_date" in df.columns:
        end_strs = df["project_end_date"].astype(str)
        df["is_sentinel_end"] = end_strs.isin(SENTINEL_END_DATES)
    else:
        df["is_sentinel_end"] = False

    # BAU flag
    type_col = "type_of_project" if "type_of_project" in df.columns else None
    df["is_bau"] = (df[type_col] == BAU_PROJECT_TYPE) if type_col else False

    sentinel_count = df["is_sentinel_end"].sum()
    bau_count = df["is_bau"].sum()
    logger.info("Project loaded: %d rows | %d BAU | %d sentinel end dates",
                len(df), bau_count, sentinel_count)
    return df


# ---------------------------------------------------------------------------
# Allocation
# ---------------------------------------------------------------------------

def load_allocation(path: Path, project_df: pd.DataFrame) -> pd.DataFrame:
    logger.info("Loading allocation file: %s", path.name)
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df = _normalise_columns(df)
    logger.debug("Allocation raw columns: %s", list(df.columns))

    raw_rows = len(df)

    # Filter to currently active allocations ONLY
    if "is_allocation_active" in df.columns:
        df["is_allocation_active"] = (
            pd.to_numeric(df["is_allocation_active"], errors="coerce").fillna(0).astype(int)
        )
        before = len(df)
        df = df[df["is_allocation_active"] == 1].copy()
        logger.info("Allocation active filter: %d raw -> %d active (is_allocation_active=1)",
                    before, len(df))
    else:
        logger.warning("is_allocation_active column not found — no active filter applied")

    # FTE as numeric
    if "allocation_by_percentage" in df.columns:
        df["allocation_by_percentage"] = pd.to_numeric(
            df["allocation_by_percentage"], errors="coerce"
        )

    # Parse dates — actual column names are "allocated_*" (not "allocation_*")
    for raw_col, std_col in (
        ("allocated_start_date", "allocation_start_date"),
        ("allocated_end_date", "allocation_end_date"),
        ("allocation_start_date", "allocation_start_date"),
        ("allocation_end_date", "allocation_end_date"),
    ):
        if raw_col in df.columns and std_col not in df.columns:
            df[std_col] = _parse_date_col(df[raw_col])
        elif raw_col in df.columns:
            df[raw_col] = _parse_date_col(df[raw_col])

    # Join project type (type_of_project) from project table
    # This is required to apply the BAU Activity business rule
    type_col = "type_of_project" if "type_of_project" in project_df.columns else None
    if type_col and "project_id" in df.columns and "project_id" in project_df.columns:
        # Deduplicate by project_id first (SCD2 creates multiple rows per project).
        # series.drop_duplicates() drops duplicate VALUES, not keys — do NOT use it here.
        project_type_map = (
            project_df.drop_duplicates(subset=["project_id"], keep="first")
            .set_index("project_id")[type_col]
            .to_dict()
        )
        df["project_type"] = df["project_id"].map(project_type_map)
        df["is_bau"] = df["project_type"] == BAU_PROJECT_TYPE
        bau_count = df["is_bau"].sum()
        logger.info("Allocation BAU join: %d of %d active allocations are BAU Activity "
                    "(%.1f%%)", bau_count, len(df), 100 * bau_count / max(1, len(df)))
    else:
        logger.warning("Could not join project type — BAU flag not applied to allocations")
        df["project_type"] = None
        df["is_bau"] = False

    # Current date range filter: keep rows where today is within [start, end]
    today = date.today()
    df["is_current"] = True
    if "allocation_start_date" in df.columns and "allocation_end_date" in df.columns:
        start_ok = df["allocation_start_date"].isna() | (df["allocation_start_date"] <= today)
        end_ok = df["allocation_end_date"].isna() | (df["allocation_end_date"] >= today)

        # Treat sentinel end dates as still-current (open-ended)
        if "project_id" in df.columns and "project_id" in project_df.columns:
            sentinel_pids = set(project_df.loc[project_df["is_sentinel_end"], "project_id"].tolist())
            is_sentinel = df["project_id"].isin(sentinel_pids)
            end_ok = end_ok | is_sentinel

        df["is_current"] = start_ok & end_ok

    current_count = df["is_current"].sum()
    logger.info("Allocation date filter: %d current (within date range) of %d active",
                current_count, len(df))

    logger.info("Allocation loaded: %d raw -> %d active -> %d current",
                raw_rows, len(df), current_count)
    return df


# ---------------------------------------------------------------------------
# Timesheet
# ---------------------------------------------------------------------------

def load_timesheet(path: Path) -> pd.DataFrame:
    logger.info("Loading timesheet file: %s", path.name)
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df = _normalise_columns(df)
    logger.debug("Timesheet raw columns: %s", list(df.columns))

    # Hours as numeric
    if "hours" in df.columns:
        df["hours"] = pd.to_numeric(df["hours"], errors="coerce")

    # Date: known-corrupt, mark for audit but do not parse
    if "date" in df.columns:
        sample = df["date"].dropna().head(5).astype(str).tolist()
        if any(":" in v for v in sample):
            logger.warning("Timesheet date column is 100%% corrupt (Excel MM:SS artefact). "
                           "Temporal analysis is DISABLED. Sample: %s", sample[:3])
            df["date_is_corrupt"] = True
        else:
            df["date_is_corrupt"] = False

    logger.info("Timesheet loaded: %d rows", len(df))
    return df


# ---------------------------------------------------------------------------
# Skill
# ---------------------------------------------------------------------------

def load_skill(path: Path) -> pd.DataFrame:
    logger.info("Loading skill file: %s", path.name)
    df = pd.read_excel(path, dtype=str, engine="openpyxl")
    df = _normalise_columns(df)
    logger.debug("Skill raw columns: %s", list(df.columns))

    # Canonicalise COE
    if "coe" in df.columns:
        df["coe_raw"] = df["coe"]
        df["coe"] = df["coe"].map(_canonical_coe)

    # Score as numeric
    if "score" in df.columns:
        df["score"] = pd.to_numeric(df["score"], errors="coerce").fillna(0.0)

    # Experience as numeric
    if "experience" in df.columns:
        df["experience"] = pd.to_numeric(df["experience"], errors="coerce").fillna(0.0)

    # Normalise subskill: lowercase, strip
    if "subskill" in df.columns:
        df["subskill"] = df["subskill"].str.strip().str.lower()

    logger.info("Skill loaded: %d rows, %d employees, %d unique subskills",
                len(df),
                df["employee_id"].nunique() if "employee_id" in df.columns else 0,
                df["subskill"].nunique() if "subskill" in df.columns else 0)
    return df


# ---------------------------------------------------------------------------
# Competency
# ---------------------------------------------------------------------------

def load_competency(path: Path) -> pd.DataFrame:
    logger.info("Loading competency file: %s", path.name)
    df = pd.read_excel(path, dtype=str, engine="openpyxl")
    df = _normalise_columns(df)
    logger.debug("Competency raw columns: %s", list(df.columns))
    logger.info("Competency loaded: %d rows", len(df))
    return df


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def load_pipeline(path: Path) -> pd.DataFrame:
    logger.info("Loading pipeline file: %s", path.name)
    df = pd.read_excel(path, dtype=str, engine="openpyxl")
    df = _normalise_columns(df)
    logger.debug("Pipeline raw columns: %s", list(df.columns))

    # Parse start date — "likely_start_date" exists directly in this pipeline file
    if "likely_start_date" in df.columns:
        df["likely_start_date"] = _parse_date_col(df["likely_start_date"])
    else:
        # Fall back: find any column with "start" and "date" but do NOT rename if likely_start_date exists
        date_col = next(
            (c for c in df.columns if "start" in c and "date" in c and "original" not in c),
            None,
        )
        if date_col:
            df["likely_start_date"] = _parse_date_col(df[date_col])
        else:
            df["likely_start_date"] = None

    # Demand ageing + real engagement duration — raw fields that were always in
    # the pipeline file but previously not loaded (Request Received, Number of Weeks)
    if "request_received" in df.columns:
        df["request_received"] = _parse_date_col(df["request_received"])
    else:
        df["request_received"] = None
    if "number_of_weeks" in df.columns:
        df["duration_weeks"] = pd.to_numeric(df["number_of_weeks"], errors="coerce")
    else:
        df["duration_weeks"] = None

    # Identify deal stage column — normalised name may be "deal_stage_hubspot" after _normalise_columns
    stage_col = next(
        (c for c in df.columns if "stage" in c.lower()),
        None,
    )
    if stage_col and stage_col != "deal_stage":
        df.rename(columns={stage_col: "deal_stage"}, inplace=True)

    # Probability prior from deal stage
    if "deal_stage" in df.columns:
        df["probability"] = df["deal_stage"].map(
            lambda s: DEMAND_PROBABILITY_PRIOR.get(str(s).strip(), 0.50) if pd.notna(s) else 0.50
        )
        # Confidence tier — use sow_signed primary signal, deal_stage secondary
        def _tier(row: pd.Series) -> str:
            # sow_signed="Yes" is the authoritative CONFIRMED signal
            sow = str(row.get("sow_signed", "")).strip().lower()
            if sow == "yes":
                return "CONFIRMED"
            stage = str(row.get("deal_stage", "")).strip()
            if stage in ("Signed", "SOW Confirmed"):
                return "CONFIRMED"
            if stage in ("Deal Won", "SOW Pending Signature", "SOW with Customer"):
                return "HIGH"
            return "PROBABILISTIC"
        df["confidence_tier"] = df.apply(_tier, axis=1)
    else:
        df["probability"] = 0.50
        df["confidence_tier"] = "PROBABILISTIC"

    # SOW confirmed flag — primary signal is sow_signed="Yes"
    if "sow_signed" in df.columns:
        df["is_sow_confirmed"] = df["sow_signed"].astype(str).str.strip().str.lower() == "yes"
    else:
        df["is_sow_confirmed"] = df.get("confidence_tier", pd.Series(dtype=str)) == "CONFIRMED"

    # Data confidence — based on presence of key fields
    def _data_confidence(row: pd.Series) -> str:
        required = ["deal_stage", "likely_start_date"]
        missing = sum(1 for c in required if c not in row.index or pd.isna(row.get(c)))
        if missing == 0:
            return "HIGH"
        if missing == 1:
            return "MEDIUM"
        return "LOW"

    df["data_confidence"] = df.apply(_data_confidence, axis=1)

    # Grade tier from role abbreviation
    role_col = next((c for c in df.columns if c in ("role", "grade", "level")), None)
    if role_col:
        df["required_grade_min"] = df[role_col].map(
            lambda r: PIPELINE_ROLE_GRADE.get(str(r).strip().upper(), 0) if pd.notna(r) else 0
        )
    else:
        df["required_grade_min"] = 0

    # Demand ID
    if "demand_id" not in df.columns:
        df["demand_id"] = "DEMAND_" + df.index.astype(str).str.zfill(4)

    # FTE percentage
    fte_col = next((c for c in df.columns if c == "%" or ("fte" in c and "%" in c)), None)
    if not fte_col:
        fte_col = next((c for c in df.columns if "fte" in c.lower()), None)
    if fte_col and fte_col != "fte_required":
        df["fte_required"] = pd.to_numeric(df[fte_col], errors="coerce").fillna(100.0)
    elif "fte_required" not in df.columns:
        df["fte_required"] = 100.0

    # Required COE
    coe_col = next((c for c in df.columns if "coe" in c.lower()), None)
    if coe_col:
        df["required_coe"] = df[coe_col].map(_canonical_coe)
    elif "required_coe" not in df.columns:
        df["required_coe"] = "Unknown"

    # Skills string (from role description, skill, or role_requirements columns)
    skill_col = next((c for c in df.columns
                      if any(k in c for k in ("skill", "requirement", "role_desc"))), None)
    if skill_col:
        df["required_skills_raw"] = df[skill_col].fillna("")
    else:
        df["required_skills_raw"] = ""

    logger.info("Pipeline loaded: %d rows | %d SOW confirmed | %d overdue (start in past)",
                len(df),
                df["is_sow_confirmed"].sum(),
                (df["likely_start_date"].dropna() < date.today()).sum() if "likely_start_date" in df.columns else 0)
    return df


# ---------------------------------------------------------------------------
# WSR (Weekly Status Report)
# ---------------------------------------------------------------------------

def _fix_wsr_project_id(pid_val: object) -> str:
    """CLIENT_NNN-NNN (WSR format) -> CLIENT_NNN_NNN (project table format)."""
    s = str(pid_val)
    if s.startswith("CLIENT_") and "-" in s:
        prefix, rest = s.split("-", 1)
        return prefix + "_" + rest
    return s


def load_wsr(path: Path) -> pd.DataFrame:
    logger.info("Loading WSR file: %s", path.name)
    df = pd.read_csv(path, dtype=str, low_memory=False)
    df = _normalise_columns(df)
    logger.debug("WSR raw columns: %s", list(df.columns))

    # Fix project_id format before any join
    pid_col = next((c for c in df.columns if "project_id" in c), None)
    if pid_col and WSR_PID_FIX:
        df["project_id_clean"] = df[pid_col].map(_fix_wsr_project_id)
    elif pid_col:
        df["project_id_clean"] = df[pid_col]

    # Normalise RAG status
    rag_col = next((c for c in df.columns if "rag" in c.lower()), None)
    if rag_col:
        if rag_col != "rag_upper":
            df.rename(columns={rag_col: "rag_upper"}, inplace=True)
        df["rag_upper"] = df["rag_upper"].str.strip().str.upper()

    # Mark date columns as corrupt (known artefact — do not parse)
    for col in ("week_start_date", "week_end_date"):
        if col in df.columns:
            sample = df[col].dropna().head(5).astype(str).tolist()
            if any(":" in v for v in sample):
                logger.warning("WSR column '%s' is 100%% corrupt (Excel MM:SS). "
                               "Sample: %s", col, sample[:3])
                df[f"{col}_is_corrupt"] = True

    logger.info("WSR loaded: %d rows", len(df))
    return df
