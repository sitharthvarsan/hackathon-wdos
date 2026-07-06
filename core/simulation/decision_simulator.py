"""
Decision Simulator -- interactive what-if consequence modeling.

Given a tentative assignment (employee X -> demand D), simulates:
- Impact on this employee capacity
- Impact on ALL other demands that compete for this employee
- Revenue/FTE changes
- Bench count changes
- Which demands lose their top candidate

This runs LIVE in the UI -- every selection change triggers a new simulation.
The simulation is pure (no state changes) -- it only models consequences.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from core.demand.demand_intelligence import DemandIntelligence
from core.ports import DecisionRecommendation, DemandRecord, EmployeeSnapshot
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


@dataclass
class DemandImpact:
    """How an assignment affects a specific demand."""
    demand_id: str
    project_name: str
    confidence_tier: str
    original_top_candidate: str | None
    loses_top_candidate: bool
    next_best_candidate: str | None
    next_best_score: float


@dataclass
class SimulationResult:
    """Consequence model for assigning employee X to demand D."""
    assigned_employee_id: str
    demand_id: str
    simulated_at: date

    # Capacity impact
    fte_consumed: float
    employee_remaining_fte_after: float
    employee_project_count_after: int

    # Bench impact
    bench_count_before: int
    bench_count_after: int

    # Affected demands (demands that had this employee as top recommendation)
    demands_losing_top_candidate: list[DemandImpact] = field(default_factory=list)

    # Revenue estimate (FTE x probability x assumed_daily_rate)
    estimated_revenue_fte_weeks: float = 0.0

    # Risk flags
    employee_over_allocated_after: bool = False
    employee_is_resigning: bool = False

    @property
    def bench_delta(self) -> int:
        return self.bench_count_after - self.bench_count_before


class DecisionSimulator:
    """
    Simulates consequences of a proposed employee-demand assignment.

    Usage:
        sim = DecisionSimulator(engine, supply, demand)
        result = sim.simulate("EMP917", "DEMAND_0006", recommendations_cache)
    """

    def __init__(
        self,
        engine: TrustEngine,
        supply: SupplyIntelligence,
        demand: DemandIntelligence,
    ) -> None:
        self._engine = engine
        self._supply = supply
        self._demand = demand

    def simulate(
        self,
        employee_id: str,
        demand_id: str,
        all_recommendations: dict[str, list[DecisionRecommendation]] | None = None,
    ) -> SimulationResult:
        """
        Model consequences of assigning employee_id to demand_id.

        all_recommendations: pre-computed {demand_id: [ranked recommendations]}
                             If provided, used to identify which demands lose their
                             top candidate when this employee is assigned elsewhere.
        """
        emp = self._supply.get_employee(employee_id)
        demand = self._demand.get_demand(demand_id)
        snap = self._supply.get_snapshot()

        if emp is None or demand is None:
            logger.warning("Simulate called with unknown employee or demand: %s, %s",
                           employee_id, demand_id)
            return self._empty_result(employee_id, demand_id)

        fte_consumed = min(demand.fte_required, emp.remaining_fte)
        remaining_after = emp.remaining_fte - fte_consumed
        projects_after = emp.active_project_count + 1

        # Was this employee on bench? If so, bench count drops
        was_bench = (emp.active_project_count == 0 and emp.department == "Delivery")
        bench_after = snap.bench_count - (1 if was_bench else 0)

        # Which other demands lose this employee as their top candidate?
        demands_losing: list[DemandImpact] = []
        if all_recommendations:
            for d_id, recs in all_recommendations.items():
                if d_id == demand_id or not recs:
                    continue
                if recs[0].employee_id == employee_id:
                    d_rec = self._demand.get_demand(d_id)
                    next_best = recs[1] if len(recs) > 1 else None
                    impact = DemandImpact(
                        demand_id=d_id,
                        project_name=d_rec.project_name if d_rec else d_id,
                        confidence_tier=d_rec.confidence_tier if d_rec else "UNKNOWN",
                        original_top_candidate=employee_id,
                        loses_top_candidate=True,
                        next_best_candidate=next_best.employee_id if next_best else None,
                        next_best_score=next_best.composite_score if next_best else 0.0,
                    )
                    demands_losing.append(impact)

        # Revenue estimate: FTE weeks = (fte_required/100) x number_of_weeks.
        # Uses the pipeline's real "Number of Weeks" when present; 8-week default
        # only when the demand does not specify a duration.
        weeks = float(demand.duration_weeks) if getattr(demand, "duration_weeks", None) else 8.0
        revenue_fte_weeks = (demand.fte_required / 100.0) * weeks * demand.probability

        return SimulationResult(
            assigned_employee_id=employee_id,
            demand_id=demand_id,
            simulated_at=date.today(),
            fte_consumed=fte_consumed,
            employee_remaining_fte_after=remaining_after,
            employee_project_count_after=projects_after,
            bench_count_before=snap.bench_count,
            bench_count_after=bench_after,
            demands_losing_top_candidate=demands_losing,
            estimated_revenue_fte_weeks=revenue_fte_weeks,
            employee_over_allocated_after=(remaining_after < 0),
            employee_is_resigning=emp.is_resigning,
        )

    def simulate_all_candidates(
        self,
        demand_id: str,
        candidates: list[DecisionRecommendation],
        all_recommendations: dict[str, list[DecisionRecommendation]] | None = None,
    ) -> dict[str, SimulationResult]:
        """Simulate all candidate assignments for a demand (for comparison view)."""
        results: dict[str, SimulationResult] = {}
        for rec in candidates:
            results[rec.employee_id] = self.simulate(
                rec.employee_id, demand_id, all_recommendations
            )
        return results

    def _empty_result(self, employee_id: str, demand_id: str) -> SimulationResult:
        snap = self._supply.get_snapshot()
        return SimulationResult(
            assigned_employee_id=employee_id,
            demand_id=demand_id,
            simulated_at=date.today(),
            fte_consumed=0.0,
            employee_remaining_fte_after=0.0,
            employee_project_count_after=0,
            bench_count_before=snap.bench_count,
            bench_count_after=snap.bench_count,
        )
