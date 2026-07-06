"""
Domain interfaces — Protocols and shared domain dataclasses.

Every module in core/ depends on these types, never on concrete implementations.
This enforces the hexagonal boundary: modules talk to each other through contracts,
not through direct imports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd
import numpy as np


# ---------------------------------------------------------------------------
# Domain dataclasses  (plain data, no business logic)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EmployeeSnapshot:
    """Immutable workforce supply state for a single employee."""
    employee_id: str
    job_name: str
    grade_tier: int
    department: str
    coe: str                    # Canonical COE name
    location: str
    is_resigning: bool
    remaining_fte: float        # 0–100+
    active_project_count: int
    total_allocated_fte: float  # Sum of allocation_by_percentage (non-BAU, current)


@dataclass(frozen=True)
class DemandRecord:
    """A single resourcing demand from the pipeline."""
    demand_id: str
    client_id: str
    project_name: str
    required_grade_min: int
    required_coe: str
    required_skills: tuple[str, ...]
    fte_required: float
    start_date: date | None
    probability: float
    confidence_tier: str        # CONFIRMED | HIGH | PROBABILISTIC
    deal_stage: str
    data_confidence: str        # HIGH | MEDIUM | LOW
    is_overdue: bool = False
    request_received: date | None = None   # when the RM request landed (drives demand ageing)
    duration_weeks: float | None = None    # engagement length from pipeline; None = unspecified

    @property
    def age_days(self) -> int | None:
        """Days since the request was received — None when the pipeline has no date."""
        if self.request_received is None:
            return None
        return max(0, (date.today() - self.request_received).days)


@dataclass
class EvidenceItem:
    """One factor in a decision recommendation with its score and explanation."""
    factor: str
    raw_score: float
    weight: float
    weighted_score: float
    explanation: str
    source_rows: list[str] = field(default_factory=list)


@dataclass
class DecisionRecommendation:
    """A recommended employee–demand pairing with full evidence chain."""
    employee_id: str
    demand_id: str
    composite_score: float
    track: str                          # A (verified skills) | B (surrogate)
    recommendation_confidence: str      # HIGH | MEDIUM | LOW
    data_confidence: str                # HIGH | MEDIUM | LOW (from demand)
    evidence: list[EvidenceItem] = field(default_factory=list)
    fragmentation_penalty: float = 1.0
    at_risk_penalty: float = 1.0


@dataclass
class SupplySnapshot:
    """Workforce supply state at a point in time."""
    as_of: date
    total_employees: int
    delivery_employees: int
    bench_count: int
    over_allocated_count: int
    partially_available_count: int
    bench_rate: float
    employee_capacity: pd.DataFrame     # employee_id, remaining_fte, active_project_count, total_allocated_fte


@dataclass
class ValidationIssue:
    """A single data quality issue found during Trust Engine validation."""
    severity: str           # CRITICAL | HIGH | MEDIUM | LOW | INFO
    check: str
    description: str
    count: int
    pct: float = 0.0
    action: str = "FLAGGED"
    sample: list = field(default_factory=list)


@dataclass
class DatasetReport:
    """Validation report for one dataset."""
    dataset: str
    validated_at: str
    raw_rows: int
    valid_rows: int
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def critical_issues(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "CRITICAL"]

    @property
    def high_issues(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "HIGH"]

    def has_blocking_issues(self) -> bool:
        return len(self.critical_issues) > 0


@dataclass
class RISComponents:
    """Decomposed Resourcing Intelligence Score."""
    h_capacity: float
    h_demand: float
    h_delivery: float
    h_pipeline: float
    ris_score: float
    label: str
    as_of: date


# ---------------------------------------------------------------------------
# Protocols — interfaces that concrete modules must implement
# ---------------------------------------------------------------------------

@runtime_checkable
class IDataStore(Protocol):
    """Provides access to validated datasets."""
    def get(self, name: str) -> pd.DataFrame: ...
    def is_loaded(self) -> bool: ...


@runtime_checkable
class ISupplyIntelligence(Protocol):
    def get_snapshot(self, as_of: date | None = None) -> SupplySnapshot: ...
    def get_employee(self, employee_id: str) -> EmployeeSnapshot | None: ...


@runtime_checkable
class IDemandIntelligence(Protocol):
    def get_catalog(self) -> list[DemandRecord]: ...
    def get_demand(self, demand_id: str) -> DemandRecord | None: ...
    def get_confirmed(self) -> list[DemandRecord]: ...
    def get_overdue(self, as_of: date | None = None) -> list[DemandRecord]: ...


@runtime_checkable
class IDecisionEngine(Protocol):
    def recommend(
        self,
        demand_id: str,
        top_k: int = 10,
        as_of: date | None = None,
    ) -> list[DecisionRecommendation]: ...
