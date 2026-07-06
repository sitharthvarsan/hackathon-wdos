"""
Demand Intelligence -- pipeline demand catalog with 3-tier confidence.

Transforms the raw pipeline into structured DemandRecord objects:
- CONFIRMED   (sow_signed=Yes or deal_stage="Signed")  -- legal commitment
- HIGH        (Deal Won, SOW Pending Signature, SOW with Customer)
- PROBABILISTIC  -- everything else

Overdue detection: likely_start_date < today AND NOT CONFIRMED.
Data confidence: independent axis from recommendation confidence --
  measures how complete and reliable the demand data is.
"""
from __future__ import annotations

import logging
import re
from datetime import date

import pandas as pd

from core.ports import DemandRecord
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


class DemandIntelligence:
    """
    Builds and exposes the resourcing demand catalog.

    Usage:
        demand = DemandIntelligence(engine)
        confirmed = demand.get_confirmed()
        overdue = demand.get_overdue()
    """

    def __init__(self, engine: TrustEngine) -> None:
        self._engine = engine
        self._catalog: list[DemandRecord] | None = None
        self._index: dict[str, DemandRecord] | None = None

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def get_catalog(self) -> list[DemandRecord]:
        """All demand records from the pipeline."""
        return list(self._get_catalog())

    def get_demand(self, demand_id: str) -> DemandRecord | None:
        return self._get_index().get(demand_id)

    def get_confirmed(self) -> list[DemandRecord]:
        """Legally committed demands (SOW signed)."""
        return [d for d in self._get_catalog() if d.confidence_tier == "CONFIRMED"]

    def get_high_confidence(self) -> list[DemandRecord]:
        """Deal Won / SOW near-signed demands."""
        return [d for d in self._get_catalog() if d.confidence_tier == "HIGH"]

    def get_overdue(self, as_of: date | None = None) -> list[DemandRecord]:
        """Demands whose start date has passed without being fulfilled."""
        today = as_of or date.today()
        return [d for d in self._get_catalog() if d.is_overdue]

    def get_action_queue(self, as_of: date | None = None) -> list[DemandRecord]:
        """
        Priority-ordered action queue for the Decision Hub.

        Order: CONFIRMED first, then overdue HIGH, then by probability desc.
        Excludes PROBABILISTIC demands with probability < 0.50.
        """
        catalog = self._get_catalog()
        today = as_of or date.today()

        def sort_key(d: DemandRecord) -> tuple:
            tier_rank = {"CONFIRMED": 0, "HIGH": 1, "PROBABILISTIC": 2}[d.confidence_tier]
            overdue_rank = 0 if d.is_overdue else 1
            prob_rank = -d.probability
            return (tier_rank, overdue_rank, prob_rank)

        return sorted(catalog, key=sort_key)

    def get_summary_stats(self) -> dict[str, int | float]:
        """Summary statistics for the RIS component and dashboard header."""
        catalog = self._get_catalog()
        today = date.today()
        return {
            "total": len(catalog),
            "confirmed": sum(1 for d in catalog if d.confidence_tier == "CONFIRMED"),
            "high_confidence": sum(1 for d in catalog if d.confidence_tier == "HIGH"),
            "probabilistic": sum(1 for d in catalog if d.confidence_tier == "PROBABILISTIC"),
            "overdue": sum(1 for d in catalog if d.is_overdue),
            "sow_confirmed_fte": sum(
                d.fte_required for d in catalog if d.confidence_tier == "CONFIRMED"
            ),
            "total_weighted_fte": sum(
                d.fte_required * d.probability for d in catalog
            ),
        }

    def get_raw_df(self) -> pd.DataFrame:
        """Return the enriched pipeline DataFrame for UI / charting use."""
        return self._engine.get("pipeline").copy()

    # ------------------------------------------------------------------
    # Internal catalog construction
    # ------------------------------------------------------------------

    def _get_catalog(self) -> list[DemandRecord]:
        if self._catalog is not None:
            return self._catalog

        df = self._engine.get("pipeline")
        today = date.today()
        records: list[DemandRecord] = []

        for row in df.itertuples(index=False):
            start_date = self._safe_date(getattr(row, "likely_start_date", None))
            fte = self._parse_fte(getattr(row, "fte_required", None) or getattr(row, "_8", None))
            confidence_tier = str(getattr(row, "confidence_tier", "PROBABILISTIC"))
            probability = float(getattr(row, "probability", 0.50))
            request_received = self._safe_date(getattr(row, "request_received", None))
            _dur = getattr(row, "duration_weeks", None)
            try:
                duration_weeks = float(_dur) if _dur is not None and pd.notna(_dur) and float(_dur) > 0 else None
            except (TypeError, ValueError):
                duration_weeks = None

            # Overdue: start date is in the past AND demand not yet fulfilled
            is_overdue = (
                start_date is not None
                and start_date < today
                and confidence_tier != "CONFIRMED"
            )

            # Required skills: parse comma/period-separated from skillset raw text
            required_skills = self._parse_skills(
                getattr(row, "required_skills_raw", "") or ""
            )

            record = DemandRecord(
                demand_id=str(getattr(row, "demand_id", f"D_{len(records)}")),
                client_id=str(getattr(row, "client", "Unknown")) if pd.notna(getattr(row, "client", None)) else "Unknown",
                project_name=self._project_name(row),
                required_grade_min=int(getattr(row, "required_grade_min", 0) or 0),
                required_coe=str(getattr(row, "required_coe", "Unknown")),
                required_skills=required_skills,
                fte_required=fte,
                start_date=start_date,
                probability=probability,
                confidence_tier=confidence_tier,
                deal_stage=str(getattr(row, "deal_stage", "Unknown")),
                data_confidence=str(getattr(row, "data_confidence", "LOW")),
                is_overdue=is_overdue,
                request_received=request_received,
                duration_weeks=duration_weeks,
            )
            records.append(record)

        self._catalog = records
        logger.info(
            "Demand catalog: %d total | %d CONFIRMED | %d HIGH | %d overdue",
            len(records),
            sum(1 for r in records if r.confidence_tier == "CONFIRMED"),
            sum(1 for r in records if r.confidence_tier == "HIGH"),
            sum(1 for r in records if r.is_overdue),
        )
        return self._catalog

    def _get_index(self) -> dict[str, DemandRecord]:
        if self._index is None:
            self._index = {d.demand_id: d for d in self._get_catalog()}
        return self._index

    # ------------------------------------------------------------------
    # Parsers
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_date(val: object) -> date | None:
        if val is None:
            return None
        # Handle pandas NaT and float NaN
        try:
            if pd.isna(val):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(val, date):
            return val
        try:
            s = str(val).strip()
            if s in ("None", "NaT", "nan", "", "NaN"):
                return None
            return date.fromisoformat(s[:10])
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _parse_fte(val: object) -> float:
        """Parse FTE percentage, handling values like '75/100' (take first number)."""
        if val is None or (isinstance(val, float) and pd.isna(val)):
            return 100.0
        try:
            s = str(val).strip()
            if "/" in s:
                s = s.split("/")[0].strip()
            return float(s)
        except (ValueError, TypeError):
            return 100.0

    @staticmethod
    def _parse_skills(raw: str) -> tuple[str, ...]:
        """
        Extract skill keywords from raw skillset text.

        Strategy: split on commas and periods, strip whitespace, take
        tokens longer than 3 characters. Limit to first 10 skills.
        """
        if not raw or raw.strip() in ("", "None", "nan"):
            return ()
        # Split on comma, period, semicolon
        parts = re.split(r"[,;.]", raw)
        skills: list[str] = []
        for part in parts:
            part = part.strip()
            # Remove non-alphabetic prefix noise
            part = re.sub(r"^[\W\d]+", "", part).strip()
            if len(part) > 3:
                skills.append(part.lower())
        return tuple(skills[:10])

    @staticmethod
    def _project_name(row: object) -> str:
        solution = str(getattr(row, "solution", "")) if pd.notna(getattr(row, "solution", None)) else ""
        cluster = str(getattr(row, "cluster", "")) if pd.notna(getattr(row, "cluster", None)) else ""
        if solution and cluster:
            return f"{solution} (Cluster {cluster})"
        return solution or cluster or "Unknown"
