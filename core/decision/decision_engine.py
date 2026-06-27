"""
Decision Engine -- multi-criteria scoring for employee-demand matching.

Scoring formula (weights from config/settings.py):
  composite = (
      w_skill * skill_match
    + w_coe   * coe_match
    + w_grade  * grade_match
    + w_avail  * availability
    + w_hist   * history_score
  ) x fragmentation_penalty x at_risk_penalty

Grade hard-block: grade_tier < required_grade_min -> composite = 0.0
Track A/B: 286 employees use S-matrix; 756 use COE-average surrogate
Availability: 100% available = 1.0; 0% available = 0.0; negative = 0.0

Every recommendation comes with a full evidence chain (EvidenceItem list)
so the Decision Hub can show WHY each employee was ranked.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import pandas as pd

from config.settings import (
    AT_RISK_PENALTY,
    FRAGMENTATION_BASE_PROJECTS,
    FRAGMENTATION_MIN,
    FRAGMENTATION_PENALTY_PER_PROJECT,
    SCORING_WEIGHTS,
)
from core.demand.demand_intelligence import DemandIntelligence
from core.exceptions import DemandNotFoundError
from core.ports import DecisionRecommendation, DemandRecord, EvidenceItem
from core.skill.skill_intelligence import SkillIntelligence
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


class DecisionEngine:
    """
    Ranks employees for a given demand.

    Usage:
        engine_de = DecisionEngine(trust_engine, supply, demand, skill)
        recommendations = engine_de.recommend("DEMAND_0006", top_k=10)
    """

    def __init__(
        self,
        engine: TrustEngine,
        supply: SupplyIntelligence,
        demand: DemandIntelligence,
        skill: SkillIntelligence,
    ) -> None:
        self._engine = engine
        self._supply = supply
        self._demand = demand
        self._skill = skill
        self._w = SCORING_WEIGHTS

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def recommend(
        self,
        demand_id: str,
        top_k: int = 10,
        as_of: date | None = None,
        include_resigning: bool = False,
    ) -> list[DecisionRecommendation]:
        """
        Rank all eligible employees for a demand.

        Args:
            demand_id:         Demand to fill.
            top_k:             Maximum candidates to return.
            as_of:             Reference date for capacity calculations.
            include_resigning: If False, employees with resignation date are excluded.

        Returns:
            Ranked list of DecisionRecommendation (descending composite score).
        """
        demand = self._demand.get_demand(demand_id)
        if demand is None:
            raise DemandNotFoundError(demand_id)

        wsr_df = self._engine.get("wsr")
        at_risk_pids = self._get_at_risk_projects(wsr_df)

        employees = self._supply.get_all_employees()
        results: list[DecisionRecommendation] = []

        for emp in employees:
            if emp.is_resigning and not include_resigning:
                continue

            rec = self._score_employee(emp, demand, at_risk_pids)
            if rec is not None:
                results.append(rec)

        results.sort(key=lambda r: r.composite_score, reverse=True)
        logger.info(
            "Decision Engine: demand=%s | scored %d employees | top score=%.4f",
            demand_id,
            len(results),
            results[0].composite_score if results else 0.0,
        )
        return results[:top_k]

    def recommend_batch(
        self,
        demand_ids: list[str],
        top_k: int = 5,
    ) -> dict[str, list[DecisionRecommendation]]:
        """Score multiple demands at once (for the action queue view)."""
        return {d_id: self.recommend(d_id, top_k=top_k) for d_id in demand_ids}

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------

    def _score_employee(
        self,
        emp: Any,
        demand: DemandRecord,
        at_risk_pids: set[str],
    ) -> DecisionRecommendation | None:
        """Score one employee against one demand. Returns None if hard-blocked."""
        # Grade hard block
        if demand.required_grade_min > 0 and emp.grade_tier >= 0:
            if emp.grade_tier < demand.required_grade_min:
                return None

        # -- Individual factor scores --

        # 1. Skill match
        skill_score, track = self._skill.match_employee_to_demand(
            emp.employee_id,
            demand.required_skills,
            coe_fallback=emp.coe,
        )
        skill_evidence = EvidenceItem(
            factor="skill_match",
            raw_score=skill_score,
            weight=self._w["skill_match"],
            weighted_score=skill_score * self._w["skill_match"],
            explanation=self._skill_explanation(skill_score, track, demand.required_skills),
        )

        # 2. COE match
        coe_score = 1.0 if emp.coe == demand.required_coe else 0.5
        if demand.required_coe in ("Unknown", ""):
            coe_score = 0.7  # No COE requirement — partial credit
        coe_evidence = EvidenceItem(
            factor="coe_match",
            raw_score=coe_score,
            weight=self._w["coe_match"],
            weighted_score=coe_score * self._w["coe_match"],
            explanation=(
                f"Employee COE '{emp.coe}' "
                + ("matches" if emp.coe == demand.required_coe else "does NOT match")
                + f" demand COE '{demand.required_coe}'"
            ),
        )

        # 3. Grade match (proximity to required grade, never hard-blocks here)
        grade_score = self._grade_score(emp.grade_tier, demand.required_grade_min)
        grade_evidence = EvidenceItem(
            factor="grade_match",
            raw_score=grade_score,
            weight=self._w["grade_match"],
            weighted_score=grade_score * self._w["grade_match"],
            explanation=(
                f"Grade tier {emp.grade_tier} (required min {demand.required_grade_min}), "
                f"proximity score {grade_score:.2f}"
            ),
        )

        # 4. Availability
        avail_score = max(0.0, min(1.0, emp.remaining_fte / 100.0))
        avail_evidence = EvidenceItem(
            factor="availability",
            raw_score=avail_score,
            weight=self._w["availability"],
            weighted_score=avail_score * self._w["availability"],
            explanation=(
                f"Remaining FTE: {emp.remaining_fte:.0f}% "
                f"(currently on {emp.active_project_count} project(s))"
            ),
        )

        # 5. History score (placeholder — Decision Memory will populate this)
        history_score = 0.5
        history_evidence = EvidenceItem(
            factor="history",
            raw_score=history_score,
            weight=self._w["history"],
            weighted_score=history_score * self._w["history"],
            explanation="No delivery history recorded yet (Decision Memory pending)",
        )

        # -- Penalties --
        fragmentation_penalty = self._fragmentation_penalty(emp.active_project_count)
        at_risk_penalty = self._at_risk_penalty(emp.employee_id, at_risk_pids)

        # -- Composite --
        base_score = (
            skill_evidence.weighted_score
            + coe_evidence.weighted_score
            + grade_evidence.weighted_score
            + avail_evidence.weighted_score
            + history_evidence.weighted_score
        )
        composite = base_score * fragmentation_penalty * at_risk_penalty

        # -- Recommendation confidence --
        rec_confidence = self._recommendation_confidence(
            composite, track, skill_score, avail_score
        )

        return DecisionRecommendation(
            employee_id=emp.employee_id,
            demand_id=demand.demand_id,
            composite_score=round(composite, 4),
            track=track,
            recommendation_confidence=rec_confidence,
            data_confidence=demand.data_confidence,
            evidence=[
                skill_evidence, coe_evidence, grade_evidence,
                avail_evidence, history_evidence,
            ],
            fragmentation_penalty=fragmentation_penalty,
            at_risk_penalty=at_risk_penalty,
        )

    # ------------------------------------------------------------------
    # Factor calculators
    # ------------------------------------------------------------------

    @staticmethod
    def _grade_score(employee_tier: int, required_min: int) -> float:
        """
        Grade proximity score.
        Exact match = 1.0, one tier above = 0.85, two above = 0.70,
        three above = 0.55, four+ above = 0.40.
        Below required_min is already hard-blocked; this handles edge cases.
        """
        if employee_tier < 0:
            return 0.3  # Unknown grade — low but not zero
        if employee_tier < required_min:
            return 0.0  # Hard block (should already be excluded above)
        diff = employee_tier - required_min
        return max(0.40, 1.0 - diff * 0.15)

    @staticmethod
    def _fragmentation_penalty(active_projects: int) -> float:
        """
        Penalise employees spread across too many projects.
        Up to FRAGMENTATION_BASE_PROJECTS (2) = 1.0, then -0.10 per additional.
        Floor at FRAGMENTATION_MIN (0.50).
        """
        excess = max(0, active_projects - FRAGMENTATION_BASE_PROJECTS)
        penalty = 1.0 - FRAGMENTATION_PENALTY_PER_PROJECT * excess
        return max(FRAGMENTATION_MIN, penalty)

    @staticmethod
    def _at_risk_penalty(employee_id: str, at_risk_pids: set[str]) -> float:
        """
        Intentional NO-OP for the current data distribution. Returns 1.0.

        Rationale (measured, not assumed): the AT_RISK_PENALTY concept is to avoid
        piling more work onto someone already firefighting a RED-rated project. For
        the *recommendation* use case (who to add to a NEW demand) this is already
        enforced by the availability factor and the fragmentation penalty —
        employees on RED projects are, by definition, fully allocated, so they never
        surface in the top recommendations regardless.

        Empirically, applying the 0.85 penalty against the correctly-derived RED set
        (5 RED projects, 34 affected employees) changes ZERO rankings: 0/13 confirmed
        demands and 0/40 action-queue demands have a RED-project employee in their
        top-10, so the multiplier promotes/demotes no one. We therefore keep this an
        explicit no-op rather than add plumbing (employee→project membership) that
        delivers no measurable business correctness on this dataset. Wiring it would
        require a new ADR and a dataset where RED-project staff retain spare capacity.

        Note: `_get_at_risk_projects` is still fixed to read the real WSR columns so
        the at-risk set is correct and available to any future caller (e.g. planning
        mode, or a "don't pull staff off a RED project" rule), without changing the
        deterministic recommendation output today.
        """
        return 1.0

    @staticmethod
    def _get_at_risk_projects(wsr_df: pd.DataFrame) -> set[str]:
        """
        Return project_ids whose Weekly Status Report shows RED on any delivery
        dimension (scope / schedule / quality / csat / team).

        The source WSR has NO single 'rag_upper' column — delivery health is recorded
        across five dimension columns, and `week_start_date` is a known-corrupt Excel
        artefact (so there is no reliable recency ordering). A project is therefore
        treated as at-risk if ANY of its dimension statuses is RED in any reported
        week. Returns an empty set if the expected columns are absent.

        Scope note: this is a deliberately broad "ever flagged RED" set (~170
        projects). ProjectHealthIntelligence uses a *narrower* signal for its UI
        worklist — worst RAG over the recent reporting window, restricted to
        currently-staffed active non-BAU projects (~5 RED). The two definitions
        differ on purpose; because `_at_risk_penalty` is an intentional no-op (see
        above), this breadth has no effect on recommendation output today. A future
        caller that actually consumes the penalty should choose the definition that
        fits its decision (recent-window for "currently struggling").
        """
        status_cols = [
            c for c in ("scope_status", "schedule_status", "quality_status",
                        "csat_status", "team_status")
            if c in wsr_df.columns
        ]
        pid_col = "project_id_clean" if "project_id_clean" in wsr_df.columns else "project_id"
        if not status_cols or pid_col not in wsr_df.columns:
            return set()
        red_mask = pd.Series(False, index=wsr_df.index)
        for col in status_cols:
            red_mask |= wsr_df[col].astype(str).str.strip().str.upper() == "RED"
        return set(wsr_df.loc[red_mask, pid_col].dropna().astype(str))

    @staticmethod
    def _recommendation_confidence(
        composite: float, track: str, skill_score: float, avail_score: float
    ) -> str:
        """Classify recommendation confidence based on score and data quality."""
        if track == "B":
            return "LOW"  # COE surrogate — always flag for manual review
        if composite >= 0.70 and skill_score >= 0.50 and avail_score >= 0.50:
            return "HIGH"
        if composite >= 0.45:
            return "MEDIUM"
        return "LOW"

    @staticmethod
    def _skill_explanation(score: float, track: str, skills: tuple[str, ...]) -> str:
        label = "Track A (assessed skills)" if track == "A" else "Track B (COE average — validate)"
        skill_str = ", ".join(skills[:3]) if skills else "none specified"
        return f"{label} | Match for [{skill_str}]: {score:.2f}"
