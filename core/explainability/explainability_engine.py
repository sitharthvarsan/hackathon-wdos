"""
Explainability Engine -- RIS Score, evidence chains, data fingerprint.

RIS (Resourcing Intelligence Score) = 100 x (w_cap*h_capacity + w_dem*h_demand
                                             + w_del*h_delivery + w_pip*h_pipeline)

h_capacity : bench health + over-allocation penalty
h_demand   : confirmed demand coverage ratio + urgency pressure
h_delivery : WSR project health (scope/schedule/quality/team status)
h_pipeline : pipeline diversity + data completeness

Expected value: ~55/100 for this dataset.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd

from config.settings import DAILY_BILLING_RATE_GBP, RIS_LABELS, RIS_WEIGHTS, WORKING_DAYS_PER_WEEK
from core.demand.demand_intelligence import DemandIntelligence
from core.ports import DatasetReport, RISComponents
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)

# WSR status column names in this dataset
WSR_STATUS_COLS = [
    "scope_status", "schedule_status", "quality_status", "csat_status", "team_status"
]
WSR_STATUS_WEIGHTS = {
    "GREEN":    1.0,
    "AMBER":    0.5,
    "RED":      0.0,
    "NO_COLOR": None,   # Exclude from calculation (project not started)
}


class ExplainabilityEngine:
    """
    Computes RIS and produces human-readable explanations.

    Usage:
        expl = ExplainabilityEngine(engine, supply, demand)
        ris = expl.compute_ris()
        fingerprint = expl.data_fingerprint()
        cost = expl.cost_of_indecision()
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

    # ------------------------------------------------------------------
    # RIS
    # ------------------------------------------------------------------

    def compute_ris(self, as_of: date | None = None) -> RISComponents:
        """Compute Resourcing Intelligence Score and its components."""
        as_of = as_of or date.today()

        h_cap = self._compute_h_capacity()
        h_dem = self._compute_h_demand()
        h_del = self._compute_h_delivery()
        h_pip = self._compute_h_pipeline()

        w = RIS_WEIGHTS
        ris_score = round(
            100.0 * (
                w["capacity"] * h_cap
                + w["demand"] * h_dem
                + w["delivery"] * h_del
                + w["pipeline"] * h_pip
            ),
            1,
        )

        label = next(
            (lbl for threshold, lbl in sorted(RIS_LABELS, key=lambda x: -x[0])
             if ris_score >= threshold),
            "CRITICAL",
        )

        logger.info(
            "RIS: %.1f/100 (%s) | h_cap=%.3f h_dem=%.3f h_del=%.3f h_pip=%.3f",
            ris_score, label, h_cap, h_dem, h_del, h_pip,
        )

        return RISComponents(
            h_capacity=round(h_cap, 4),
            h_demand=round(h_dem, 4),
            h_delivery=round(h_del, 4),
            h_pipeline=round(h_pip, 4),
            ris_score=ris_score,
            label=label,
            as_of=as_of,
        )

    def _compute_h_capacity(self) -> float:
        """
        Capacity health component.

        Target bench range: 10-20% (below 10 = talent risk, above 25 = cost risk).
        Penalise over-allocation (employees carrying >100% FTE).
        """
        snap = self._supply.get_snapshot()
        bench_rate = snap.bench_rate  # 0.203

        # Bench rate health: sweet spot is 10-20%, ideal = 15%
        # Penalty for being above 25% or below 10%
        if bench_rate < 0.10:
            bench_health = bench_rate / 0.10  # Linear 0->1 from 0 to 10%
        elif bench_rate <= 0.25:
            bench_health = 1.0 - abs(bench_rate - 0.15) / 0.15  # Peak at 15%
        else:
            bench_health = max(0.0, 1.0 - (bench_rate - 0.25) / 0.25)

        # Over-allocation penalty: more than 10% over-allocated = significant risk
        cap_df = snap.employee_capacity
        delivery_cap = cap_df[cap_df["department"] == "Delivery"]
        if len(delivery_cap) == 0:
            over_alloc_rate = 0.0
        else:
            over_alloc_rate = (delivery_cap["remaining_fte"] < 0).mean()

        over_alloc_penalty = max(0.0, 1.0 - over_alloc_rate * 2.0)  # >50% over-alloc -> 0
        return 0.60 * bench_health + 0.40 * over_alloc_penalty

    def _compute_h_demand(self) -> float:
        """
        Demand pressure health.

        Higher when we have FEW confirmed demands relative to capacity.
        Lower when confirmed demands represent high FTE pressure on bench.
        """
        snap = self._supply.get_snapshot()
        stats = self._demand.get_summary_stats()

        confirmed = int(stats.get("confirmed", 0))
        total_demands = int(stats.get("total", 1))
        confirmed_fte = float(stats.get("sow_confirmed_fte", 0))

        # FTE pressure: confirmed demands vs available bench FTE
        bench_fte = snap.bench_count * 100.0  # Each bench person = 100% FTE
        if bench_fte <= 0:
            demand_coverage = 0.0
        else:
            demand_coverage = min(1.0, bench_fte / max(1, confirmed_fte))

        # Urgency: how many overdue demands? (more overdue = worse)
        overdue = int(stats.get("overdue", 0))
        urgency_penalty = max(0.0, 1.0 - (overdue / max(1, total_demands)))

        return 0.50 * demand_coverage + 0.50 * urgency_penalty

    def _compute_h_delivery(self) -> float:
        """
        Delivery health from WSR status columns.
        Uses scope + schedule + quality + team status (each equal weight).
        Ignores NO_COLOR rows (projects not started).
        """
        wsr_df = self._engine.get("wsr")
        scores: list[float] = []

        status_cols = [c for c in WSR_STATUS_COLS if c in wsr_df.columns]
        if not status_cols:
            logger.warning("No WSR status columns found — h_delivery defaulting to 0.5")
            return 0.5

        for col in status_cols:
            col_vals = wsr_df[col].dropna()
            active = col_vals[col_vals != "NO_COLOR"]
            if len(active) == 0:
                continue
            green = (active == "GREEN").sum()
            amber = (active == "AMBER").sum()
            # RED = 0.0, score = weighted average
            col_score = (green * 1.0 + amber * 0.5) / len(active)
            scores.append(col_score)

        if not scores:
            return 0.5
        return float(sum(scores) / len(scores))

    def _compute_h_pipeline(self) -> float:
        """
        Pipeline health: diversity + data completeness.
        Lower when too many demands have unknown COE or low data confidence.
        """
        pip_df = self._engine.get("pipeline")
        n = len(pip_df)
        if n == 0:
            return 0.0

        # Data completeness: fraction with HIGH or MEDIUM data confidence
        if "data_confidence" in pip_df.columns:
            high_conf = pip_df["data_confidence"].isin(["HIGH", "MEDIUM"]).mean()
        else:
            high_conf = 0.5

        # COE diversity: how many COEs are represented?
        if "required_coe" in pip_df.columns:
            unique_coes = pip_df["required_coe"].nunique()
            diversity = min(1.0, unique_coes / 7.0)  # 7 canonical COEs
        else:
            diversity = 0.3

        # Pipeline confidence mix
        if "confidence_tier" in pip_df.columns:
            confirmed_ratio = (pip_df["confidence_tier"] == "CONFIRMED").mean()
            high_ratio = (pip_df["confidence_tier"] == "HIGH").mean()
            pipeline_quality = confirmed_ratio + 0.5 * high_ratio
        else:
            pipeline_quality = 0.3

        return 0.35 * high_conf + 0.35 * pipeline_quality + 0.30 * diversity

    # ------------------------------------------------------------------
    # Data fingerprint
    # ------------------------------------------------------------------

    def data_fingerprint(self, reports: dict[str, DatasetReport]) -> dict[str, Any]:
        """
        Summary of data quality across all 8 datasets.
        Shown in the Executive Dashboard so stakeholders understand data confidence.
        """
        total_rows = sum(r.raw_rows for r in reports.values())
        total_critical = sum(len(r.critical_issues) for r in reports.values())
        total_high = sum(len(r.high_issues) for r in reports.values())

        dataset_summaries = []
        for name, r in reports.items():
            summary = {
                "dataset": name,
                "rows": r.raw_rows,
                "critical": len(r.critical_issues),
                "high": len(r.high_issues),
                "medium": sum(1 for i in r.issues if i.severity == "MEDIUM"),
                "info": sum(1 for i in r.issues if i.severity == "INFO"),
                "overall_status": "CRITICAL" if r.critical_issues else (
                    "HIGH" if r.high_issues else "OK"
                ),
                "known_issues": [i.description for i in r.critical_issues + r.high_issues],
            }
            dataset_summaries.append(summary)

        return {
            "validated_at": reports.get("employee", DatasetReport("", "", 0, 0)).validated_at,
            "total_source_rows": total_rows,
            "datasets": dataset_summaries,
            "overall_critical": total_critical,
            "overall_high": total_high,
            "data_confidence_label": (
                "CRITICAL" if total_critical else ("REVIEW NEEDED" if total_high else "GOOD")
            ),
        }

    # ------------------------------------------------------------------
    # Cost of indecision
    # ------------------------------------------------------------------

    def cost_of_indecision(
        self,
        decided_demand_ids: set[str] | None = None,
        daily_billing_rate: float = DAILY_BILLING_RATE_GBP,
    ) -> dict[str, Any]:
        """
        Revenue at risk from confirmed demands without decisions.

        Every day a CONFIRMED demand has no assigned employee is potential revenue lost.
        This is shown prominently in the Decision Hub header to drive urgency.
        """
        confirmed = self._demand.get_confirmed()
        decided = decided_demand_ids or set()
        undecided = [d for d in confirmed if d.demand_id not in decided]

        total_fte_undecided = sum(d.fte_required for d in undecided)
        # Revenue at risk per week = FTE/100 * working days * daily_rate
        weekly_revenue_at_risk = (total_fte_undecided / 100.0) * WORKING_DAYS_PER_WEEK * daily_billing_rate

        return {
            "confirmed_demands": len(confirmed),
            "decided": len(decided),
            "undecided": len(undecided),
            "undecided_fte_pct": round(total_fte_undecided, 1),
            "weekly_revenue_at_risk_gbp": round(weekly_revenue_at_risk, 0),
            "daily_billing_rate_gbp": daily_billing_rate,
            "demands": [
                {
                    "demand_id": d.demand_id,
                    "client": d.client_id,
                    "fte": d.fte_required,
                    "start_date": str(d.start_date),
                    "is_overdue": d.is_overdue,
                }
                for d in undecided
            ],
        }
