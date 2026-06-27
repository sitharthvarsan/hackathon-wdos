"""
Current-State Allocation Intelligence -- Problem Statement Use Case 3.

Produces the live allocation report the RMG team needs to spot reallocation
opportunities without relying on manager knowledge:

  Utilisation band   OVER (>100%) | FULL (90-100%) | PARTIAL (1-89%) | BENCH (0%)
                     Decision: rebalance the over-allocated; deploy the under-used.
  Upcoming free      Earliest allocation end date per employee.
                     Decision: pre-assign people about to free up.
  Billability        billable (non-BAU current allocation) | overhead (BAU) |
                     shadow (logging time on a project with no formal allocation).
                     Decision: convert shadow/overhead effort into recovered cost.

DATA GAP (flagged per Problem Statement constraints): the timesheet
`is_billable` flag is 100% empty in source, so true billable/unbillable hours
cannot be measured. Billability here is a structural proxy (BAU vs non-BAU) plus
shadow-resource detection. See `billability_data_gap()` for the proposed fix.

Read-only; no existing business logic is modified.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

import pandas as pd

from config.settings import DELIVERY_DEPARTMENT
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)

UTIL_OVER = "OVER"
UTIL_FULL = "FULL"
UTIL_PARTIAL = "PARTIAL"
UTIL_BENCH = "BENCH"


@dataclass
class AllocationSummary:
    """Aggregate counts for the allocation report header."""
    as_of: date
    delivery_employees: int
    over_allocated: int
    fully_utilised: int
    partially_available: int
    on_bench: int
    ending_within_30d: int
    ending_within_60d: int
    shadow_pairs: int
    shadow_employees: int


class AllocationReportIntelligence:
    """
    Builds the current-state allocation report (per-employee) and shadow-resource
    detection from validated allocation + timesheet data.

    Usage:
        ar = AllocationReportIntelligence(engine, supply)
        df = ar.employee_report()
        summary = ar.summary()
        shadow = ar.shadow_resources()
    """

    def __init__(self, engine: TrustEngine, supply: SupplyIntelligence) -> None:
        self._engine = engine
        self._supply = supply
        self._report_df: pd.DataFrame | None = None
        self._shadow_df: pd.DataFrame | None = None

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def employee_report(self, as_of: date | None = None) -> pd.DataFrame:
        """
        One row per Delivery employee: utilisation band, FTE, project count,
        next free date, billability class.
        """
        if self._report_df is not None:
            return self._report_df.copy()

        as_of = as_of or date.today()
        cap = self._supply.get_capacity_df()
        cap = cap[cap["department"] == DELIVERY_DEPARTMENT].copy()

        next_free = self._next_free_date_by_employee()
        today_ts = pd.Timestamp(as_of)

        def band(row) -> str:
            if row["active_project_count"] == 0:
                return UTIL_BENCH
            if row["remaining_fte"] < 0:
                return UTIL_OVER
            if row["remaining_fte"] <= 10:
                return UTIL_FULL
            return UTIL_PARTIAL

        cap["utilisation_band"] = cap.apply(band, axis=1)
        cap["utilisation_pct"] = cap["total_allocated_fte"].round(0)
        cap = cap.merge(next_free, on="employee_id", how="left")
        cap["days_to_free"] = (
            (pd.to_datetime(cap["next_free_date"]) - today_ts).dt.days
        )

        def billability(row) -> str:
            if row["utilisation_band"] == UTIL_BENCH:
                return "available"
            return "billable"  # non-BAU current allocation = billable proxy

        cap["billability"] = cap.apply(billability, axis=1)

        out = cap[[
            "employee_id", "job_name", "coe", "location",
            "active_project_count", "utilisation_pct", "remaining_fte",
            "utilisation_band", "next_free_date", "days_to_free",
            "billability", "is_resigning",
        ]].copy()
        out = out.sort_values(
            ["utilisation_band", "utilisation_pct"], ascending=[True, False]
        ).reset_index(drop=True)

        self._report_df = out
        return out.copy()

    def summary(self, as_of: date | None = None) -> AllocationSummary:
        as_of = as_of or date.today()
        df = self.employee_report(as_of)
        shadow = self.shadow_resources()
        return AllocationSummary(
            as_of=as_of,
            delivery_employees=len(df),
            over_allocated=int((df["utilisation_band"] == UTIL_OVER).sum()),
            fully_utilised=int((df["utilisation_band"] == UTIL_FULL).sum()),
            partially_available=int((df["utilisation_band"] == UTIL_PARTIAL).sum()),
            on_bench=int((df["utilisation_band"] == UTIL_BENCH).sum()),
            ending_within_30d=int(((df["days_to_free"] >= 0) & (df["days_to_free"] <= 30)).sum()),
            ending_within_60d=int(((df["days_to_free"] >= 0) & (df["days_to_free"] <= 60)).sum()),
            shadow_pairs=len(shadow),
            shadow_employees=int(shadow["employee_id"].nunique()) if not shadow.empty else 0,
        )

    def shadow_resources(self) -> pd.DataFrame:
        """
        Employees logging timesheet effort on a project they are NOT formally
        allocated to (current, non-BAU). These are 'shadow' resources whose cost
        is invisible to resource planning.
        """
        if self._shadow_df is not None:
            return self._shadow_df.copy()

        alloc = self._engine.get("allocation")
        ts = self._engine.get("timesheet")

        cur = alloc[
            alloc["is_current"].fillna(False)
            & ~alloc["is_bau"].fillna(False)
            & alloc["employee_id"].notna()
        ]
        alloc_pairs = set(
            zip(cur["employee_id"].astype(str), cur["project_id"].astype(str))
        )

        tsp = ts.dropna(subset=["employee_id", "project_id"]).copy()
        tsp["employee_id"] = tsp["employee_id"].astype(str)
        tsp["project_id"] = tsp["project_id"].astype(str)

        # Count timesheet rows per (employee, project) not covered by an allocation.
        grouped = (
            tsp.groupby(["employee_id", "project_id"])
            .size()
            .reset_index(name="timesheet_entries")
        )
        mask = [
            (e, p) not in alloc_pairs
            for e, p in zip(grouped["employee_id"], grouped["project_id"])
        ]
        shadow = grouped[mask].sort_values("timesheet_entries", ascending=False).reset_index(drop=True)

        self._shadow_df = shadow
        logger.info(
            "Allocation report: %d shadow employee-project pairs (%d employees)",
            len(shadow), int(shadow["employee_id"].nunique()) if not shadow.empty else 0,
        )
        return shadow.copy()

    @staticmethod
    def billability_data_gap() -> dict[str, str]:
        """Explicit data-gap disclosure required by the Problem Statement."""
        return {
            "field": "timesheet.is_billable",
            "issue": "100% empty in source — billable vs unbillable hours cannot be measured.",
            "current_proxy": (
                "Billability is approximated structurally: non-BAU current allocations "
                "are treated as billable, BAU as overhead, and timesheet activity without "
                "a matching allocation as shadow (uncosted) effort."
            ),
            "proposed_fix": (
                "Enforce the is_billable flag at timesheet submission (mandatory field) "
                "and back-fill from SOW line items, enabling true cost-recovery reporting."
            ),
        }

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _next_free_date_by_employee(self) -> pd.DataFrame:
        """Earliest current non-BAU allocation end date per employee."""
        alloc = self._engine.get("allocation")
        cur = alloc[
            alloc["is_current"].fillna(False)
            & ~alloc["is_bau"].fillna(False)
            & alloc["employee_id"].notna()
        ].copy()
        if cur.empty:
            return pd.DataFrame(columns=["employee_id", "next_free_date"])

        end = cur["allocated_end_date"]
        if not pd.api.types.is_datetime64_any_dtype(end):
            end = pd.to_datetime(end, errors="coerce", dayfirst=True)
        cur = cur.assign(end_ts=end).dropna(subset=["end_ts"])

        nf = (
            cur.groupby("employee_id")["end_ts"]
            .min()
            .reset_index()
            .rename(columns={"end_ts": "next_free_date"})
        )
        nf["employee_id"] = nf["employee_id"].astype(str)
        return nf
