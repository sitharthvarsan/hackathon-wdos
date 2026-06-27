"""
Risk Intelligence -- concentration, burnout, SPE, and resignation risk.

Risk categories:
  CONCENTRATION: single client or project holds >30% of delivery capacity
  BURNOUT:       employees on 3+ concurrent projects (fragmentation risk)
  SPE:           Single Point of Exposure -- a project where 1 employee
                 has the only assessed skills (if they leave, we lose the project)
  RESIGNATION:   employees with resignation date carrying active projects
  OVER_ALLOCATION: employees with negative remaining FTE
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from config.settings import (
    CLIENT_CONCENTRATION_CRITICAL,
    CLIENT_CONCENTRATION_WARN,
    DELIVERY_DEPARTMENT,
)
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


@dataclass
class RiskItem:
    """A single identified risk."""
    risk_type: str              # CONCENTRATION | BURNOUT | SPE | RESIGNATION | OVER_ALLOCATION
    severity: str               # CRITICAL | HIGH | MEDIUM
    entity: str                 # Employee ID, project ID, or client ID
    entity_type: str            # EMPLOYEE | PROJECT | CLIENT
    description: str
    affected_employees: list[str] = field(default_factory=list)
    affected_projects: list[str] = field(default_factory=list)
    metric: float = 0.0


@dataclass
class RiskReport:
    """Full risk assessment output."""
    as_of: date
    items: list[RiskItem] = field(default_factory=list)

    @property
    def critical(self) -> list[RiskItem]:
        return [r for r in self.items if r.severity == "CRITICAL"]

    @property
    def high(self) -> list[RiskItem]:
        return [r for r in self.items if r.severity == "HIGH"]

    def by_type(self, risk_type: str) -> list[RiskItem]:
        return [r for r in self.items if r.risk_type == risk_type]

    def summary(self) -> dict[str, int]:
        types = ["CONCENTRATION", "BURNOUT", "SPE", "RESIGNATION", "OVER_ALLOCATION"]
        return {t: len(self.by_type(t)) for t in types}


class RiskIntelligence:
    """
    Scans the workforce for structural risks.

    Usage:
        risk = RiskIntelligence(engine, supply)
        report = risk.assess()
        burnout = report.by_type("BURNOUT")
    """

    def __init__(self, engine: TrustEngine, supply: SupplyIntelligence) -> None:
        self._engine = engine
        self._supply = supply

    def assess(self, as_of: date | None = None) -> RiskReport:
        """Run all risk assessments and return consolidated report."""
        as_of = as_of or date.today()
        report = RiskReport(as_of=as_of)

        report.items.extend(self._assess_burnout())
        report.items.extend(self._assess_over_allocation())
        report.items.extend(self._assess_resignation())
        report.items.extend(self._assess_concentration())
        report.items.extend(self._assess_spe())

        logger.info(
            "Risk report: %d items | CRITICAL=%d HIGH=%d",
            len(report.items),
            len(report.critical),
            len(report.high),
        )
        return report

    # ------------------------------------------------------------------
    # Individual risk assessors
    # ------------------------------------------------------------------

    def _assess_burnout(self) -> list[RiskItem]:
        """Employees on 3+ concurrent projects = fragmentation / burnout risk."""
        cap_df = self._supply.get_capacity_df()
        delivery = cap_df[cap_df["department"] == DELIVERY_DEPARTMENT]
        at_risk = delivery[delivery["active_project_count"] >= 3]

        items: list[RiskItem] = []
        for row in at_risk.itertuples(index=False):
            severity = "CRITICAL" if row.active_project_count >= 5 else "HIGH"
            items.append(RiskItem(
                risk_type="BURNOUT",
                severity=severity,
                entity=str(row.employee_id),
                entity_type="EMPLOYEE",
                description=(
                    f"Employee {row.employee_id} ({row.job_name}) is on "
                    f"{row.active_project_count} concurrent projects "
                    f"({row.total_allocated_fte:.0f}% FTE allocated)"
                ),
                affected_employees=[str(row.employee_id)],
                metric=float(row.active_project_count),
            ))
        logger.info("Burnout risk: %d employees", len(items))
        return items

    def _assess_over_allocation(self) -> list[RiskItem]:
        """Employees with negative remaining FTE."""
        cap_df = self._supply.get_capacity_df()
        over = cap_df[cap_df["remaining_fte"] < 0]

        items: list[RiskItem] = []
        for row in over.itertuples(index=False):
            excess = abs(float(row.remaining_fte))
            severity = "CRITICAL" if excess > 50 else "HIGH"
            items.append(RiskItem(
                risk_type="OVER_ALLOCATION",
                severity=severity,
                entity=str(row.employee_id),
                entity_type="EMPLOYEE",
                description=(
                    f"Employee {row.employee_id} over-allocated by {excess:.0f}% FTE "
                    f"({row.active_project_count} projects)"
                ),
                affected_employees=[str(row.employee_id)],
                metric=excess,
            ))
        logger.info("Over-allocation risk: %d employees", len(items))
        return items

    def _assess_resignation(self) -> list[RiskItem]:
        """Resigning employees carrying active non-BAU projects."""
        alloc_df = self._engine.get("allocation")
        emp_df = self._engine.get("employee")

        resigning_ids = set(
            emp_df.loc[emp_df["is_resigning"], "employee_id"].astype(str)
        )
        active_non_bau = alloc_df[
            alloc_df["is_current"].fillna(False)
            & ~alloc_df["is_bau"].fillna(False)
            & alloc_df["employee_id"].notna()
        ]

        resigning_with_projects = active_non_bau[
            active_non_bau["employee_id"].isin(resigning_ids)
        ]
        affected_ids = set(resigning_with_projects["employee_id"].astype(str).tolist())

        items: list[RiskItem] = []
        for emp_id in affected_ids:
            projects = set(
                resigning_with_projects.loc[
                    resigning_with_projects["employee_id"] == emp_id, "project_id"
                ].astype(str).tolist()
            )
            items.append(RiskItem(
                risk_type="RESIGNATION",
                severity="HIGH",
                entity=emp_id,
                entity_type="EMPLOYEE",
                description=(
                    f"Resigning employee {emp_id} is carrying {len(projects)} active project(s). "
                    "Succession planning required."
                ),
                affected_employees=[emp_id],
                affected_projects=list(projects),
                metric=float(len(projects)),
            ))
        logger.info("Resignation risk: %d employees with active projects", len(items))
        return items

    def _assess_concentration(self) -> list[RiskItem]:
        """COE concentration: >30% of delivery capacity in one COE."""
        cap_df = self._supply.get_capacity_df()
        delivery = cap_df[cap_df["department"] == DELIVERY_DEPARTMENT]
        total = len(delivery)
        if total == 0:
            return []

        items: list[RiskItem] = []
        for coe, group in delivery.groupby("coe"):
            pct = len(group) / total
            if pct >= CLIENT_CONCENTRATION_CRITICAL:
                items.append(RiskItem(
                    risk_type="CONCENTRATION",
                    severity="CRITICAL",
                    entity=str(coe),
                    entity_type="COE",
                    description=(
                        f"COE '{coe}' has {pct:.1%} of delivery capacity "
                        f"({len(group)} of {total} employees) -- exceeds {CLIENT_CONCENTRATION_CRITICAL:.0%} threshold"
                    ),
                    metric=pct,
                ))
            elif pct >= CLIENT_CONCENTRATION_WARN:
                items.append(RiskItem(
                    risk_type="CONCENTRATION",
                    severity="HIGH",
                    entity=str(coe),
                    entity_type="COE",
                    description=(
                        f"COE '{coe}' has {pct:.1%} of delivery capacity "
                        f"({len(group)} of {total} employees)"
                    ),
                    metric=pct,
                ))
        return items

    def _assess_spe(self) -> list[RiskItem]:
        """
        Single Point of Exposure: projects where only 1 assessed employee
        has the relevant COE skills. If they leave, the project has no backup.

        Approximation: for each non-BAU current project, how many Delivery
        employees in the required COE have assessed skills (Track A)?
        """
        alloc_df = self._engine.get("allocation")
        skill_df = self._engine.get("skill")
        active = alloc_df[
            alloc_df["is_current"].fillna(False)
            & ~alloc_df["is_bau"].fillna(False)
        ]
        if active.empty:
            return []

        track_a_ids = set(
            skill_df["employee_id"].dropna().astype(str).unique()
        ) if "employee_id" in skill_df.columns else set()

        # Projects with only 1 Track A employee
        items: list[RiskItem] = []
        for pid, group in active.groupby("project_id"):
            filled = group.dropna(subset=["employee_id"])
            track_a_on_project = filled["employee_id"].isin(track_a_ids).sum()
            if track_a_on_project == 1:
                emp_id = str(
                    filled.loc[filled["employee_id"].isin(track_a_ids), "employee_id"].iloc[0]
                )
                items.append(RiskItem(
                    risk_type="SPE",
                    severity="MEDIUM",
                    entity=str(pid),
                    entity_type="PROJECT",
                    description=(
                        f"Project {pid} has only 1 assessed skills employee ({emp_id}). "
                        "Single point of expertise exposure."
                    ),
                    affected_employees=[emp_id],
                    affected_projects=[str(pid)],
                    metric=1.0,
                ))

        logger.info("SPE risk: %d projects with single assessed employee", len(items))
        return items
