"""
Project Health & Efficiency Intelligence -- Problem Statement Use Case 1b.

Surfaces the three project-level signals the RMG team must act on, with a
specific decision attached to each:

  OVERRUNNING   Project end date has passed but staff are still allocated.
                Decision: confirm extension + re-baseline, or close and release.
  RAMP_DOWN     Project ends within the ramp-down window (default 30 days) and
                still carries allocations.
                Decision: pre-plan redeployment of the FTE about to be released.
  DELIVERY_RISK Latest Weekly Status Report shows AMBER/RED on any dimension
                (scope, schedule, quality, csat, team).
                Decision: intervene early on the specific failing dimension.

All signals are derived from validated data only; no business logic from the
recommendation/forecast engines is modified. Read-only.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)

# Ramp-down window: a project ending within this many days is releasing capacity.
RAMP_DOWN_WINDOW_DAYS = 30
# Overrunning beyond this many days is escalated to CRITICAL.
OVERRUN_CRITICAL_DAYS = 30
# RAG dimensions tracked in the Weekly Status Report.
WSR_DIMENSIONS = ("scope_status", "schedule_status", "quality_status",
                  "csat_status", "team_status")
# How many recent reported weeks to scan for distress. The latest single week is
# usually NO_COLOR (not yet reported) for active projects, so we look at the worst
# status across the recent window to catch projects that have shown recent risk.
WSR_RECENT_WEEKS = 8
_RAG_RANK = {"RED": 3, "AMBER": 2, "GREEN": 1, "NO_COLOR": 0}


@dataclass
class ProjectHealthItem:
    """A single project flagged for RM attention, with the decision it enables."""
    project_id: str
    client_id: str
    project_type: str
    category: str               # OVERRUNNING | RAMP_DOWN | DELIVERY_RISK
    severity: str               # CRITICAL | HIGH | MEDIUM
    end_date: date | None
    days_delta: int             # <0 = days overdue; >0 = days until end
    headcount: int              # employees currently allocated (non-BAU)
    total_fte: float            # sum of allocation_by_percentage
    wsr_flags: list[str] = field(default_factory=list)   # e.g. ["schedule:RED"]
    description: str = ""
    decision: str = ""          # the specific action this signal enables


@dataclass
class ProjectHealthReport:
    """Consolidated project-health assessment."""
    as_of: date
    overrunning: list[ProjectHealthItem] = field(default_factory=list)
    ramp_down: list[ProjectHealthItem] = field(default_factory=list)
    delivery_risk: list[ProjectHealthItem] = field(default_factory=list)

    @property
    def all_items(self) -> list[ProjectHealthItem]:
        return self.overrunning + self.ramp_down + self.delivery_risk

    @property
    def fte_releasing_soon(self) -> float:
        """Total FTE that ramp-down projects will release."""
        return round(sum(i.total_fte for i in self.ramp_down), 1)

    @property
    def headcount_releasing_soon(self) -> int:
        return sum(i.headcount for i in self.ramp_down)

    def summary(self) -> dict[str, int]:
        return {
            "overrunning": len(self.overrunning),
            "ramp_down": len(self.ramp_down),
            "delivery_risk": len(self.delivery_risk),
        }


class ProjectHealthIntelligence:
    """
    Scans active projects for overrun, ramp-down, and delivery-risk signals.

    Usage:
        ph = ProjectHealthIntelligence(engine)
        report = ph.assess()
        for item in report.overrunning: ...
    """

    def __init__(self, engine: TrustEngine) -> None:
        self._engine = engine

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def assess(self, as_of: date | None = None) -> ProjectHealthReport:
        as_of = as_of or date.today()
        report = ProjectHealthReport(as_of=as_of)

        alloc_agg = self._current_allocation_by_project()
        proj = self._active_projects()
        wsr_recent = self._recent_wsr_by_project(set(alloc_agg.keys()))

        today_ts = pd.Timestamp(as_of)

        for row in proj.itertuples(index=False):
            pid = str(row.project_id)
            agg = alloc_agg.get(pid)
            if agg is None:
                continue  # no current non-BAU staff -> not an active concern
            end = row.end_ts
            if pd.isna(end):
                continue
            days_delta = int((end - today_ts).days)
            flags = wsr_recent.get(pid, [])

            client = str(row.client_id) if pd.notna(row.client_id) else "Unknown"
            ptype = str(row.type_of_project) if pd.notna(row.type_of_project) else "Unknown"
            end_date = end.date()

            if days_delta < 0:
                severity = "CRITICAL" if abs(days_delta) >= OVERRUN_CRITICAL_DAYS else "HIGH"
                report.overrunning.append(ProjectHealthItem(
                    project_id=pid, client_id=client, project_type=ptype,
                    category="OVERRUNNING", severity=severity, end_date=end_date,
                    days_delta=days_delta, headcount=agg["headcount"],
                    total_fte=agg["fte"], wsr_flags=flags,
                    description=(
                        f"Ran {abs(days_delta)} days past planned end with "
                        f"{agg['headcount']} staff ({agg['fte']:.0f}% FTE) still allocated."
                    ),
                    decision=(
                        "Confirm extension and re-baseline the SOW, or close the project "
                        "to release locked capacity."
                    ),
                ))
            elif days_delta <= RAMP_DOWN_WINDOW_DAYS:
                report.ramp_down.append(ProjectHealthItem(
                    project_id=pid, client_id=client, project_type=ptype,
                    category="RAMP_DOWN", severity="MEDIUM", end_date=end_date,
                    days_delta=days_delta, headcount=agg["headcount"],
                    total_fte=agg["fte"], wsr_flags=flags,
                    description=(
                        f"Ends in {days_delta} days, releasing {agg['headcount']} staff "
                        f"({agg['fte']:.0f}% FTE)."
                    ),
                    decision=(
                        "Pre-plan redeployment of the releasing capacity into confirmed "
                        "pipeline demand before it hits the bench."
                    ),
                ))

            # Delivery risk is independent of the timeline category above.
            if flags:
                severity = "CRITICAL" if any(f.endswith("RED") for f in flags) else "HIGH"
                report.delivery_risk.append(ProjectHealthItem(
                    project_id=pid, client_id=client, project_type=ptype,
                    category="DELIVERY_RISK", severity=severity, end_date=end_date,
                    days_delta=days_delta, headcount=agg["headcount"],
                    total_fte=agg["fte"], wsr_flags=flags,
                    description=(
                        f"Latest weekly status flags {', '.join(flags)} "
                        f"({agg['headcount']} staff allocated)."
                    ),
                    decision=(
                        "Intervene on the failing dimension now — escalate before it "
                        "becomes an escalation or churn event."
                    ),
                ))

        # Most urgent first within each list.
        report.overrunning.sort(key=lambda i: i.days_delta)
        report.ramp_down.sort(key=lambda i: i.days_delta)
        report.delivery_risk.sort(key=lambda i: (0 if i.severity == "CRITICAL" else 1, -i.total_fte))

        logger.info(
            "Project health: %d overrunning | %d ramp-down | %d delivery-risk",
            len(report.overrunning), len(report.ramp_down), len(report.delivery_risk),
        )
        return report

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _current_allocation_by_project(self) -> dict[str, dict]:
        """Headcount + total FTE of current non-BAU allocations, per project."""
        alloc = self._engine.get("allocation")
        cur = alloc[
            alloc["is_current"].fillna(False)
            & ~alloc["is_bau"].fillna(False)
            & alloc["employee_id"].notna()
        ]
        out: dict[str, dict] = {}
        if cur.empty:
            return out
        grouped = cur.groupby("project_id").agg(
            headcount=("employee_id", "nunique"),
            fte=("allocation_by_percentage", "sum"),
        )
        for pid, r in grouped.iterrows():
            out[str(pid)] = {"headcount": int(r["headcount"]), "fte": float(r["fte"])}
        return out

    def _active_projects(self) -> pd.DataFrame:
        """Non-BAU, non-sentinel projects with a parsed end timestamp."""
        proj = self._engine.get("project")
        df = proj[
            ~proj["is_bau"].fillna(False)
            & ~proj["is_sentinel_end"].fillna(False)
        ].copy()
        df["end_ts"] = self._to_ts(df["project_end_date"])
        return df

    def _recent_wsr_by_project(self, project_ids: set[str]) -> dict[str, list[str]]:
        """
        Worst RAG status per dimension over the most recent WSR_RECENT_WEEKS
        reported weeks, per project. Returns ['schedule:RED', 'csat:AMBER', ...].

        The single latest week is usually NO_COLOR (not yet reported) for active
        projects, so the worst recent status is the honest distress signal.
        """
        wsr = self._engine.get("wsr")
        if wsr.empty or "project_id_clean" not in wsr.columns:
            return {}
        w = wsr.copy()
        w["pid"] = w["project_id_clean"].astype(str)
        w = w[w["pid"].isin(project_ids)]
        if w.empty:
            return {}
        w["wk"] = self._to_ts(w["week_start_date"])
        w = w.dropna(subset=["pid"]).sort_values("wk")

        out: dict[str, list[str]] = {}
        for pid, group in w.groupby("pid"):
            recent = group.tail(WSR_RECENT_WEEKS)
            flags: list[str] = []
            for dim in WSR_DIMENSIONS:
                statuses = [str(v).strip().upper() for v in recent[dim].tolist()]
                worst = max(statuses, key=lambda s: _RAG_RANK.get(s, 0)) if statuses else "NO_COLOR"
                if worst in ("RED", "AMBER"):
                    flags.append(f"{dim.replace('_status', '')}:{worst}")
            if flags:
                flags.sort(key=lambda f: 0 if f.endswith("RED") else 1)
                out[str(pid)] = flags
        return out

    @staticmethod
    def _to_ts(series: pd.Series) -> pd.Series:
        """Robust datetime parse; source dates are DD-MM-YYYY."""
        if pd.api.types.is_datetime64_any_dtype(series):
            return series
        return pd.to_datetime(series, errors="coerce", dayfirst=True)
