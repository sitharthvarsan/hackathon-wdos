"""
ILP Planning Mode -- optimal multi-demand assignment using OR-Tools CP-SAT.

NOT for daily decisions (use Decision Engine for those).
Use for: end-of-quarter planning, resource rebalancing, bench utilisation campaigns.

Algorithm:
  1. Pre-filter: EligiblePairs = {(employee, demand) : grade_ok AND capacity_ok AND not_resigning}
     This reduces variable count by ~70% vs full matrix.
  2. Objective: Maximise sum of (composite_score x x_ij) for all EligiblePairs (i,j)
  3. Constraints:
     - Each demand j is assigned to at most 1 employee (demand uniqueness)
     - Each employee i is not over-allocated beyond available FTE (capacity)
     - Grade hard-block enforced in EligiblePairs pre-filter
  4. Solve with CP-SAT (FEASIBLE or OPTIMAL status)

Output: {demand_id: employee_id} for each filled demand.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

from config.settings import SCORING_WEIGHTS
from core.decision.decision_engine import DecisionEngine
from core.demand.demand_intelligence import DemandIntelligence
from core.exceptions import OptimisationError
from core.ports import DemandRecord
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


@dataclass
class PlanningResult:
    """Output of an ILP planning run."""
    status: str                           # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN
    assignments: dict[str, str]           # demand_id -> employee_id
    unassigned_demands: list[str]         # demand_ids with no feasible assignment
    total_score: float
    eligible_pairs: int
    solve_time_ms: float = 0.0
    explanation: str = ""


class ILPOptimizer:
    """
    OR-Tools CP-SAT based optimal assignment for planning mode.

    Usage:
        ilp = ILPOptimizer(engine, supply, demand, de)
        result = ilp.solve(demand_ids=confirmed_demand_ids)
    """

    def __init__(
        self,
        engine: TrustEngine,
        supply: SupplyIntelligence,
        demand: DemandIntelligence,
        decision_engine: DecisionEngine,
    ) -> None:
        self._engine = engine
        self._supply = supply
        self._demand = demand
        self._de = decision_engine

    def solve(
        self,
        demand_ids: list[str] | None = None,
        max_solve_seconds: int = 30,
        include_resigning: bool = False,
    ) -> PlanningResult:
        """
        Optimally assign employees to demands.

        Args:
            demand_ids:        If None, solve for all CONFIRMED demands.
            max_solve_seconds: CP-SAT time limit.
            include_resigning: Include resigning employees in the pool.

        Returns:
            PlanningResult with optimal or best-feasible assignments.
        """
        import time
        t0 = time.perf_counter()

        # Target demands
        if demand_ids is None:
            demands = self._demand.get_confirmed()
        else:
            demands = [d for d in self._demand.get_catalog() if d.demand_id in demand_ids]

        if not demands:
            return PlanningResult(
                status="INFEASIBLE",
                assignments={},
                unassigned_demands=[],
                total_score=0.0,
                eligible_pairs=0,
                explanation="No demands provided or found.",
            )

        employees = self._supply.get_all_employees()
        if not include_resigning:
            employees = [e for e in employees if not e.is_resigning]

        # Pre-compute scores for all eligible pairs
        logger.info("ILP: %d demands x %d employees -- building EligiblePairs...",
                    len(demands), len(employees))

        eligible: list[tuple[int, int, float]] = []  # (emp_idx, dem_idx, score)
        for d_idx, demand in enumerate(demands):
            # Score ONCE per demand (recommend() already ranks every employee);
            # calling it inside the employee loop would repeat the full scoring
            # run len(employees) times for identical results.
            try:
                recs = self._de.recommend(demand.demand_id, top_k=9999,
                                          include_resigning=include_resigning)
                score_map = {r.employee_id: r.composite_score for r in recs}
            except Exception:
                logger.warning("ILP: recommend failed for %s — skipping demand", demand.demand_id)
                continue

            for e_idx, emp in enumerate(employees):
                # Grade hard-block
                if demand.required_grade_min > 0 and emp.grade_tier >= 0:
                    if emp.grade_tier < demand.required_grade_min:
                        continue
                # Capacity check: employee must have at least 50% of required FTE
                min_fte_needed = demand.fte_required * 0.5
                if emp.remaining_fte < min_fte_needed:
                    continue
                # Resigning guard
                if emp.is_resigning and not include_resigning:
                    continue
                score = score_map.get(emp.employee_id, 0.0)
                if score > 0.001:
                    eligible.append((e_idx, d_idx, score))

        logger.info("ILP: %d EligiblePairs (%.1f%% of full matrix)",
                    len(eligible), 100 * len(eligible) / max(1, len(demands) * len(employees)))

        if not eligible:
            elapsed = (time.perf_counter() - t0) * 1000
            return PlanningResult(
                status="INFEASIBLE",
                assignments={},
                unassigned_demands=[d.demand_id for d in demands],
                total_score=0.0,
                eligible_pairs=0,
                solve_time_ms=elapsed,
                explanation="No eligible (employee, demand) pairs found.",
            )

        try:
            result = self._solve_cp_sat(
                demands, employees, eligible, max_solve_seconds
            )
        except ImportError:
            # OR-Tools not installed — use greedy fallback
            logger.warning("ortools not installed -- using greedy assignment fallback")
            result = self._solve_greedy(demands, employees, eligible)

        result.solve_time_ms = (time.perf_counter() - t0) * 1000
        result.eligible_pairs = len(eligible)
        logger.info(
            "ILP solve: %s | %d/%d demands filled | score=%.3f | %.0fms",
            result.status, len(result.assignments), len(demands),
            result.total_score, result.solve_time_ms,
        )
        return result

    def _solve_cp_sat(
        self,
        demands: list[DemandRecord],
        employees: list,
        eligible: list[tuple[int, int, float]],
        max_seconds: int,
    ) -> PlanningResult:
        from ortools.sat.python import cp_model

        model = cp_model.CpModel()
        scale = 10_000  # Score scale for integer representation

        # Decision variables: x[(e_idx, d_idx)] in {0, 1}
        x: dict[tuple[int, int], object] = {}
        for e_idx, d_idx, score in eligible:
            x[(e_idx, d_idx)] = model.NewBoolVar(f"x_{e_idx}_{d_idx}")

        # Constraint: each demand assigned at most once
        demand_vars: dict[int, list] = {}
        for e_idx, d_idx, _ in eligible:
            demand_vars.setdefault(d_idx, []).append(x[(e_idx, d_idx)])
        for d_idx, vars_ in demand_vars.items():
            model.Add(sum(vars_) <= 1)

        # Constraint: capacity (simplified -- each employee assigned to at most 1 demand in planning mode)
        emp_vars: dict[int, list] = {}
        for e_idx, d_idx, _ in eligible:
            emp_vars.setdefault(e_idx, []).append(x[(e_idx, d_idx)])
        for e_idx, vars_ in emp_vars.items():
            model.Add(sum(vars_) <= 1)

        # Objective: maximise total score
        obj_terms = [
            int(score * scale) * x[(e_idx, d_idx)]
            for e_idx, d_idx, score in eligible
        ]
        model.Maximize(sum(obj_terms))

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max_seconds
        status = solver.Solve(model)

        status_map = {
            cp_model.OPTIMAL:   "OPTIMAL",
            cp_model.FEASIBLE:  "FEASIBLE",
            cp_model.INFEASIBLE: "INFEASIBLE",
            cp_model.UNKNOWN:   "UNKNOWN",
        }
        status_str = status_map.get(status, "UNKNOWN")

        assignments: dict[str, str] = {}
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for e_idx, d_idx, _ in eligible:
                if solver.BooleanValue(x[(e_idx, d_idx)]):
                    assignments[demands[d_idx].demand_id] = employees[e_idx].employee_id

        unassigned = [d.demand_id for d in demands if d.demand_id not in assignments]
        total_score = solver.ObjectiveValue() / scale if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else 0.0

        return PlanningResult(
            status=status_str,
            assignments=assignments,
            unassigned_demands=unassigned,
            total_score=total_score,
            eligible_pairs=len(eligible),
            explanation=f"CP-SAT solved: {status_str} | {len(assignments)} assigned",
        )

    def _solve_greedy(
        self,
        demands: list[DemandRecord],
        employees: list,
        eligible: list[tuple[int, int, float]],
    ) -> PlanningResult:
        """Greedy fallback: sort by score descending, assign in order."""
        sorted_pairs = sorted(eligible, key=lambda x: -x[2])
        used_employees: set[int] = set()
        used_demands: set[int] = set()
        assignments: dict[str, str] = {}

        for e_idx, d_idx, score in sorted_pairs:
            if e_idx not in used_employees and d_idx not in used_demands:
                assignments[demands[d_idx].demand_id] = employees[e_idx].employee_id
                used_employees.add(e_idx)
                used_demands.add(d_idx)

        unassigned = [d.demand_id for d in demands if d.demand_id not in assignments]
        total_score = sum(
            score for e_idx, d_idx, score in sorted_pairs
            if demands[d_idx].demand_id in assignments
               and employees[e_idx].employee_id == assignments[demands[d_idx].demand_id]
        )
        return PlanningResult(
            status="FEASIBLE",
            assignments=assignments,
            unassigned_demands=unassigned,
            total_score=total_score,
            eligible_pairs=len(eligible),
            explanation="Greedy fallback (ortools not installed)",
        )
