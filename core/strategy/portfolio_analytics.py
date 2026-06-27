"""
Portfolio Analytics — DETERMINISTIC portfolio-level business intelligence.

This is the maths behind the "Decision Strategist". Every number here is computed
deterministically by composing existing engine outputs (cost-of-indecision,
forecast, risk, supply, demand). The LLM never produces these figures — it only
narrates them (see llm_engine.narrate_portfolio). This preserves the core
invariant: maths decides, language explains.

Metrics produced:
  - Revenue at risk / cost of delay   (from cost-of-indecision)
  - Opportunity cost                  (confirmed demand that cannot be met from
                                       current bench → must hire or forgo)
  - Capacity outlook                  (forecast shortages/surpluses 3m & 6m)
  - Portfolio concentration           (from risk engine)
  - Demand pressure by practice/client
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

from config.settings import DELIVERY_DEPARTMENT, WEEKLY_RATE_PER_FTE_GBP
from core.demand.demand_intelligence import DemandIntelligence
from core.explainability.explainability_engine import ExplainabilityEngine
from core.forecasting.forecast_engine import ForecastEngine
from core.risk.risk_intelligence import RiskIntelligence
from core.supply.supply_intelligence import SupplyIntelligence

logger = logging.getLogger(__name__)

# GBP/week at 100% FTE — single source of truth in config.settings (matches cost_of_indecision).
WEEKLY_RATE_PER_FTE = WEEKLY_RATE_PER_FTE_GBP


@dataclass
class CapacityOutlookItem:
    coe: str
    horizon_months: int
    gap_fte: float          # negative = shortage, positive = surplus
    status: str             # SHORTAGE | SURPLUS | BALANCED


@dataclass
class PressureItem:
    label: str              # practice area or client
    demand_fte: float
    weekly_revenue: float


@dataclass
class PortfolioIntelligence:
    as_of: date
    # ── revenue / delay ──
    undecided_confirmed: int
    weekly_revenue_at_risk: float
    annual_revenue_at_risk: float
    cost_of_delay_per_day: float
    # ── opportunity cost (supply side) ──
    undecided_demand_fte: float
    available_capacity_fte: float       # total spare delivery FTE (context)
    idle_bench_fte: float               # FTE sitting fully on the bench (0 projects)
    opportunity_cost_weekly: float      # revenue that idle bench could be earning
    headcount_gap_6m: float             # net hires implied by 6-month forecast shortages
    # ── outlook ──
    capacity_outlook: list[CapacityOutlookItem] = field(default_factory=list)
    shortage_count_3m: int = 0
    shortage_count_6m: int = 0
    # ── concentration / pressure ──
    concentration_risks: list[str] = field(default_factory=list)
    pressure_by_practice: list[PressureItem] = field(default_factory=list)
    pressure_by_client: list[PressureItem] = field(default_factory=list)

    def headline(self) -> dict:
        """Flat dict of the key numbers for UI metric tiles."""
        return {
            "weekly_revenue_at_risk": self.weekly_revenue_at_risk,
            "annual_revenue_at_risk": self.annual_revenue_at_risk,
            "cost_of_delay_per_day": self.cost_of_delay_per_day,
            "opportunity_cost_weekly": self.opportunity_cost_weekly,
            "headcount_gap_6m": self.headcount_gap_6m,
            "undecided_confirmed": self.undecided_confirmed,
            "shortage_count_6m": self.shortage_count_6m,
        }


class PortfolioAnalytics:
    """Composes existing deterministic engine outputs into portfolio intelligence."""

    def __init__(
        self,
        explainability: ExplainabilityEngine,
        forecast: ForecastEngine,
        risk: RiskIntelligence,
        demand: DemandIntelligence,
        supply: SupplyIntelligence,
    ) -> None:
        self._expl = explainability
        self._forecast = forecast
        self._risk = risk
        self._demand = demand
        self._supply = supply

    def compute(self, decided_demand_ids: set[str] | None = None,
                as_of: date | None = None) -> PortfolioIntelligence:
        as_of = as_of or date.today()

        # ── revenue at risk / cost of delay (existing engine) ──
        coi = self._expl.cost_of_indecision(decided_demand_ids)
        weekly = float(coi["weekly_revenue_at_risk_gbp"])
        undecided_fte = float(coi["undecided_fte_pct"])
        undecided_n = int(coi["undecided"])
        annual = round(weekly * 52, 0)
        per_day = round(weekly / 5, 0)

        # ── opportunity cost (supply side): revenue the IDLE BENCH could be earning ──
        # The flip side of cost-of-delay: people fully on the bench (0 projects) are
        # spare capacity generating no revenue. Demand unstaffed + supply idle at the
        # same time is a matching problem — the core WDOS thesis. Deterministic.
        cap = self._supply.get_capacity_df()
        delivery = cap[cap["department"] == DELIVERY_DEPARTMENT]
        available_fte = float(delivery.loc[delivery["remaining_fte"] > 0, "remaining_fte"].clip(upper=100).sum())
        idle_bench_fte = float(
            delivery.loc[delivery["active_project_count"] == 0, "remaining_fte"].clip(lower=0, upper=100).sum()
        )
        opp_weekly = round(idle_bench_fte / 100.0 * WEEKLY_RATE_PER_FTE, 0)

        # ── capacity outlook (existing forecast engine); ignore unknown COEs ──
        _IGNORE = {"unknown", "unspecified", "", "delivery"}
        outlook: list[CapacityOutlookItem] = []
        report = self._forecast.compute(as_of)
        for horizon, gaps in ((3, report.horizon_3m), (6, report.horizon_6m)):
            for g in gaps:
                if str(g.coe).strip().lower() in _IGNORE:
                    continue
                status = ("SHORTAGE" if g.gap_p50 < -50 else
                          "SURPLUS" if g.gap_p50 > 100 else "BALANCED")
                if status != "BALANCED":
                    outlook.append(CapacityOutlookItem(
                        coe=str(g.coe), horizon_months=horizon,
                        gap_fte=round(float(g.gap_p50), 1), status=status))
        shortage_3m = sum(1 for o in outlook if o.horizon_months == 3 and o.status == "SHORTAGE")
        shortage_6m = sum(1 for o in outlook if o.horizon_months == 6 and o.status == "SHORTAGE")
        # net hires implied by 6-month shortages (FTE shortfall → headcount)
        shortfall_6m_fte = sum(-o.gap_fte for o in outlook
                               if o.horizon_months == 6 and o.status == "SHORTAGE")
        headcount = round(shortfall_6m_fte / 100.0, 1)

        # ── concentration risk (existing risk engine) ──
        risk_report = self._risk.assess(as_of)
        concentration = [r.description for r in risk_report.by_type("CONCENTRATION")]

        # ── demand pressure by practice & client (from undecided demands) ──
        by_practice: dict[str, float] = {}
        by_client: dict[str, float] = {}
        for d in coi["demands"]:
            # group revenue by practice/client of the undecided confirmed demand
            rec = self._demand.get_demand(d["demand_id"])
            coe = (rec.required_coe if rec and rec.required_coe != "Unknown" else "Unspecified")
            client = d.get("client") or "Unknown"
            by_practice[coe] = by_practice.get(coe, 0.0) + float(d["fte"])
            by_client[client] = by_client.get(client, 0.0) + float(d["fte"])

        pressure_practice = self._top_pressure(by_practice)
        pressure_client = self._top_pressure(by_client)

        return PortfolioIntelligence(
            as_of=as_of,
            undecided_confirmed=undecided_n,
            weekly_revenue_at_risk=weekly,
            annual_revenue_at_risk=annual,
            cost_of_delay_per_day=per_day,
            undecided_demand_fte=undecided_fte,
            available_capacity_fte=round(available_fte, 1),
            idle_bench_fte=round(idle_bench_fte, 1),
            opportunity_cost_weekly=opp_weekly,
            headcount_gap_6m=headcount,
            capacity_outlook=outlook,
            shortage_count_3m=shortage_3m,
            shortage_count_6m=shortage_6m,
            concentration_risks=concentration,
            pressure_by_practice=pressure_practice,
            pressure_by_client=pressure_client,
        )

    @staticmethod
    def _top_pressure(grouped: dict[str, float], top: int = 5) -> list[PressureItem]:
        items = [PressureItem(label=k, demand_fte=round(v, 1),
                              weekly_revenue=round(v / 100.0 * WEEKLY_RATE_PER_FTE, 0))
                 for k, v in grouped.items()]
        items.sort(key=lambda x: x.demand_fte, reverse=True)
        return items[:top]

    @staticmethod
    def to_narration_facts(p: PortfolioIntelligence) -> dict:
        """Compact, pre-computed facts handed to the LLM for narration only."""
        return {
            "weekly_revenue_at_risk_gbp": p.weekly_revenue_at_risk,
            "annual_revenue_at_risk_gbp": p.annual_revenue_at_risk,
            "cost_of_delay_per_day_gbp": p.cost_of_delay_per_day,
            "undecided_confirmed_demands": p.undecided_confirmed,
            "opportunity_cost_weekly_gbp": p.opportunity_cost_weekly,
            "idle_bench_fte_pct": p.idle_bench_fte,
            "headcount_gap_6m": p.headcount_gap_6m,
            "available_capacity_fte_pct": p.available_capacity_fte,
            "shortage_practices_6m": [o.coe for o in p.capacity_outlook
                                      if o.horizon_months == 6 and o.status == "SHORTAGE"],
            "top_pressure_practices": [f"{i.label} ({i.demand_fte:.0f}% FTE)"
                                       for i in p.pressure_by_practice],
            "concentration_risks": p.concentration_risks[:3],
        }
