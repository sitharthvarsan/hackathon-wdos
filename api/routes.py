"""
FastAPI REST Layer.

Full REST surface for the platform — every Problem Statement use case plus the
supporting analytics. Responses are JSON-serialisable; the `_serialise` helper
handles dataclasses, DataFrames, dates, numpy/pandas scalars, and NaN/NaT.

Endpoints (by use case):
  1a  GET  /demands/{id}/recommend     -- ranked candidates
      POST /demands/{id}/simulate      -- what-if simulation
      POST /decisions                  -- record a decision
      GET  /decisions/{id}/timeline    -- decision timeline
  1b  GET  /project-health             -- overrunning / ramp-down / delivery risk
  2a  POST /capacity-check             -- "can we take this on?"
  2b  GET  /forecast                   -- supply-demand gap forecast
  3   GET  /allocation/report          -- current-state allocation report
      GET  /allocation/shadow          -- shadow resources
  --  GET  /health | /ris | /demands | /risk | /supply/snapshot | /data/fingerprint
"""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Workforce Decision Operating System API",
    description="WDOS REST API for resourcing decisions, RIS scoring, and risk intelligence.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# ------------------------------------------------------------------
# Shared app instance (loaded once on first request)
# ------------------------------------------------------------------
_wdos_app = None


def get_wdos():
    global _wdos_app
    if _wdos_app is None:
        import sys
        sys.path.insert(0, ".")
        from application.orchestrator import WDOSApp
        _wdos_app = WDOSApp(log_level="INFO")
        _wdos_app.boot()
    return _wdos_app


# ------------------------------------------------------------------
# Request/response models
# ------------------------------------------------------------------

class SimulateRequest(BaseModel):
    employee_id: str


class DecisionRequest(BaseModel):
    demand_id: str
    recommended_employee: str
    chosen_employee: str
    decided_by: str
    demand_client: str | None = None
    demand_coe: str | None = None


class OutcomeRequest(BaseModel):
    outcome: str
    outcome_notes: str | None = None


class CapacityCheckRequest(BaseModel):
    demand_ids: list[str]


# ------------------------------------------------------------------
# Serialisation helpers
# ------------------------------------------------------------------

def _serialise(obj: Any) -> Any:
    """Recursively serialise dataclasses, dates, frames, numpy/pandas scalars, NaN."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, (str, int)):
        return obj
    if isinstance(obj, float):
        return round(obj, 6) if obj == obj else None  # NaN -> None
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, (list, tuple)):
        return [_serialise(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _serialise(v) for k, v in obj.items()}
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _serialise(getattr(obj, k)) for k in obj.__dataclass_fields__}
    try:
        import numpy as np
        import pandas as pd
        if obj is pd.NaT or (np.isscalar(obj) and pd.isna(obj)):
            return None
        if isinstance(obj, pd.Timestamp):
            return obj.isoformat()
        if isinstance(obj, np.generic):
            return _serialise(obj.item())
        if isinstance(obj, pd.DataFrame):
            clean = obj.astype(object).where(pd.notnull(obj), None)
            return [_serialise(rec) for rec in clean.to_dict(orient="records")]
    except ImportError:
        pass
    return str(obj)


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------

@app.get("/health", tags=["System"])
def health():
    """System health check with boot status."""
    wdos = get_wdos()
    status = wdos.boot()
    return _serialise({
        "status": "ok",
        "ris_score": status.ris_score,
        "ris_label": status.ris_label,
        "bench_count": status.bench_count,
        "bench_rate": status.bench_rate,
        "datasets_loaded": status.datasets_loaded,
        "critical_data_issues": status.critical_issues,
    })


@app.get("/ris", tags=["Analytics"])
def ris_score():
    """Resourcing Intelligence Score with component breakdown."""
    wdos = get_wdos()
    ris = wdos.ris()
    return _serialise(ris)


@app.get("/demands", tags=["Demand"])
def get_demands(
    tier: str = Query(None, description="Filter by confidence tier: CONFIRMED | HIGH | PROBABILISTIC"),
    overdue_only: bool = Query(False, description="Return only overdue demands"),
):
    """Priority-ordered demand action queue."""
    wdos = get_wdos()
    queue = wdos.action_queue()
    if tier:
        queue = [d for d in queue if d.confidence_tier == tier.upper()]
    if overdue_only:
        queue = [d for d in queue if d.is_overdue]
    return _serialise(queue)


@app.get("/demands/{demand_id}/recommend", tags=["Decision"])
def recommend(
    demand_id: str,
    top_k: int = Query(10, ge=1, le=50),
    include_resigning: bool = Query(False),
):
    """Rank eligible candidates for a demand."""
    wdos = get_wdos()
    demand = wdos.demand.get_demand(demand_id)
    if demand is None:
        raise HTTPException(status_code=404, detail=f"Demand {demand_id} not found")

    recs = wdos.recommend(demand_id, top_k=top_k, include_resigning=include_resigning)
    return {
        "demand_id": demand_id,
        "demand_coe": demand.required_coe,
        "demand_client": demand.client_id,
        "fte_required": demand.fte_required,
        "confidence_tier": demand.confidence_tier,
        "candidates": _serialise(recs),
    }


@app.post("/demands/{demand_id}/simulate", tags=["Decision"])
def simulate(demand_id: str, body: SimulateRequest):
    """What-if simulation: assign employee to demand and preview consequences."""
    wdos = get_wdos()
    demand = wdos.demand.get_demand(demand_id)
    emp = wdos.supply.get_employee(body.employee_id)
    if demand is None:
        raise HTTPException(status_code=404, detail=f"Demand {demand_id} not found")
    if emp is None:
        raise HTTPException(status_code=404, detail=f"Employee {body.employee_id} not found")

    sim = wdos.simulate(body.employee_id, demand_id)
    return _serialise(sim)


@app.post("/decisions", tags=["Decision"])
def record_decision(body: DecisionRequest):
    """Record a resourcing decision to the audit log."""
    wdos = get_wdos()
    record_id = wdos.record_decision(
        demand_id=body.demand_id,
        recommended_employee=body.recommended_employee,
        chosen_employee=body.chosen_employee,
        decided_by=body.decided_by,
        demand_client=body.demand_client or "",
        demand_coe=body.demand_coe or "",
    )
    return {"record_id": record_id, "status": "recorded"}


@app.get("/decisions/{demand_id}/timeline", tags=["Decision"])
def decision_timeline(demand_id: str):
    """Chronological decision history for a demand."""
    wdos = get_wdos()
    timeline = wdos.memory.get_timeline(demand_id)
    return {
        "demand_id": demand_id,
        "count": len(timeline),
        "timeline": _serialise(timeline),
    }


@app.get("/decisions/acceptance-rate", tags=["Analytics"])
def acceptance_rate(coe: str = Query(None, description="Filter by COE")):
    """Historical recommendation acceptance rate."""
    wdos = get_wdos()
    return wdos.acceptance_rate(coe=coe)


@app.get("/risk", tags=["Analytics"])
def risk_report(severity: str = Query(None, description="CRITICAL | HIGH | MEDIUM")):
    """Full workforce risk assessment."""
    wdos = get_wdos()
    report = wdos.risk_report()
    items = report.items
    if severity:
        items = [r for r in items if r.severity == severity.upper()]
    return {
        "as_of": report.as_of.isoformat(),
        "total": len(items),
        "summary": report.summary(),
        "items": _serialise(items),
    }


@app.get("/forecast", tags=["Analytics"])
def forecast(months: int = Query(3, description="Horizon in months: 3 or 6")):
    """Supply-demand gap forecast."""
    wdos = get_wdos()
    fc = wdos.forecast()
    gaps = fc.horizon_3m if months <= 3 else fc.horizon_6m
    return {
        "as_of": fc.as_of.isoformat(),
        "horizon_months": months,
        "gaps": _serialise(gaps),
        "shortage_coes": [g.coe for g in gaps if g.shortage],
    }


@app.get("/supply/snapshot", tags=["Supply"])
def supply_snapshot():
    """Current workforce capacity snapshot."""
    wdos = get_wdos()
    snap = wdos.supply.get_snapshot()
    return {
        "as_of": snap.as_of.isoformat(),
        "total_employees": snap.total_employees,
        "delivery_employees": snap.delivery_employees,
        "bench_count": snap.bench_count,
        "bench_rate": round(snap.bench_rate, 4),
        "over_allocated_count": snap.over_allocated_count,
        "partially_available_count": snap.partially_available_count,
    }


@app.get("/project-health", tags=["Analytics"])
def project_health():
    """UC1b: overrunning / ramp-down / delivery-risk projects with decisions."""
    wdos = get_wdos()
    report = wdos.project_health()
    return {
        "as_of": report.as_of.isoformat(),
        "summary": report.summary(),
        "headcount_releasing_soon": report.headcount_releasing_soon,
        "fte_releasing_soon": report.fte_releasing_soon,
        "overrunning": _serialise(report.overrunning),
        "ramp_down": _serialise(report.ramp_down),
        "delivery_risk": _serialise(report.delivery_risk),
    }


@app.get("/allocation/report", tags=["Supply"])
def allocation_report():
    """UC3: per-employee current-state allocation report."""
    wdos = get_wdos()
    return {
        "summary": _serialise(wdos.allocation_summary()),
        "billability_data_gap": wdos.billability_data_gap(),
        "employees": _serialise(wdos.allocation_report()),
    }


@app.get("/allocation/shadow", tags=["Supply"])
def shadow_resources(limit: int = Query(200, ge=1, le=5000)):
    """UC3: employees logging time on projects with no formal allocation."""
    wdos = get_wdos()
    shadow = wdos.shadow_resources()
    return {
        "total_pairs": len(shadow),
        "shadow": _serialise(shadow.head(limit)),
    }


@app.post("/capacity-check", tags=["Decision"])
def capacity_check(body: CapacityCheckRequest):
    """UC2a 'Can we take this on?': capacity verdict for selected demands."""
    wdos = get_wdos()
    return _serialise(wdos.capacity_check(body.demand_ids))


@app.get("/data/fingerprint", tags=["System"])
def data_fingerprint():
    """Data quality summary across all 8 source datasets."""
    wdos = get_wdos()
    return wdos.data_fingerprint()
