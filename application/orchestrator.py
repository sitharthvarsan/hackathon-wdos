"""
Application Orchestrator -- dependency injection container and use-case facade.

All components are initialised once and cached.  Callers receive a single
WDOSApp object and call high-level use-case methods.

Usage:
    from application.orchestrator import WDOSApp
    app = WDOSApp()
    app.boot()                                  # load + validate all data
    recs = app.recommend(demand_id)             # rank employees for demand
    sim = app.simulate(emp_id, demand_id)       # what-if simulation
    ris = app.ris()                             # RIS score
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from config.logging_config import configure as configure_logging
from core.allocation.allocation_report import AllocationReportIntelligence
from core.decision.decision_engine import DecisionEngine
from core.demand.demand_intelligence import DemandIntelligence
from core.employee360.employee_profile import EmployeeProfileIntelligence
from core.explainability.explainability_engine import ExplainabilityEngine
from core.forecasting.forecast_engine import ForecastEngine
from core.memory.decision_memory import DecisionMemory
from core.ports import DecisionRecommendation, RISComponents
from core.project_health.project_health import ProjectHealthIntelligence
from core.risk.risk_intelligence import RiskIntelligence
from core.simulation.decision_simulator import DecisionSimulator, SimulationResult
from core.skill.skill_intelligence import SkillIntelligence
from core.strategy.portfolio_analytics import PortfolioAnalytics
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


@dataclass
class BootStatus:
    elapsed_ms: float
    datasets_loaded: int
    critical_issues: int
    high_issues: int
    bench_count: int
    engaged_count: int
    bench_rate: float
    demand_total: int
    confirmed_demand: int
    ris_score: float
    ris_label: str

    @property
    def ok(self) -> bool:
        return self.critical_issues == 0


class WDOSApp:
    """
    Workforce Decision Operating System -- application entry point.

    All methods are safe to call concurrently; internal state is read-only
    after boot().
    """

    def __init__(self, log_level: str = "INFO") -> None:
        configure_logging(level=log_level)
        self._trust_engine: TrustEngine | None = None
        self._supply: SupplyIntelligence | None = None
        self._demand: DemandIntelligence | None = None
        self._skill: SkillIntelligence | None = None
        self._decision: DecisionEngine | None = None
        self._simulator: DecisionSimulator | None = None
        self._memory: DecisionMemory | None = None
        self._explainability: ExplainabilityEngine | None = None
        self._forecast: ForecastEngine | None = None
        self._risk: RiskIntelligence | None = None
        self._project_health: ProjectHealthIntelligence | None = None
        self._allocation_report: AllocationReportIntelligence | None = None
        self._employee360: EmployeeProfileIntelligence | None = None
        self._portfolio: PortfolioAnalytics | None = None
        self._boot_reports: dict = {}
        self._booted = False

    # ------------------------------------------------------------------
    # Boot
    # ------------------------------------------------------------------

    def boot(self, force_reload: bool = False) -> BootStatus:
        """Load, validate, and index all data.  Idempotent unless force_reload=True."""
        if self._booted and not force_reload:
            logger.debug("WDOSApp already booted -- skipping")
            snap = self._supply.get_snapshot()
            ris = self._explainability.compute_ris()
            demand_stats = self._demand.get_summary_stats()
            return BootStatus(
                elapsed_ms=0,
                datasets_loaded=8,
                critical_issues=sum(len(r.critical_issues) for r in self._boot_reports.values()),
                high_issues=sum(len(r.high_issues) for r in self._boot_reports.values()),
                bench_count=snap.bench_count,
                engaged_count=snap.delivery_employees - snap.bench_count,
                bench_rate=snap.bench_rate,
                demand_total=int(demand_stats["total"]),
                confirmed_demand=int(demand_stats["confirmed"]),
                ris_score=ris.ris_score,
                ris_label=ris.label,
            )

        t0 = time.perf_counter()
        logger.info("=== WDOS BOOT START ===")

        # 1. Trust Engine (data + validation)
        self._trust_engine = TrustEngine()
        reports = self._trust_engine.load_and_validate()
        self._boot_reports = reports

        # 2. Intelligence layers
        self._supply = SupplyIntelligence(self._trust_engine)
        self._demand = DemandIntelligence(self._trust_engine)
        self._skill = SkillIntelligence(self._trust_engine)

        # 3. Decision Engine
        self._decision = DecisionEngine(
            self._trust_engine,
            self._supply,
            self._demand,
            self._skill,
        )

        # 4. Simulator + Memory
        self._simulator = DecisionSimulator(self._trust_engine, self._supply, self._demand)
        self._memory = DecisionMemory()

        # 5. Explainability + Forecast + Risk
        self._explainability = ExplainabilityEngine(
            self._trust_engine, self._supply, self._demand
        )
        self._forecast = ForecastEngine(
            self._trust_engine, self._supply, self._demand
        )
        self._risk = RiskIntelligence(self._trust_engine, self._supply)

        # 6. Project Health (UC1b) + Allocation Report (UC3)
        self._project_health = ProjectHealthIntelligence(self._trust_engine)
        self._allocation_report = AllocationReportIntelligence(
            self._trust_engine, self._supply
        )

        # 7. Employee 360 — assembles profiles from existing intelligence layers
        self._employee360 = EmployeeProfileIntelligence(
            self._trust_engine, self._supply, self._skill, self._risk, self._demand
        )

        # 8. Portfolio Analytics — deterministic strategic intelligence (Strategic Advisor)
        self._portfolio = PortfolioAnalytics(
            self._explainability, self._forecast, self._risk, self._demand, self._supply
        )

        self._booted = True
        elapsed = (time.perf_counter() - t0) * 1000
        snap = self._supply.get_snapshot()
        ris = self._explainability.compute_ris()
        demand_stats = self._demand.get_summary_stats()

        status = BootStatus(
            elapsed_ms=round(elapsed, 1),
            datasets_loaded=len(reports),
            critical_issues=sum(len(r.critical_issues) for r in reports.values()),
            high_issues=sum(len(r.high_issues) for r in reports.values()),
            bench_count=snap.bench_count,
            engaged_count=snap.delivery_employees - snap.bench_count,
            bench_rate=snap.bench_rate,
            demand_total=int(demand_stats["total"]),
            confirmed_demand=int(demand_stats["confirmed"]),
            ris_score=ris.ris_score,
            ris_label=ris.label,
        )

        logger.info(
            "=== WDOS BOOT COMPLETE in %.0fms | RIS=%.1f %s | bench=%d/%.1f%% ===",
            elapsed, ris.ris_score, ris.label, snap.bench_count, snap.bench_rate * 100,
        )
        return status

    # ------------------------------------------------------------------
    # Use-case methods
    # ------------------------------------------------------------------

    def recommend(
        self,
        demand_id: str,
        top_k: int = 10,
        include_resigning: bool = False,
    ) -> list[DecisionRecommendation]:
        """Rank candidates for a demand."""
        self._ensure_booted()
        return self._decision.recommend(demand_id, top_k=top_k, include_resigning=include_resigning)

    def simulate(
        self,
        employee_id: str,
        demand_id: str,
        all_recommendations: dict[str, list[DecisionRecommendation]] | None = None,
    ) -> SimulationResult:
        """Simulate assigning employee to demand — show full impact."""
        self._ensure_booted()
        if all_recommendations is None:
            recs = self.recommend(demand_id, top_k=20)
            all_recommendations = {demand_id: recs}
        return self._simulator.simulate(employee_id, demand_id, all_recommendations)

    def ris(self, as_of: date | None = None) -> RISComponents:
        """Current Resourcing Intelligence Score."""
        self._ensure_booted()
        return self._explainability.compute_ris(as_of)

    def action_queue(self) -> list:
        """Priority-ordered demand action queue for the Decision Hub."""
        self._ensure_booted()
        return self._demand.get_action_queue()

    def risk_report(self) -> Any:
        """Full risk assessment."""
        self._ensure_booted()
        return self._risk.assess()

    def forecast(self) -> Any:
        """3m and 6m supply-demand gap forecast."""
        self._ensure_booted()
        return self._forecast.compute()

    def project_health(self) -> Any:
        """UC1b: overrunning / ramp-down / delivery-risk project signals."""
        self._ensure_booted()
        return self._project_health.assess()

    def allocation_report(self) -> Any:
        """UC3: per-employee current-state allocation report (DataFrame)."""
        self._ensure_booted()
        return self._allocation_report.employee_report()

    def allocation_summary(self) -> Any:
        """UC3: aggregate allocation counts for the report header."""
        self._ensure_booted()
        return self._allocation_report.summary()

    def shadow_resources(self) -> Any:
        """UC3: employees logging time on projects with no formal allocation."""
        self._ensure_booted()
        return self._allocation_report.shadow_resources()

    def billability_data_gap(self) -> dict:
        """UC3: explicit data-gap disclosure for timesheet.is_billable."""
        return AllocationReportIntelligence.billability_data_gap()

    def employee_360(self, employee_id: str) -> Any:
        """Employee 360: full profile assembled from existing intelligence layers."""
        self._ensure_booted()
        return self._employee360.build(employee_id)

    def employee_ids(self) -> list[str]:
        """All Delivery employee IDs (for the 360 page selector)."""
        self._ensure_booted()
        return self._employee360.list_employee_ids()

    def capacity_check(self, demand_ids: list[str]) -> dict:
        """
        UC2a 'Can we take this on?': for a chosen set of pipeline demands,
        compare required FTE against available delivery capacity and quantify the
        shortfall — both overall and by COE where the demand is categorised.

        Pure read over demand + supply; no engine logic is changed. Many pipeline
        demands lack a COE tag (a known data gap), so the headline verdict uses
        the total available pool, with COE detail shown where it exists.
        """
        self._ensure_booted()
        catalog = {d.demand_id: d for d in self._demand.get_catalog()}
        chosen = [catalog[i] for i in demand_ids if i in catalog]

        # Available FTE overall and per COE (delivery employees with spare capacity)
        cap = self._supply.get_capacity_df()
        delivery = cap[cap["department"] == "Delivery"]
        total_available = float(delivery.loc[delivery["remaining_fte"] > 0, "remaining_fte"].sum())
        available_by_coe: dict[str, float] = {}
        for coe, group in delivery.groupby("coe"):
            available_by_coe[str(coe)] = float(
                group.loc[group["remaining_fte"] > 0, "remaining_fte"].sum()
            )

        # Required FTE overall and per (known) COE
        total_required = sum(d.fte_required for d in chosen)
        required_by_coe: dict[str, float] = {}
        uncategorised_fte = 0.0
        for d in chosen:
            coe = (d.required_coe or "").strip()
            if not coe or coe.lower() in ("unknown", "nan", "none"):
                uncategorised_fte += d.fte_required
            else:
                required_by_coe[coe] = required_by_coe.get(coe, 0.0) + d.fte_required

        rows = []
        for coe in sorted(required_by_coe.keys()):
            req = required_by_coe[coe]
            avail = available_by_coe.get(coe, 0.0)
            gap = avail - req
            rows.append({
                "coe": coe,
                "required_fte": round(req, 1),
                "available_fte": round(avail, 1),
                "gap_fte": round(gap, 1),
                "shortfall_fte": round(max(0.0, -gap), 1),
                "can_cover": gap >= 0,
            })

        total_gap = total_available - total_required
        return {
            "demand_count": len(chosen),
            "total_required_fte": round(total_required, 1),
            "total_available_fte": round(total_available, 1),
            "total_gap_fte": round(total_gap, 1),
            "total_shortfall_fte": round(max(0.0, -total_gap), 1),
            "headcount_equivalent": round(total_required / 100, 1),
            "can_take_on": total_gap >= 0,
            "uncategorised_fte": round(uncategorised_fte, 1),
            "by_coe": rows,
        }

    def data_fingerprint(self) -> dict:
        """Data quality summary across all 8 datasets."""
        self._ensure_booted()
        return self._explainability.data_fingerprint(self._boot_reports)

    def data_as_of(self) -> dict:
        """
        The dataset snapshot date — deliberately NOT the current system clock.

        Every raw filename encodes its export date as a 6-digit YYMMDD prefix
        (e.g. "01. 260624 employee_details.csv" = 24 Jun 2026). This parses
        that prefix across all 8 raw files and returns the newest one as the
        single "data as of" date, falling back to filesystem mtime for any
        file that doesn't match the pattern. Kept separate from `booted_at`
        (application runtime) so the UI never conflates data freshness with
        "the app is running right now".
        """
        import re
        from datetime import datetime as _dt
        from config.settings import RAW_FILES

        self._ensure_booted()
        dates: list[date] = []
        per_file: dict[str, str] = {}

        for name, path in RAW_FILES.items():
            m = re.match(r"^\d+\.\s*(\d{6})", path.name)
            d: date | None = None
            source = "mtime"
            if m:
                yy, mm, dd = int(m.group(1)[0:2]), int(m.group(1)[2:4]), int(m.group(1)[4:6])
                try:
                    d = date(2000 + yy, mm, dd)
                    source = "filename"
                except ValueError:
                    d = None
            if d is None and path.exists():
                d = _dt.fromtimestamp(path.stat().st_mtime).date()
            if d is not None:
                dates.append(d)
                per_file[name] = f"{d.isoformat()} ({source})"

        as_of = max(dates) if dates else None
        oldest = min(dates) if dates else None
        return {
            "as_of": as_of,
            "oldest_file": oldest,
            "spans_multiple_dates": bool(as_of and oldest and as_of != oldest),
            "per_file": per_file,
            "booted_at": self._boot_reports.get(
                "employee", type("_", (), {"validated_at": None})()
            ).validated_at if self._boot_reports else None,
        }

    def cost_of_indecision(self, decided_demand_ids: set[str] | None = None) -> dict:
        """Revenue at risk from undecided CONFIRMED demands."""
        self._ensure_booted()
        return self._explainability.cost_of_indecision(decided_demand_ids)

    def record_decision(self, **kwargs) -> str:
        """Persist a decision to audit log. Returns record_id."""
        self._ensure_booted()
        return self._memory.record_decision(**kwargs)

    def record_outcome(self, record_id: str, **kwargs) -> None:
        """Update outcome of a previously recorded decision."""
        self._ensure_booted()
        self._memory.record_outcome(record_id, **kwargs)

    def acceptance_rate(self, coe: str | None = None) -> dict:
        """Historical recommendation acceptance rate."""
        self._ensure_booted()
        return self._memory.get_acceptance_rate(coe=coe)

    def override_breakdown(self) -> dict:
        """Business Exception overrides grouped by reason — governance report."""
        self._ensure_booted()
        return self._memory.get_override_breakdown()

    def plan_quarter(self, demand_ids: list[str] | None = None,
                     max_solve_seconds: int = 30):
        """
        ILP Planning Mode — optimal bulk assignment across many demands at once
        (OR-Tools CP-SAT; greedy fallback if unavailable). Read-only: produces a
        plan for review, never records a decision. Daily one-at-a-time decisions
        stay in the Decision Engine + Decision Hub for governance.
        """
        self._ensure_booted()
        from optimisation.ilp_optimizer import ILPOptimizer
        ilp = ILPOptimizer(self._trust_engine, self._supply, self._demand, self._decision)
        return ilp.solve(demand_ids=demand_ids, max_solve_seconds=max_solve_seconds)

    # ------------------------------------------------------------------
    # Strategic Advisor — parallel, read-only. Deterministic maths +
    # AI narration. Never writes back into any deterministic component.
    # ------------------------------------------------------------------

    def portfolio_intelligence(self, decided_demand_ids: set[str] | None = None) -> Any:
        """Deterministic portfolio-level business intelligence (no LLM)."""
        self._ensure_booted()
        return self._portfolio.compute(decided_demand_ids)

    def value_insights(self) -> dict:
        """
        Cross-dataset business insights mined from the validated data —
        deterministic, read-only composition over the Trust Engine frames.

        Covers: ghost projects (ACTIVE with zero current staff), client
        concentration of active delivery FTE, pipeline start-date slippage,
        and the never-deployed bench cohort. Nothing here feeds back into
        scoring; these are surfaced facts, recomputable from the raw files.
        """
        self._ensure_booted()
        import pandas as pd

        emp   = self._trust_engine.get("employee")
        proj  = self._trust_engine.get("project")
        alloc = self._trust_engine.get("allocation")
        pipe  = self._trust_engine.get("pipeline")

        cur = alloc[alloc["is_current"].fillna(False) & ~alloc["is_bau"].fillna(False)]

        # ── Ghost projects: status ACTIVE, nobody currently allocated ────
        active_p = (proj[proj["project_status"].astype(str).str.upper() == "ACTIVE"]
                    .drop_duplicates("project_id"))
        staffed_now = set(cur["project_id"].dropna())
        ghost = active_p[~active_p["project_id"].isin(staffed_now)
                         & ~active_p["is_bau"].fillna(False)]
        ever_staffed = set(alloc[~alloc["is_bau"].fillna(False)]["project_id"].dropna())
        ghost_items = [{
            "project_id": str(r.project_id),
            "client_id": str(r.client_id),
            "project_type": str(getattr(r, "type_of_project", "—")),
            "had_team": r.project_id in ever_staffed,
        } for r in ghost.itertuples(index=False)]
        never_staffed_n = sum(1 for g in ghost_items if not g["had_team"])

        # ── Client concentration of active delivery FTE ──────────────────
        proj_client = proj.drop_duplicates("project_id").set_index("project_id")["client_id"]
        c2 = cur.copy()
        c2["client"] = c2["project_id"].map(proj_client)
        c2["fte"] = pd.to_numeric(c2["allocation_by_percentage"], errors="coerce").fillna(0)
        by_client = c2.groupby("client")["fte"].sum().sort_values(ascending=False)
        total_fte = float(by_client.sum()) or 1.0
        conc_rows = [{"client": str(c), "fte": float(f), "share": float(f) / total_fte}
                     for c, f in by_client.head(5).items()]

        # ── Pipeline start-date slippage (original vs likely) ─────────────
        slippage = {"with_both_dates": 0, "slipped": 0, "slip_rate": 0.0,
                    "median_days": 0, "p75_days": 0}
        if "original_requested_start_date" in pipe.columns:
            # NOTE: sample is limited to demands whose likely_start_date survived
            # the loader's date parse (~96 of 290 in the raw file — see the
            # LIKELY_START_DATE parse-loss finding in WDOS_Value_Discovery.md).
            o = pd.to_datetime(pipe["original_requested_start_date"], errors="coerce")
            l = pd.to_datetime(pipe["likely_start_date"], errors="coerce")
            both = pd.DataFrame({"o": o, "l": l}).dropna()
            both["slip"] = (both["l"] - both["o"]).dt.days
            slipped = both[both["slip"] > 0]
            if len(both):
                slippage = {
                    "with_both_dates": int(len(both)),
                    "slipped": int(len(slipped)),
                    "slip_rate": round(len(slipped) / len(both), 4),
                    "median_days": int(slipped["slip"].median()) if len(slipped) else 0,
                    "p75_days": int(slipped["slip"].quantile(0.75)) if len(slipped) else 0,
                }

        # ── Never-deployed bench cohort + seniority mix ────────────────────
        delivery = emp[emp["department_name"].astype(str).str.strip() == "Delivery"]
        busy_ids = set(cur["employee_id"].dropna())
        bench = delivery[~delivery["employee_id"].isin(busy_ids)]
        ever_ids = set(alloc[~alloc["is_bau"].fillna(False)]["employee_id"].dropna())
        never_deployed = int((~bench["employee_id"].isin(ever_ids)).sum())
        tiers = pd.to_numeric(bench["grade_tier"], errors="coerce").dropna()
        junior_share = float((tiers <= 2).mean()) if len(tiers) else 0.0

        return {
            "ghost_projects": {
                "count": len(ghost_items),
                "never_staffed": never_staffed_n,
                "expired_teams": len(ghost_items) - never_staffed_n,
                "items": ghost_items,
            },
            "client_concentration": {
                "total_active_fte": total_fte,
                "client_count": int(len(by_client)),
                "top_client": conc_rows[0]["client"] if conc_rows else "—",
                "top_share": conc_rows[0]["share"] if conc_rows else 0.0,
                "top5_share": sum(r["share"] for r in conc_rows),
                "rows": conc_rows,
            },
            "slippage": slippage,
            "bench": {
                "total": int(len(bench)),
                "never_deployed": never_deployed,
                "junior_share": junior_share,
            },
        }

    def narrate_portfolio(self, decided_demand_ids: set[str] | None = None) -> str:
        """Executive narration of the portfolio — numbers are deterministic; only prose is AI."""
        from core.llm.llm_engine import narrate_portfolio
        self._ensure_booted()
        p = self._portfolio.compute(decided_demand_ids)
        facts = PortfolioAnalytics.to_narration_facts(p)
        return narrate_portfolio(facts)

    def compare_candidates(self, demand_id: str, employee_a: str, employee_b: str) -> str:
        """Narrate a comparison of two candidates using deterministic evidence only."""
        from core.llm.llm_engine import compare_candidates
        self._ensure_booted()
        recs = self.recommend(demand_id, top_k=50)
        by_id = {r.employee_id: r for r in recs}
        ra, rb = by_id.get(employee_a), by_id.get(employee_b)
        if ra is None or rb is None:
            return "Both candidates must be eligible for this demand to compare them."
        demand = self._demand.get_demand(demand_id)
        demand_ctx = {
            "demand_id": demand_id,
            "required_coe": demand.required_coe if demand else "?",
            "client_id": demand.client_id if demand else "?",
            "fte_required": demand.fte_required if demand else 100,
        }
        def _pack(r):
            return {
                "employee_id": r.employee_id,
                "composite_score": r.composite_score,
                "track": r.track,
                "evidence": {e.factor: round(e.raw_score, 2) for e in r.evidence},
            }
        return compare_candidates(demand_ctx, _pack(ra), _pack(rb))

    # ------------------------------------------------------------------
    # LLM-powered methods
    # ------------------------------------------------------------------

    def explain_recommendation(
        self,
        rec: "DecisionRecommendation",
        demand_id: str,
    ) -> "ExplanationResult":
        """Plain-English explanation of why this candidate is recommended."""
        from core.llm.llm_engine import explain_recommendation, ExplanationResult
        self._ensure_booted()
        demand = self._demand.get_demand(demand_id)
        emp_df = self._trust_engine.get("employee")
        emp_row = emp_df[emp_df["employee_id"] == rec.employee_id]
        emp_ctx: dict = {}
        if not emp_row.empty:
            row = emp_row.iloc[0]
            emp_ctx = {
                "grade": str(row.get("grade", "?")),
                "coe": str(row.get("coe", "?")),
                "remaining_fte": row.get("remaining_fte", "?"),
            }
        demand_ctx: dict = {}
        if demand:
            demand_ctx = {
                "required_coe": demand.required_coe,
                "client_id": demand.client_id,
                "start_date": str(demand.start_date) if demand.start_date else "TBD",
                "fte_required": demand.fte_required,
                "confidence_tier": demand.confidence_tier,
            }
        return explain_recommendation(
            employee_id=rec.employee_id,
            demand_id=demand_id,
            composite_score=rec.composite_score,
            track=rec.track,
            recommendation_confidence=rec.recommendation_confidence,
            evidence=[{"factor": e.factor, "value": e.raw_score} for e in rec.evidence],
            demand_context=demand_ctx,
            employee_context=emp_ctx,
        )

    def generate_briefing(self) -> str:
        """Board-ready executive briefing paragraph from current WDOS state."""
        from core.llm.llm_engine import generate_briefing
        self._ensure_booted()
        snap = self._supply.get_snapshot()
        ris = self._explainability.compute_ris()
        risk = self._risk.assess()
        stats = self._demand.get_summary_stats()
        snapshot = {
            "ris_score": ris.ris_score,
            "ris_label": ris.label,
            "bench_count": snap.bench_count,
            "bench_rate_pct": round(snap.bench_rate * 100, 1),
            "delivery_employees": snap.delivery_employees,
            "over_allocated_count": snap.over_allocated_count,
            "confirmed_demands": int(stats["confirmed"]),
            "overdue_demands": int(stats["overdue"]),
            "total_demands": int(stats["total"]),
            "critical_risks": len(risk.critical),
            "h_capacity": round(ris.h_capacity * 100, 1),
            "h_demand": round(ris.h_demand * 100, 1),
            "h_delivery": round(ris.h_delivery * 100, 1),
            "h_pipeline": round(ris.h_pipeline * 100, 1),
            "risk_summary": risk.summary(),
        }
        return generate_briefing(snapshot)

    def parse_nl_query(self, query: str) -> dict:
        """Convert natural language workforce query to structured filter dict."""
        from core.llm.llm_engine import parse_nl_query
        return parse_nl_query(query)

    def chat(self, question: str) -> str:
        """Answer a natural language question about the current workforce state."""
        from core.llm.llm_engine import answer_question
        self._ensure_booted()
        snap  = self._supply.get_snapshot()
        ris   = self._explainability.compute_ris()
        risk  = self._risk.assess()
        stats = self._demand.get_summary_stats()
        cost  = self._explainability.cost_of_indecision()
        context = {
            "workforce_health_score": ris.ris_score,
            "health_label": ris.label,
            "staff_on_bench": snap.bench_count,
            "bench_rate_pct": round(snap.bench_rate * 100, 1),
            "delivery_employees": snap.delivery_employees,
            "overloaded_staff": snap.over_allocated_count,
            "confirmed_demands_unassigned": int(stats["confirmed"]),
            "overdue_demands": int(stats["overdue"]),
            "total_pipeline_demands": int(stats["total"]),
            "weekly_revenue_at_risk_gbp": cost.get("weekly_revenue_at_risk_gbp", 0),
            "risk_summary": risk.summary(),
            "critical_risks": len(risk.critical),
            "health_components": {
                "staff_availability_pct": round(ris.h_capacity * 100, 1),
                "demand_pressure_pct":    round(ris.h_demand * 100, 1),
                "delivery_health_pct":    round(ris.h_delivery * 100, 1),
                "pipeline_confidence_pct": round(ris.h_pipeline * 100, 1),
            },
        }
        return answer_question(question, context)

    # ------------------------------------------------------------------
    # Property accessors (for UI layers)
    # ------------------------------------------------------------------

    @property
    def supply(self) -> SupplyIntelligence:
        self._ensure_booted()
        return self._supply

    @property
    def demand(self) -> DemandIntelligence:
        self._ensure_booted()
        return self._demand

    @property
    def memory(self) -> DecisionMemory:
        self._ensure_booted()
        return self._memory

    @property
    def engine(self) -> TrustEngine:
        self._ensure_booted()
        return self._trust_engine

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _ensure_booted(self) -> None:
        if not self._booted:
            self.boot()
