"""
Employee 360 Intelligence — assembler, not a new business engine.

This module READS from the already-validated data and the existing
intelligence layers (Supply, Skill, Risk, Demand) and assembles a single
EmployeeProfile object that the UI renders. It deliberately contains NO new
scoring or ranking algorithms — skill matching reuses SkillIntelligence, the
same matcher the Decision Engine uses; availability reuses SupplyIntelligence;
risks reuse RiskIntelligence. Only presentation-level blends (e.g. a readiness
label) live here, and they are explicit and transparent.

Goal: let a Resource Manager make a staffing decision about one person without
leaving the page.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from config.settings import WEEKLY_RATE_PER_FTE_GBP
from core.demand.demand_intelligence import DemandIntelligence
from core.risk.risk_intelligence import RiskIntelligence
from core.skill.skill_intelligence import SkillIntelligence
from core.supply.supply_intelligence import SupplyIntelligence
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)

# Skill score 0–5 → plain-English proficiency
SKILL_LEVELS = {0: "Not assessed", 1: "Beginner", 2: "Foundational",
                3: "Intermediate", 4: "Advanced", 5: "Expert"}

# Competency columns are long question-text headers; map to short labels.
# Order in the source: each 'Yes/No' question is followed by its score column.
COMPETENCY_LABELS = [
    ("score",   "Client Stakeholder Management"),
    ("score.1", "Consultative Advisory"),
    ("score.2", "Techno-Functional Expertise"),
    ("score.3", "Communication"),
    ("score.4", "Navigating Ambiguity"),
]


@dataclass
class SkillBar:
    name: str
    score: int          # 0–5
    level: str          # plain-English


@dataclass
class CompetencyBar:
    name: str
    score: int          # 0–5
    demonstrated: bool


@dataclass
class ProjectHistoryItem:
    project_id: str
    client: str
    role: str
    coe: str
    start: date | None
    end: date | None
    duration_days: int
    allocation_pct: float
    status: str
    is_current: bool


@dataclass
class CurrentAllocationItem:
    project_id: str
    client: str
    allocation_pct: float
    release_date: date | None
    days_to_release: int | None
    status: str


@dataclass
class OpportunityMatch:
    demand_id: str
    client: str
    coe: str
    match_score: float          # 0–1 (presentation blend, labelled in UI)
    skill_fit: float            # 0–1
    availability_fit: float     # 0–1
    coe_fit: float              # 0–1
    fte_required: float
    weekly_revenue: float
    track: str                  # A | B
    recommendation: str         # plain-English verdict


@dataclass
class ProfileRisk:
    risk_type: str
    severity: str
    description: str


@dataclass
class EmployeeProfile:
    # ── identity / summary ──
    employee_id: str
    designation: str
    department: str
    coe: str
    location: str
    grade_tier: int
    tenure_years: float
    employment_status: str
    is_resigning: bool
    # ── capacity ──
    current_allocation_pct: float
    remaining_fte: float
    active_project_count: int
    billability_pct: float | None        # None when no current allocations / unknown
    bench_status: str                    # Bench | Allocated | Over-allocated
    next_free_date: date | None
    days_to_free: int | None
    # ── derived readiness ──
    readiness_score: int                 # 0–100 (presentation blend)
    readiness_label: str                 # Ready now | Limited | Committed
    risk_status: str                     # OK | Watch | At risk | Critical
    skill_track: str                     # A (verified) | B (estimated)
    # ── rich sections ──
    skills: list[SkillBar] = field(default_factory=list)
    competencies: list[CompetencyBar] = field(default_factory=list)
    competencies_assessed: bool = False
    project_history: list[ProjectHistoryItem] = field(default_factory=list)
    total_projects: int = 0
    avg_project_duration_days: int = 0
    repeat_clients: int = 0
    industries: list[str] = field(default_factory=list)
    current_client: str = "—"
    current_allocations: list[CurrentAllocationItem] = field(default_factory=list)
    current_manager: str = "—"
    current_team: list[str] = field(default_factory=list)
    opportunities: list[OpportunityMatch] = field(default_factory=list)
    risks: list[ProfileRisk] = field(default_factory=list)


class EmployeeProfileIntelligence:
    """Assembles an EmployeeProfile from existing validated data + intelligence layers."""

    def __init__(
        self,
        engine: TrustEngine,
        supply: SupplyIntelligence,
        skill: SkillIntelligence,
        risk: RiskIntelligence,
        demand: DemandIntelligence,
    ) -> None:
        self._engine = engine
        self._supply = supply
        self._skill = skill
        self._risk = risk
        self._demand = demand
        self._risk_report = None  # lazily cached

    # ------------------------------------------------------------------
    def list_employee_ids(self) -> list[str]:
        """All Delivery employee IDs (the ones a RM staffs)."""
        cap = self._supply.get_capacity_df()
        return sorted(cap["employee_id"].astype(str).tolist())

    def build(self, employee_id: str, as_of: date | None = None) -> EmployeeProfile | None:
        as_of = as_of or date.today()
        emp_df = self._engine.get("employee")
        row = emp_df[emp_df["employee_id"].astype(str) == str(employee_id)]
        if row.empty:
            return None
        erow = row.iloc[0]

        snap = self._supply.get_employee(employee_id)
        coe = snap.coe if snap else "Unknown"
        designation = str(erow.get("job_name", "Unknown"))

        # ── tenure ──
        doj = pd.to_datetime(erow.get("date_of_join"), errors="coerce")
        tenure_years = round((pd.Timestamp(as_of) - doj).days / 365.25, 1) if pd.notna(doj) else 0.0

        # ── capacity ──
        alloc_pct = float(snap.total_allocated_fte) if snap else 0.0
        remaining = float(snap.remaining_fte) if snap else 100.0
        active_n = int(snap.active_project_count) if snap else 0
        bench_status = ("Over-allocated" if remaining < 0
                        else "Bench" if active_n == 0 else "Allocated")

        # ── current allocations + billability + manager/team ──
        current_allocs, billability, next_free, days_free, cur_client = \
            self._current_allocations(employee_id, as_of)
        manager = str(erow.get("manager_id", "—")) if pd.notna(erow.get("manager_id")) else "—"
        team = self._current_team(employee_id, current_allocs)

        # ── skill track + skills ──
        track = self._skill.get_track(employee_id)
        skills = self._skills(employee_id)

        # ── competencies ──
        competencies, comp_assessed = self._competencies(employee_id)

        # ── project history ──
        history, total, avg_dur, repeat, industries = self._project_history(employee_id, as_of)

        # ── opportunities (reuses SkillIntelligence matcher) ──
        opportunities = self._opportunities(employee_id, coe, remaining, snap)

        # ── risks (reuses RiskIntelligence) ──
        risks = self._risks(employee_id, snap, billability, current_allocs)

        # ── derived readiness + risk status (transparent presentation blends) ──
        readiness, readiness_label = self._readiness(remaining, track, bench_status)
        risk_status = self._risk_status(risks)

        return EmployeeProfile(
            employee_id=str(employee_id),
            designation=designation,
            department=str(erow.get("department_name", "Unknown")),
            coe=coe,
            location=str(erow.get("location", "Unknown")) if pd.notna(erow.get("location")) else "Unknown",
            grade_tier=int(erow.get("grade_tier", 0)) if pd.notna(erow.get("grade_tier")) else 0,
            tenure_years=tenure_years,
            employment_status="Resigning" if bool(erow.get("is_resigning", False)) else "Active",
            is_resigning=bool(erow.get("is_resigning", False)),
            current_allocation_pct=round(alloc_pct, 1),
            remaining_fte=round(remaining, 1),
            active_project_count=active_n,
            billability_pct=billability,
            bench_status=bench_status,
            next_free_date=next_free,
            days_to_free=days_free,
            readiness_score=readiness,
            readiness_label=readiness_label,
            risk_status=risk_status,
            skill_track=track,
            skills=skills,
            competencies=competencies,
            competencies_assessed=comp_assessed,
            project_history=history,
            total_projects=total,
            avg_project_duration_days=avg_dur,
            repeat_clients=repeat,
            industries=industries,
            current_client=cur_client,
            current_allocations=current_allocs,
            current_manager=manager,
            current_team=team,
            opportunities=opportunities,
            risks=risks,
        )

    # ------------------------------------------------------------------
    # Section builders
    # ------------------------------------------------------------------

    def _current_allocations(self, employee_id, as_of):
        alloc = self._engine.get("allocation")
        proj = self._engine.get("project")
        cur = alloc[
            (alloc["employee_id"].astype(str) == str(employee_id))
            & alloc["is_current"].fillna(False)
            & ~alloc["is_bau"].fillna(False)
        ].copy()

        client_map = dict(zip(proj["project_id"].astype(str), proj["client_id"].astype(str)))
        status_map = dict(zip(proj["project_id"].astype(str), proj["project_status"].astype(str)))

        items: list[CurrentAllocationItem] = []
        billable_fte = 0.0
        total_fte = 0.0
        next_free: date | None = None
        cur_client = "—"

        for r in cur.itertuples(index=False):
            pid = str(getattr(r, "project_id", ""))
            pct = float(getattr(r, "allocation_by_percentage", 0) or 0)
            end = pd.to_datetime(getattr(r, "allocation_end_date", None), errors="coerce")
            end_d = end.date() if pd.notna(end) else None
            d2r = (end_d - as_of).days if end_d else None
            # billability proxy from resourcing_status
            rs = str(getattr(r, "resourcing_status", "") or "").upper()
            total_fte += pct
            if rs == "BILLABLE":
                billable_fte += pct
            items.append(CurrentAllocationItem(
                project_id=pid,
                client=client_map.get(pid, "—"),
                allocation_pct=round(pct, 1),
                release_date=end_d,
                days_to_release=d2r,
                status=status_map.get(pid, "ACTIVE"),
            ))
            # earliest realistic release (ignore sentinel far-future dates)
            if end_d and end_d.year < 2030:
                if next_free is None or end_d < next_free:
                    next_free = end_d

        if items:
            cur_client = items[0].client
        billability = round(100.0 * billable_fte / total_fte, 0) if total_fte > 0 else None
        days_free = (next_free - as_of).days if next_free else None
        # sort soonest-release first
        items.sort(key=lambda x: (x.days_to_release is None, x.days_to_release or 0))
        return items, billability, next_free, days_free, cur_client

    def _current_team(self, employee_id, current_allocs):
        if not current_allocs:
            return []
        alloc = self._engine.get("allocation")
        pids = {a.project_id for a in current_allocs}
        peers = alloc[
            alloc["project_id"].astype(str).isin(pids)
            & alloc["is_current"].fillna(False)
            & ~alloc["is_bau"].fillna(False)
            & alloc["employee_id"].notna()
        ]["employee_id"].astype(str).unique().tolist()
        return sorted([p for p in peers if p != str(employee_id)])[:12]

    def _skills(self, employee_id) -> list[SkillBar]:
        skill_df = self._engine.get("skill")
        rows = skill_df[skill_df["employee_id"].astype(str) == str(employee_id)]
        if rows.empty:
            return []
        # best score per subskill
        agg = (rows.dropna(subset=["subskill"])
               .groupby("subskill")["score"].max().reset_index())
        agg = agg[agg["score"] > 0].sort_values("score", ascending=False)
        out: list[SkillBar] = []
        for r in agg.itertuples(index=False):
            sc = int(r.score)
            out.append(SkillBar(name=str(r.subskill).title(), score=sc,
                                level=SKILL_LEVELS.get(sc, "—")))
        return out[:14]

    def _competencies(self, employee_id):
        comp = self._engine.get("competency")
        rows = comp[comp["employee_id"].astype(str) == str(employee_id)]
        if rows.empty:
            return [], False
        r = rows.iloc[0]
        out: list[CompetencyBar] = []
        cols = list(comp.columns)
        for score_col, label in COMPETENCY_LABELS:
            if score_col not in comp.columns:
                continue
            try:
                sc = int(r[score_col])
            except (ValueError, TypeError):
                sc = 0
            # the Yes/No column immediately precedes its score column
            idx = cols.index(score_col)
            demonstrated = False
            if idx - 1 >= 0:
                yn = str(r[cols[idx - 1]]).strip().lower()
                demonstrated = yn == "yes"
            out.append(CompetencyBar(name=label, score=sc, demonstrated=demonstrated))
        return out, True

    def _project_history(self, employee_id, as_of):
        alloc = self._engine.get("allocation")
        proj = self._engine.get("project")
        emp_df = self._engine.get("employee")
        role = "—"
        erow = emp_df[emp_df["employee_id"].astype(str) == str(employee_id)]
        if not erow.empty:
            role = str(erow.iloc[0].get("job_name", "—"))

        mine = alloc[
            (alloc["employee_id"].astype(str) == str(employee_id))
            & ~alloc["is_bau"].fillna(False)
        ].copy()
        if mine.empty:
            return [], 0, 0, 0, []

        pmeta = proj.set_index(proj["project_id"].astype(str))
        items: list[ProjectHistoryItem] = []
        clients: list[str] = []
        coes: set[str] = set()
        durations: list[int] = []

        for pid, grp in mine.groupby(mine["project_id"].astype(str)):
            start = pd.to_datetime(grp["allocation_start_date"], errors="coerce").min()
            end = pd.to_datetime(grp["allocation_end_date"], errors="coerce").max()
            pct = float(grp["allocation_by_percentage"].fillna(0).max())
            is_cur = bool(grp["is_current"].fillna(False).any())
            client, status, coe = "—", "ACTIVE", "—"
            if pid in pmeta.index:
                prow = pmeta.loc[pid]
                if isinstance(prow, pd.DataFrame):
                    prow = prow.iloc[0]
                client = str(prow.get("client_id", "—"))
                status = str(prow.get("project_status", "ACTIVE"))
                coe = str(prow.get("proposition_coe", "—")) if pd.notna(prow.get("proposition_coe")) else \
                      (str(prow.get("tech_coe", "—")) if pd.notna(prow.get("tech_coe")) else "—")
            s_d = start.date() if pd.notna(start) else None
            e_d = end.date() if pd.notna(end) else None
            dur = (e_d - s_d).days if (s_d and e_d and e_d.year < 2030) else 0
            if dur > 0:
                durations.append(dur)
            clients.append(client)
            if coe and coe != "—":
                coes.add(coe)
            items.append(ProjectHistoryItem(
                project_id=pid, client=client, role=role, coe=coe,
                start=s_d, end=e_d, duration_days=dur,
                allocation_pct=round(pct, 1), status=status, is_current=is_cur,
            ))

        # most recent first
        items.sort(key=lambda x: (x.start is None, x.start or date.min), reverse=True)
        total = len(items)
        avg_dur = int(np.mean(durations)) if durations else 0
        repeat = sum(1 for c in set(clients) if clients.count(c) > 1)
        return items, total, avg_dur, repeat, sorted(coes)

    def _opportunities(self, employee_id, coe, remaining, snap) -> list[OpportunityMatch]:
        """Score this employee against open confirmed/high demands using the SAME
        skill matcher the Decision Engine uses. Presentation blend only."""
        catalog = [d for d in self._demand.get_catalog()
                   if d.confidence_tier in ("CONFIRMED", "HIGH")]
        out: list[OpportunityMatch] = []
        for d in catalog:
            skill_fit, track = self._skill.match_employee_to_demand(
                employee_id, d.required_skills, coe_fallback=coe)
            coe_fit = 1.0 if (d.required_coe and coe and
                              d.required_coe.lower() in coe.lower()) else (
                      0.6 if d.required_coe == "Unknown" else 0.3)
            if d.fte_required > 0:
                availability_fit = min(1.0, max(0.0, remaining) / d.fte_required)
            else:
                availability_fit = 1.0
            match = 0.50 * skill_fit + 0.25 * coe_fit + 0.25 * availability_fit
            out.append(OpportunityMatch(
                demand_id=d.demand_id,
                client=d.client_id if d.client_id != "Unknown" else "Client TBC",
                coe=d.required_coe if d.required_coe != "Unknown" else "Practice TBC",
                match_score=round(match, 3),
                skill_fit=round(skill_fit, 3),
                availability_fit=round(availability_fit, 3),
                coe_fit=round(coe_fit, 3),
                fte_required=d.fte_required,
                weekly_revenue=d.fte_required / 100 * WEEKLY_RATE_PER_FTE_GBP,
                track=track,
                recommendation=self._opp_verdict(match, availability_fit),
            ))
        out.sort(key=lambda x: x.match_score, reverse=True)
        return out[:5]

    @staticmethod
    def _opp_verdict(match: float, availability: float) -> str:
        if availability < 0.2:
            return "Strong fit, but limited spare capacity — consider after current work."
        if match >= 0.70:
            return "Strong match — recommend for assignment."
        if match >= 0.50:
            return "Good match — worth shortlisting."
        return "Possible match — review skill gaps first."

    def _risks(self, employee_id, snap, billability, current_allocs) -> list[ProfileRisk]:
        out: list[ProfileRisk] = []
        if self._risk_report is None:
            self._risk_report = self._risk.assess()
        for item in self._risk_report.items:
            if str(employee_id) in [str(e) for e in item.affected_employees]:
                out.append(ProfileRisk(item.risk_type, item.severity, item.description))
        # shadow allocation (timesheet without matching allocation) is surfaced
        # by AllocationReport elsewhere; here we add quick structural flags.
        if snap and snap.remaining_fte < 0:
            if not any(r.risk_type == "OVER_ALLOCATION" for r in out):
                out.append(ProfileRisk("OVER_ALLOCATION", "HIGH",
                    f"Committed to {snap.total_allocated_fte:.0f}% FTE — over 100% capacity."))
        if snap and snap.is_resigning:
            if not any(r.risk_type == "RESIGNATION" for r in out):
                out.append(ProfileRisk("FLIGHT_RISK", "HIGH",
                    "Employee is resigning — plan succession for active work."))
        return out

    # ------------------------------------------------------------------
    # Derived presentation blends (transparent, not business scoring)
    # ------------------------------------------------------------------

    @staticmethod
    def _readiness(remaining: float, track: str, bench_status: str) -> tuple[int, str]:
        avail = max(0.0, min(1.0, remaining / 100.0))
        verified = 1.0 if track == "A" else 0.6
        score = int(round(100 * (0.65 * avail + 0.35 * verified)))
        if bench_status == "Over-allocated":
            score = min(score, 25)
        label = ("Ready now" if score >= 70 else
                 "Limited" if score >= 40 else "Committed")
        return score, label

    @staticmethod
    def _risk_status(risks: list[ProfileRisk]) -> str:
        if any(r.severity == "CRITICAL" for r in risks):
            return "Critical"
        if any(r.severity == "HIGH" for r in risks):
            return "At risk"
        if risks:
            return "Watch"
        return "OK"
