"""
Forecast Engine -- supply-demand gap projection with P25/P50/P75 scenarios.

Role-mix templates:
  For each COE and grade tier, compute historical demand rate from pipeline.
  Project required headcount at 3-month and 6-month horizon.

Gap analysis:
  Supply = bench + partially available capacity (in FTE)
  Demand = pipeline FTE weighted by probability (P50 = base case)
  Gap = Supply - Demand (negative = shortage, positive = surplus)

P25/P50/P75 scenarios are probability quantiles applied to pipeline weights:
  P25 (conservative): high-probability demands only (>0.65)
  P50 (base case):    standard probability weights
  P75 (optimistic):   all pipeline demands at face value
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from config.settings import ALL_COES, FORECAST_RECENCY_WEIGHTS
from core.demand.demand_intelligence import DemandIntelligence
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


@dataclass
class GapForecast:
    """Supply-demand gap for one COE at one horizon."""
    coe: str
    horizon_months: int
    supply_fte: float       # Available FTE (bench + partial)
    demand_p25_fte: float   # Conservative scenario
    demand_p50_fte: float   # Base case
    demand_p75_fte: float   # Optimistic scenario
    gap_p50: float          # Positive = surplus, negative = shortage
    risk_level: str         # SHORTAGE | SURPLUS | BALANCED

    @property
    def shortage(self) -> bool:
        return self.gap_p50 < -50

    @property
    def surplus(self) -> bool:
        return self.gap_p50 > 100


@dataclass
class ForecastReport:
    """Full forecast across all COEs and horizons."""
    as_of: date
    horizon_3m: list[GapForecast] = field(default_factory=list)
    horizon_6m: list[GapForecast] = field(default_factory=list)

    def get_coe_forecast(self, coe: str) -> tuple[GapForecast | None, GapForecast | None]:
        h3 = next((g for g in self.horizon_3m if g.coe == coe), None)
        h6 = next((g for g in self.horizon_6m if g.coe == coe), None)
        return h3, h6


class ForecastEngine:
    """
    Projects supply-demand gaps by COE at 3-month and 6-month horizons.

    Usage:
        forecast = ForecastEngine(engine, supply, demand)
        report = forecast.compute()
        coe_gaps = forecast.get_shortage_coes()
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
    # Public
    # ------------------------------------------------------------------

    def compute(self, as_of: date | None = None) -> ForecastReport:
        """Compute full 3m and 6m forecast."""
        as_of = as_of or date.today()
        report = ForecastReport(as_of=as_of)

        for months in (3, 6):
            horizon_date = as_of + timedelta(days=months * 30)
            gaps = self._compute_gaps_for_horizon(as_of, horizon_date, months)
            if months == 3:
                report.horizon_3m = gaps
            else:
                report.horizon_6m = gaps

        logger.info(
            "Forecast computed: %d COEs | "
            "3m shortages=%d | 6m shortages=%d",
            len(report.horizon_3m),
            sum(1 for g in report.horizon_3m if g.shortage),
            sum(1 for g in report.horizon_6m if g.shortage),
        )
        return report

    def get_shortage_coes(self, months: int = 3) -> list[GapForecast]:
        """COEs with projected shortages at given horizon."""
        report = self.compute()
        gaps = report.horizon_3m if months == 3 else report.horizon_6m
        return [g for g in gaps if g.shortage]

    def get_surplus_coes(self, months: int = 3) -> list[GapForecast]:
        report = self.compute()
        gaps = report.horizon_3m if months == 3 else report.horizon_6m
        return [g for g in gaps if g.surplus]

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _compute_gaps_for_horizon(
        self,
        as_of: date,
        horizon: date,
        months: int,
    ) -> list[GapForecast]:
        """Compute supply-demand gaps for each COE by the horizon date."""
        supply_by_coe = self._supply_by_coe()
        demand_by_coe = self._demand_by_coe(as_of, horizon)
        gaps: list[GapForecast] = []

        all_coes_set = set(list(supply_by_coe.keys()) + list(demand_by_coe.keys()))

        for coe in sorted(all_coes_set):
            supply_fte = supply_by_coe.get(coe, 0.0)
            dem_row = demand_by_coe.get(coe, {"p25": 0.0, "p50": 0.0, "p75": 0.0})

            gap_p50 = supply_fte - dem_row["p50"]
            if gap_p50 < -50:
                risk = "SHORTAGE"
            elif gap_p50 > 100:
                risk = "SURPLUS"
            else:
                risk = "BALANCED"

            gaps.append(GapForecast(
                coe=coe,
                horizon_months=months,
                supply_fte=round(supply_fte, 1),
                demand_p25_fte=round(dem_row["p25"], 1),
                demand_p50_fte=round(dem_row["p50"], 1),
                demand_p75_fte=round(dem_row["p75"], 1),
                gap_p50=round(gap_p50, 1),
                risk_level=risk,
            ))

        return gaps

    def _supply_by_coe(self) -> dict[str, float]:
        """Available FTE per COE (bench + partially available delivery employees)."""
        cap_df = self._supply.get_capacity_df()
        delivery_cap = cap_df[cap_df["department"] == "Delivery"].copy()

        result: dict[str, float] = {}
        for coe, group in delivery_cap.groupby("coe"):
            # Available FTE = sum of remaining capacity for employees with < 100% allocated
            avail = group.loc[group["remaining_fte"] > 0, "remaining_fte"].sum()
            result[str(coe)] = round(avail, 1)

        return result

    def _demand_by_coe(
        self, as_of: date, horizon: date
    ) -> dict[str, dict[str, float]]:
        """
        Pipeline FTE demand per COE within the horizon, at P25/P50/P75.
        Only demands with start_date <= horizon are included.
        """
        catalog = self._demand.get_catalog()

        # Filter to demands starting within the horizon
        in_horizon = [
            d for d in catalog
            if d.start_date is not None and as_of <= d.start_date <= horizon
        ]
        # Also include overdue demands (they need filling now)
        overdue = [d for d in catalog if d.is_overdue]
        all_relevant = {d.demand_id: d for d in in_horizon + overdue}
        relevant = list(all_relevant.values())

        result: dict[str, dict[str, float]] = {}
        for d in relevant:
            coe = d.required_coe or "Unknown"
            if coe not in result:
                result[coe] = {"p25": 0.0, "p50": 0.0, "p75": 0.0}

            fte = d.fte_required
            prob = d.probability

            # P25: conservative — only include high-prob demands
            if prob >= 0.65:
                result[coe]["p25"] += fte * prob
            # P50: base case — all demands weighted by probability
            result[coe]["p50"] += fte * prob
            # P75: optimistic — all demands at face value
            result[coe]["p75"] += fte

        return result
