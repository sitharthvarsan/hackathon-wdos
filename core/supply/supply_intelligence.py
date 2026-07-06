"""
Supply Intelligence -- workforce supply state at a point in time.

Computes:
- Per-employee capacity (remaining FTE, active projects, COE)
- Bench detection (Delivery employees with 0 non-BAU current projects)
- Over-allocation detection
- COE capacity breakdown
- Single-Point-of-Exposure: employees carrying projects with no backup

Every downstream module that needs to know "who is available" reads from here.
"""
from __future__ import annotations

import logging
from datetime import date
from functools import cached_property

import pandas as pd

from config.settings import (
    COE_CANONICAL,
    DELIVERY_DEPARTMENT,
    JOB_GRADE_TIER,
)
from core.ports import EmployeeSnapshot, SupplySnapshot
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)

# job_name keyword → canonical COE (used as Layer-3 fallback when neither
# skill data nor project allocation can determine COE)
_JOB_COE_KEYWORDS: list[tuple[str, str]] = [
    ("Technology Solutions Architect",  "Technical Solution Architecture"),
    ("Solutions Architect",             "Technical Solution Architecture"),
    ("Data Engineer",                   "Data Engineering"),
    ("Data Scientist",                  "Data Science"),
    ("ML Engineer",                     "Data Science"),
    ("Machine Learning",                "Data Science"),
    ("Full Stack",                      "Full Stack"),
    ("Software Engineer",               "Full Stack"),
    ("Solutions Enabler",               "Consulting"),
    ("Solutions Consultant",            "Consulting"),
    ("Senior Consultant",               "Consulting"),
    ("Associate Consultant",            "Consulting"),
    ("Consultant",                      "Consulting"),
    ("Power BI",                        "Power BI & Consulting"),
    ("BI Developer",                    "Power BI & Consulting"),
    ("TechOps",                         "Techops & Automation"),
    ("DevOps",                          "Techops & Automation"),
    ("Automation",                      "Techops & Automation"),
]


def _coe_from_job_name(job: str | None) -> str | None:
    if not job or not isinstance(job, str):
        return None
    job_lower = job.lower()
    for keyword, coe in _JOB_COE_KEYWORDS:
        if keyword.lower() in job_lower:
            return coe
    return None


class SupplyIntelligence:
    """
    Computes and exposes workforce supply state.

    Usage:
        supply = SupplyIntelligence(engine)
        snapshot = supply.get_snapshot()
        emp = supply.get_employee("EMP_001")
    """

    def __init__(self, engine: TrustEngine) -> None:
        self._engine = engine
        self._capacity_df: pd.DataFrame | None = None
        self._employee_index: dict[str, EmployeeSnapshot] | None = None

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def get_snapshot(self, as_of: date | None = None) -> SupplySnapshot:
        """Return aggregate workforce supply state."""
        cap = self._get_capacity_df()
        emp_df = self._engine.get("employee")

        as_of = as_of or date.today()
        total = len(emp_df)
        delivery = int((emp_df["department_name"].str.strip() == DELIVERY_DEPARTMENT).sum())

        # Bench: Delivery employees with 0 non-BAU current projects
        delivery_cap = cap[cap["department"] == DELIVERY_DEPARTMENT]
        bench = int((delivery_cap["active_project_count"] == 0).sum())
        bench_rate = round(bench / max(1, delivery), 4)

        over_allocated = int((cap["remaining_fte"] < 0).sum())
        partially_avail = int(
            ((cap["remaining_fte"] > 0) & (cap["remaining_fte"] < 100)).sum()
        )

        return SupplySnapshot(
            as_of=as_of,
            total_employees=total,
            delivery_employees=delivery,
            bench_count=bench,
            over_allocated_count=over_allocated,
            partially_available_count=partially_avail,
            bench_rate=bench_rate,
            employee_capacity=cap.copy(),
        )

    def get_employee(self, employee_id: str) -> EmployeeSnapshot | None:
        """Return immutable capacity snapshot for one employee."""
        index = self._get_employee_index()
        return index.get(employee_id)

    def get_all_employees(self) -> list[EmployeeSnapshot]:
        """All employees as EmployeeSnapshot objects."""
        return list(self._get_employee_index().values())

    def get_capacity_df(self) -> pd.DataFrame:
        """Per-employee capacity DataFrame."""
        return self._get_capacity_df().copy()

    def get_bench_employees(self) -> list[EmployeeSnapshot]:
        """Delivery employees on bench (0 non-BAU current allocations)."""
        return [
            emp for emp in self.get_all_employees()
            if emp.department == DELIVERY_DEPARTMENT and emp.active_project_count == 0
        ]

    def get_coe_breakdown(self) -> pd.DataFrame:
        """Capacity summarised by COE: total, bench, engaged, over-allocated."""
        cap = self._get_capacity_df()
        rows = []
        for coe, group in cap.groupby("coe"):
            total = len(group)
            bench_n = int((group["active_project_count"] == 0).sum())
            over_n = int((group["remaining_fte"] < 0).sum())
            rows.append({
                "coe": coe,
                "total": total,
                "bench": bench_n,
                "engaged": total - bench_n,
                "over_allocated": over_n,
                "avg_remaining_fte": round(group["remaining_fte"].mean(), 1),
            })
        return pd.DataFrame(rows).sort_values("coe").reset_index(drop=True)

    def get_over_allocated_employees(self) -> list[EmployeeSnapshot]:
        """Employees with negative remaining FTE (carrying >100% across projects)."""
        return [
            emp for emp in self.get_all_employees()
            if emp.remaining_fte < 0
        ]

    def get_resigning_employees(self) -> list[EmployeeSnapshot]:
        return [emp for emp in self.get_all_employees() if emp.is_resigning]

    # ------------------------------------------------------------------
    # Internal computation
    # ------------------------------------------------------------------

    def _get_capacity_df(self) -> pd.DataFrame:
        """Build per-employee capacity table (cached)."""
        if self._capacity_df is not None:
            return self._capacity_df

        emp_df = self._engine.get("employee")
        alloc_df = self._engine.get("allocation")
        skill_df = self._engine.get("skill")

        # Non-BAU current allocations only
        current_non_bau = alloc_df[
            alloc_df["is_current"].fillna(False)
            & ~alloc_df["is_bau"].fillna(False)
        ].copy()

        # Per-employee: total FTE % and project count
        if "allocation_by_percentage" in current_non_bau.columns:
            alloc_agg = (
                current_non_bau
                .dropna(subset=["employee_id"])
                .groupby("employee_id")
                .agg(
                    total_allocated_fte=("allocation_by_percentage", "sum"),
                    active_project_count=("project_id", "nunique"),
                )
                .reset_index()
            )
        else:
            alloc_agg = pd.DataFrame(columns=["employee_id", "total_allocated_fte", "active_project_count"])

        # Primary COE from skill data (most-scored COE per employee)
        coe_series = self._compute_primary_coe(skill_df)

        # Build the capacity table from employee master
        cap = emp_df[
            ["employee_id", "job_name", "grade_tier", "department_name",
             "location", "is_resigning", "is_active_employee"]
        ].copy()
        cap.rename(columns={"department_name": "department"}, inplace=True)
        cap["department"] = cap["department"].fillna("Unknown").str.strip()

        cap = cap.merge(alloc_agg, on="employee_id", how="left")
        cap["total_allocated_fte"] = cap["total_allocated_fte"].fillna(0.0)
        cap["active_project_count"] = cap["active_project_count"].fillna(0).astype(int)
        cap["remaining_fte"] = (100.0 - cap["total_allocated_fte"]).round(2)

        # COE: 3-layer inference
        #  Layer 1 — skill data (most authoritative: assessed skill score)
        #  Layer 2 — project tech_coe voting (employee's allocation history)
        #  Layer 3 — job_name keyword matching (last resort for no-project employees)
        cap = cap.merge(coe_series, on="employee_id", how="left")

        proj_df = self._engine.get("project")
        project_coe = self._infer_coe_from_projects(alloc_df, proj_df)
        cap = cap.merge(project_coe, on="employee_id", how="left")
        cap["coe"] = cap["coe"].fillna(cap["coe_from_projects"])

        job_coe = cap["job_name"].map(_coe_from_job_name)
        cap["coe"] = cap["coe"].fillna(job_coe)

        cap["coe"] = cap["coe"].fillna(cap["department"])
        cap.drop(columns=["coe_from_projects"], inplace=True, errors="ignore")

        self._capacity_df = cap
        logger.info(
            "Supply capacity computed: %d employees | %d Delivery | %d bench",
            len(cap),
            int((cap["department"] == DELIVERY_DEPARTMENT).sum()),
            int((cap.loc[cap["department"] == DELIVERY_DEPARTMENT, "active_project_count"] == 0).sum()),
        )
        return self._capacity_df

    def _compute_primary_coe(self, skill_df: pd.DataFrame) -> pd.DataFrame:
        """Determine each employee's primary COE from skill data."""
        if "employee_id" not in skill_df.columns or "coe" not in skill_df.columns:
            return pd.DataFrame(columns=["employee_id", "coe"])

        # Most-scored COE per employee (by total score mass)
        score_col = "score" if "score" in skill_df.columns else None
        if score_col:
            coe_score = (
                skill_df
                .dropna(subset=["employee_id", "coe"])
                .groupby(["employee_id", "coe"])[score_col]
                .sum()
                .reset_index()
            )
            idx = coe_score.groupby("employee_id")[score_col].idxmax()
            primary_coe = coe_score.loc[idx, ["employee_id", "coe"]].reset_index(drop=True)
        else:
            primary_coe = (
                skill_df.dropna(subset=["employee_id", "coe"])
                .groupby("employee_id")["coe"]
                .first()
                .reset_index()
            )

        return primary_coe

    def _infer_coe_from_projects(
        self, alloc_df: pd.DataFrame, proj_df: pd.DataFrame
    ) -> pd.DataFrame:
        """
        Vote on each employee's COE from the tech_coe tags on projects they are
        allocated to. A single project may have multiple COEs separated by ';'
        (e.g. 'Data Engineering;BI and Reporting') — each segment votes equally.
        Returns a DataFrame with columns [employee_id, coe_from_projects].
        """
        if "tech_coe" not in proj_df.columns:
            return pd.DataFrame(columns=["employee_id", "coe_from_projects"])

        # Map raw project tech_coe strings to canonical COE names
        TECH_COE_MAP: dict[str, str] = {
            "Data Engineering":         "Data Engineering",
            "BI and Reporting":         "Power BI & Consulting",
            "Data Science":             "Data Science",
            "TechOps and Automation":   "Techops & Automation",
            "Techops and Automation":   "Techops & Automation",
            "Full Stack":               "Full Stack",
            "Consulting":               "Consulting",
            "Solution Engineering":     "Solution Engineering",
            "Technical Solution Architecture": "Technical Solution Architecture",
        }

        proj_coe = proj_df[["project_id", "tech_coe"]].dropna(subset=["tech_coe"])

        # Expand multi-value 'Data Engineering;BI and Reporting' rows
        rows = []
        for _, r in proj_coe.iterrows():
            for segment in str(r["tech_coe"]).split(";"):
                canonical = TECH_COE_MAP.get(segment.strip())
                if canonical:
                    rows.append({"project_id": r["project_id"], "coe_vote": canonical})
        if not rows:
            return pd.DataFrame(columns=["employee_id", "coe_from_projects"])

        votes = pd.DataFrame(rows)
        joined = alloc_df[["employee_id", "project_id"]].dropna().merge(
            votes, on="project_id", how="inner"
        )
        if joined.empty:
            return pd.DataFrame(columns=["employee_id", "coe_from_projects"])

        # Pick the most-voted COE per employee
        top = (
            joined.groupby(["employee_id", "coe_vote"])
            .size()
            .reset_index(name="votes")
        )
        idx = top.groupby("employee_id")["votes"].idxmax()
        result = top.loc[idx, ["employee_id", "coe_vote"]].rename(
            columns={"coe_vote": "coe_from_projects"}
        )
        return result.reset_index(drop=True)

    def _get_employee_index(self) -> dict[str, EmployeeSnapshot]:
        """Build employee_id -> EmployeeSnapshot dict (cached)."""
        if self._employee_index is not None:
            return self._employee_index

        cap = self._get_capacity_df()
        index: dict[str, EmployeeSnapshot] = {}

        for row in cap.itertuples(index=False):
            snap = EmployeeSnapshot(
                employee_id=str(row.employee_id),
                job_name=str(row.job_name) if pd.notna(row.job_name) else "Unknown",
                grade_tier=int(row.grade_tier) if pd.notna(row.grade_tier) else -1,
                department=str(row.department),
                coe=str(row.coe),
                location=str(row.location) if pd.notna(row.location) else "Unknown",
                is_resigning=bool(row.is_resigning),
                remaining_fte=float(row.remaining_fte),
                active_project_count=int(row.active_project_count),
                total_allocated_fte=float(row.total_allocated_fte),
            )
            index[snap.employee_id] = snap

        self._employee_index = index
        return self._employee_index
