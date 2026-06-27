"""
Dataset validators.

Each validator takes a raw DataFrame and returns a list of ValidationIssues.
Validators do NOT modify the DataFrame — they only inspect and report.
Transformations happen in loaders.py.
"""
from __future__ import annotations

import logging
from datetime import date

import pandas as pd

from config.settings import (
    BAU_PROJECT_TYPE,
    MAX_FTE_PCT,
    MIN_FTE_PCT,
    MAX_SKILL_SCORE,
    MIN_SKILL_SCORE,
    MAX_HOURS_PER_TIMESHEET_ROW,
    CLIENT_CONCENTRATION_WARN,
    CLIENT_CONCENTRATION_CRITICAL,
    SENTINEL_END_DATES,
)
from core.ports import ValidationIssue

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _issue(
    severity: str,
    check: str,
    description: str,
    count: int,
    total: int = 0,
    action: str = "FLAGGED",
    sample: list | None = None,
) -> ValidationIssue:
    pct = round(100.0 * count / max(1, total), 1)
    return ValidationIssue(
        severity=severity,
        check=check,
        description=description,
        count=count,
        pct=pct,
        action=action,
        sample=sample or [],
    )


# ---------------------------------------------------------------------------
# Employee
# ---------------------------------------------------------------------------

def validate_employee(df: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    n = len(df)

    # Duplicate employee IDs
    dupes = df["employee_id"].duplicated().sum() if "employee_id" in df.columns else 0
    if dupes:
        issues.append(_issue("CRITICAL", "DUPLICATE_EMPLOYEE_ID",
                             f"{dupes} duplicate employee_ids", dupes, n,
                             action="DEDUPLICATION_REQUIRED"))

    # Missing job_name — mostly inactive employees (account_status=0), expected for churned staff
    if "job_name" in df.columns:
        missing_job = df["job_name"].isna()
        if "is_active_employee" in df.columns:
            missing_active = (missing_job & df["is_active_employee"]).sum()
            missing_inactive = (missing_job & ~df["is_active_employee"]).sum()
            if missing_active:
                issues.append(_issue("HIGH", "MISSING_JOB_NAME_ACTIVE",
                                     f"{missing_active} ACTIVE employees have no job_name",
                                     missing_active, n))
            if missing_inactive:
                issues.append(_issue("INFO", "MISSING_JOB_NAME_INACTIVE",
                                     f"{missing_inactive} inactive employees have no job_name "
                                     "(expected for churned staff)",
                                     missing_inactive, n, action="EXPECTED"))
        elif missing_job.sum():
            issues.append(_issue("HIGH", "MISSING_JOB_NAME",
                                 f"{int(missing_job.sum())} employees have no job_name",
                                 int(missing_job.sum()), n))

    # Missing department_name — same pattern as job_name
    if "department_name" in df.columns:
        missing_dept = df["department_name"].isna()
        if "is_active_employee" in df.columns:
            missing_dept_active = (missing_dept & df["is_active_employee"]).sum()
            if missing_dept_active:
                issues.append(_issue("HIGH", "MISSING_DEPARTMENT_ACTIVE",
                                     f"{missing_dept_active} ACTIVE employees have no department_name",
                                     missing_dept_active, n))
        elif missing_dept.sum():
            issues.append(_issue("HIGH", "MISSING_DEPARTMENT",
                                 f"{int(missing_dept.sum())} employees have no department_name",
                                 int(missing_dept.sum()), n))

    # Resigned employees present (data completeness — not an error)
    if "date_of_resignation" in df.columns:
        resigning = df["date_of_resignation"].notna().sum()
        issues.append(_issue("INFO", "RESIGNING_EMPLOYEES",
                             f"{resigning} employees have a resignation date on record",
                             resigning, n, action="FLAGGED_RESIGNING"))

    # Unrecognised job_name values (grade tier will be -1)
    if "grade_tier" in df.columns:
        unknown_grade = (df["grade_tier"] == -1).sum()
        if unknown_grade:
            unknown_jobs = df.loc[df["grade_tier"] == -1, "job_name"].unique().tolist()[:5]
            issues.append(_issue("MEDIUM", "UNKNOWN_GRADE_TIER",
                                 f"{unknown_grade} employees have unrecognised job_name",
                                 unknown_grade, n,
                                 sample=unknown_jobs))

    return issues


# ---------------------------------------------------------------------------
# Project
# ---------------------------------------------------------------------------

def validate_project(df: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    n = len(df)

    # Duplicate project IDs
    if "project_id" in df.columns:
        dupes = df["project_id"].duplicated().sum()
        if dupes:
            issues.append(_issue("CRITICAL", "DUPLICATE_PROJECT_ID",
                                 f"{dupes} duplicate project_ids", dupes, n,
                                 action="DEDUPLICATION_REQUIRED"))

    # Missing type_of_project
    if "type_of_project" in df.columns:
        missing_type = df["type_of_project"].isna().sum()
        if missing_type:
            issues.append(_issue("HIGH", "MISSING_PROJECT_TYPE",
                                 f"{missing_type} projects have no type_of_project",
                                 missing_type, n))

    # End date before start date
    if "project_start_date" in df.columns and "project_end_date" in df.columns:
        inverted = (
            df["project_end_date"].notna()
            & df["project_start_date"].notna()
            & (df["project_end_date"] < df["project_start_date"])
        ).sum()
        if inverted:
            issues.append(_issue("HIGH", "END_BEFORE_START",
                                 f"{inverted} projects have end_date before start_date",
                                 inverted, n))

    # Sentinel end dates
    if "is_sentinel_end" in df.columns:
        sentinel_count = df["is_sentinel_end"].sum()
        issues.append(_issue("INFO", "SENTINEL_END_DATES",
                             f"{sentinel_count} projects have sentinel end dates "
                             "(open-ended Managed Services)",
                             sentinel_count, n, action="EXCLUDED_FROM_RELEASE_CALENDAR"))

    # BAU Activity projects
    if "type_of_project" in df.columns:
        bau_count = (df["type_of_project"] == BAU_PROJECT_TYPE).sum()
        issues.append(_issue("INFO", "BAU_PROJECTS",
                             f"{bau_count} BAU Activity projects (overhead codes)",
                             bau_count, n, action="EXCLUDED_FROM_DEMAND_SUPPLY"))

    return issues


# ---------------------------------------------------------------------------
# Allocation
# ---------------------------------------------------------------------------

def validate_allocation(
    df: pd.DataFrame,
    valid_employee_ids: set[str],
    valid_project_ids: set[str],
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    n = len(df)

    # Duplicate primary key
    if "project_rolebased_user_id" in df.columns:
        dupes = df["project_rolebased_user_id"].duplicated().sum()
        if dupes:
            issues.append(_issue("HIGH", "DUPLICATE_ALLOCATION_ID",
                                 f"{dupes} duplicate project_rolebased_user_ids",
                                 dupes, n))

    # Blank employee IDs (open headcount slots)
    if "employee_id" in df.columns:
        blank_emp = df["employee_id"].isna().sum()
        issues.append(_issue("HIGH", "BLANK_EMPLOYEE_ID",
                             f"{blank_emp} blank employee_ids (open headcount slots)",
                             blank_emp, n, action="FLAGGED_OPEN_HEADCOUNT"))

    # Impossible FTE values
    if "allocation_by_percentage" in df.columns:
        fte = pd.to_numeric(df["allocation_by_percentage"], errors="coerce")
        too_high = (fte > MAX_FTE_PCT).sum()
        too_low = (fte < MIN_FTE_PCT).sum()
        if too_high:
            issues.append(_issue("CRITICAL", "IMPOSSIBLE_FTE_HIGH",
                                 f"{too_high} allocations exceed {MAX_FTE_PCT}% FTE",
                                 too_high, n, action="CAPPED_OR_EXCLUDED"))
        if too_low:
            issues.append(_issue("HIGH", "IMPOSSIBLE_FTE_LOW",
                                 f"{too_low} allocations have negative FTE",
                                 too_low, n, action="EXCLUDED"))

    # Allocations for unknown employees
    if "employee_id" in df.columns and valid_employee_ids:
        filled = df[df["employee_id"].notna()]
        unknown_emp = (~filled["employee_id"].isin(valid_employee_ids)).sum()
        if unknown_emp:
            issues.append(_issue("MEDIUM", "UNKNOWN_EMPLOYEE_IN_ALLOCATION",
                                 f"{unknown_emp} allocations reference employees not in employee table",
                                 unknown_emp, n))

    # Allocations for unknown projects
    if "project_id" in df.columns and valid_project_ids:
        unknown_proj = (~df["project_id"].isin(valid_project_ids)).sum()
        if unknown_proj:
            issues.append(_issue("MEDIUM", "UNKNOWN_PROJECT_IN_ALLOCATION",
                                 f"{unknown_proj} allocations reference projects not in project table",
                                 unknown_proj, n))

    # BAU Activity allocations (expected — just count them)
    if "project_type" in df.columns:
        bau_count = (df["project_type"] == BAU_PROJECT_TYPE).sum()
        issues.append(_issue("INFO", "BAU_ALLOCATIONS",
                             f"{bau_count} BAU Activity allocations "
                             f"({100*bau_count/max(1,n):.1f}% of active allocations)",
                             bau_count, n, action="EXCLUDED_FROM_METRICS"))

    return issues


# ---------------------------------------------------------------------------
# Timesheet
# ---------------------------------------------------------------------------

def validate_timesheet(df: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    n = len(df)

    # Known date corruption
    if "date" in df.columns:
        sample = df["date"].dropna().head(10).astype(str).tolist()
        if any(":" in v for v in sample):
            issues.append(_issue("CRITICAL", "DATE_COLUMN_CORRUPT",
                                 "date column is 100% corrupt — Excel MM:SS export artefact. "
                                 "No temporal analysis possible.",
                                 int(df["date"].notna().sum()), n,
                                 action="EXCLUDED_FROM_TEMPORAL_ANALYSIS"))

    # is_billable all null
    if "is_billable" in df.columns:
        null_billable = df["is_billable"].isna().sum()
        if null_billable / max(1, n) > 0.95:
            issues.append(_issue("HIGH", "BILLABLE_FLAG_ALL_NULL",
                                 "is_billable is NULL for >95% of rows — billability analysis impossible",
                                 null_billable, n))

    # Negative or impossible hours
    if "hours" in df.columns:
        hrs = pd.to_numeric(df["hours"], errors="coerce")
        neg = (hrs < 0).sum()
        too_high = (hrs > MAX_HOURS_PER_TIMESHEET_ROW).sum()
        if neg:
            issues.append(_issue("HIGH", "NEGATIVE_HOURS", f"{neg} rows have negative hours",
                                 neg, n))
        if too_high:
            issues.append(_issue("MEDIUM", "HOURS_EXCEEDS_24",
                                 f"{too_high} timesheet rows exceed {MAX_HOURS_PER_TIMESHEET_ROW}h",
                                 too_high, n))

    return issues


# ---------------------------------------------------------------------------
# Timesheet — client concentration
# ---------------------------------------------------------------------------

def validate_timesheet_concentration(
    ts_df: pd.DataFrame,
    proj_df: pd.DataFrame,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    if ts_df.empty or proj_df.empty:
        return issues
    if "client_id" not in proj_df.columns:
        return issues

    proj_col = next((c for c in ts_df.columns if "project_id" in c.lower()), None)
    if not proj_col or "hours" not in ts_df.columns:
        return issues

    hrs = pd.to_numeric(ts_df["hours"], errors="coerce").fillna(0)
    proj_client = proj_df[["project_id", "client_id"]].drop_duplicates()
    merged = ts_df[[proj_col]].rename(columns={proj_col: "project_id"}).assign(hours=hrs)
    merged = merged.merge(proj_client, on="project_id", how="left")

    total = merged["hours"].sum()
    if total == 0:
        return issues

    by_client = merged.groupby("client_id")["hours"].sum()
    for client_id, h in by_client.items():
        pct = h / total
        if pct >= CLIENT_CONCENTRATION_CRITICAL:
            issues.append(_issue("CRITICAL", "CLIENT_CONCENTRATION",
                                 f"Client {client_id} = {pct:.1%} of total hours ({int(h):,}h) "
                                 f"— exceeds {CLIENT_CONCENTRATION_CRITICAL:.0%} threshold",
                                 int(h), int(total)))
        elif pct >= CLIENT_CONCENTRATION_WARN:
            issues.append(_issue("HIGH", "CLIENT_CONCENTRATION",
                                 f"Client {client_id} = {pct:.1%} of total hours ({int(h):,}h) "
                                 f"— exceeds {CLIENT_CONCENTRATION_WARN:.0%} warning threshold",
                                 int(h), int(total)))

    return issues


# ---------------------------------------------------------------------------
# Skill
# ---------------------------------------------------------------------------

def validate_skill(df: pd.DataFrame, valid_employee_ids: set[str]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    n = len(df)

    if "score" in df.columns:
        score = pd.to_numeric(df["score"], errors="coerce")
        out_of_range = ((score < MIN_SKILL_SCORE) | (score > MAX_SKILL_SCORE)).sum()
        if out_of_range:
            issues.append(_issue("CRITICAL", "SKILL_SCORE_OUT_OF_RANGE",
                                 f"{out_of_range} rows have skill score outside "
                                 f"[{MIN_SKILL_SCORE}, {MAX_SKILL_SCORE}]",
                                 out_of_range, n))
        zero_pct = round(100 * (score == 0).sum() / max(1, n), 1)
        issues.append(_issue("INFO", "SKILL_SCORE_ZERO",
                             f"{zero_pct}% of skill scores are 0 — means 'no proficiency', "
                             "NOT 'not assessed' (avg 287.5 sub-skills assessed per employee)",
                             int((score == 0).sum()), n, action="CORRECT_BY_DESIGN"))

    # Duplicate (employee, subskill) — take max score if present
    if "employee_id" in df.columns and "subskill" in df.columns:
        dupes = df.duplicated(subset=["employee_id", "subskill"]).sum()
        if dupes:
            issues.append(_issue("MEDIUM", "DUPLICATE_EMPLOYEE_SUBSKILL",
                                 f"{dupes} duplicate (employee_id, subskill) rows — will aggregate",
                                 dupes, n, action="AGGREGATED_MAX"))

    # Employees in skill data not in employee table
    if "employee_id" in df.columns and valid_employee_ids:
        unknown = (~df["employee_id"].isin(valid_employee_ids)).sum()
        if unknown:
            issues.append(_issue("MEDIUM", "SKILL_UNKNOWN_EMPLOYEE",
                                 f"{unknown} skill rows have employee_ids not in employee table",
                                 unknown, n))

    return issues


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def validate_pipeline(df: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    n = len(df)

    # FTE percentage
    if "%" in df.columns:
        fte = pd.to_numeric(df["%"], errors="coerce")
        invalid = ((fte < 0) | (fte > MAX_FTE_PCT)).sum()
        if invalid:
            issues.append(_issue("HIGH", "PIPELINE_INVALID_FTE",
                                 f"{invalid} pipeline rows have FTE outside [0, {MAX_FTE_PCT}]",
                                 invalid, n))

    # Missing deal stage
    stage_col = next((c for c in df.columns if "stage" in c.lower()), None)
    if stage_col:
        missing_stage = df[stage_col].isna().sum()
        pct = round(100 * missing_stage / max(1, n), 1)
        issues.append(_issue("HIGH", "MISSING_DEAL_STAGE",
                             f"{missing_stage} pipeline demands ({pct}%) have no deal stage "
                             "— PROBABILISTIC prior P=0.50 applied",
                             missing_stage, n, action="PROBABILISTIC_PRIOR_APPLIED"))

    # SOW confirmed count
    if "is_sow_confirmed" in df.columns:
        sow = df["is_sow_confirmed"].sum()
        issues.append(_issue("INFO", "SOW_CONFIRMED_DEMANDS",
                             f"{sow} SOW-confirmed demands (legally committed)",
                             sow, n))

    return issues


# ---------------------------------------------------------------------------
# WSR
# ---------------------------------------------------------------------------

def validate_wsr(df: pd.DataFrame, valid_project_ids: set[str]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    n = len(df)

    # Known date corruption
    for col in ["week_start_date", "week_end_date"]:
        if col in df.columns:
            sample = df[col].dropna().head(5).astype(str).tolist()
            if any(":" in v for v in sample):
                issues.append(_issue("CRITICAL", "WSR_DATE_CORRUPT",
                                     f"{col} is 100% corrupt — Excel MM:SS artefact. "
                                     "Row order != temporal order. No trajectory analysis.",
                                     int(df[col].notna().sum()), n,
                                     action="EXCLUDED_FROM_TEMPORAL_ANALYSIS"))

    # Invalid RAG values
    if "rag_upper" in df.columns:
        valid_rag = {"RED", "AMBER", "GREEN"}
        invalid_rag = (~df["rag_upper"].isin(valid_rag)).sum()
        if invalid_rag:
            bad_vals = df.loc[~df["rag_upper"].isin(valid_rag), "rag_upper"].value_counts().to_dict()
            issues.append(_issue("HIGH", "INVALID_RAG_STATUS",
                                 f"{invalid_rag} WSR rows have unrecognised RAG status",
                                 invalid_rag, n, sample=list(bad_vals.items())[:5]))

    # Unknown projects (after join fix)
    if "project_id_clean" in df.columns and valid_project_ids:
        unknown = (~df["project_id_clean"].isin(valid_project_ids)).sum()
        if unknown:
            issues.append(_issue("MEDIUM", "WSR_UNKNOWN_PROJECT",
                                 f"{unknown} WSR rows reference projects not in project table "
                                 "(may be test/historical projects)",
                                 unknown, n))

    return issues
