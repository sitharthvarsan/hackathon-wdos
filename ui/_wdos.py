"""
Shared WDOS application instance for Streamlit multi-page app.

WHY THIS MODULE EXISTS
  @st.cache_resource is keyed by function identity, not module location.
  If each page defines its own get_app(), Streamlit creates a separate
  boot sequence per page — meaning 3 x 7-second cold starts.

  This module defines get_app() exactly once. All pages import it from
  here, so @st.cache_resource serves the same warm instance to every page.

USAGE IN PAGES
  from ui._wdos import get_app, cached_recommend, cached_risk, cached_forecast
  app = get_app()

CACHING STRATEGY
  @st.cache_resource : WDOSApp (the engine + all intelligence layers)
    - Lives for the full server session
    - Invalidated only on server restart or force_reload=True
    - Shared across ALL users and pages in a single process

  @st.cache_data(ttl=...) : per-query results (recommendations, risk, forecast)
    - Keyed by function arguments (demand_id, top_k, etc.)
    - Expires on TTL; stale results do not block the user
    - Arguments starting with _ are excluded from the cache key
      (used for the app instance, which is not hashable)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv(Path(__file__).parent.parent / ".env", override=True)

import streamlit as st


@st.cache_resource(show_spinner="Booting WDOS engine... (first load ~10s)")
def get_app():
    """
    Boot the WDOSApp once and cache it for the lifetime of the Streamlit server.
    Returns a fully initialised WDOSApp instance.
    """
    from application.orchestrator import WDOSApp
    log_level = os.environ.get("WDOS_LOG_LEVEL", "WARNING")
    app = WDOSApp(log_level=log_level)
    app.boot()
    return app


# ---------------------------------------------------------------------------
# Cached data functions
# Prefix app with _ so Streamlit does not attempt to hash the WDOSApp object.
# ---------------------------------------------------------------------------

@st.cache_data(ttl=300, show_spinner=False)
def cached_recommend(_app, demand_id: str, top_k: int = 10, include_resigning: bool = False):
    """
    Cache recommend() results for 5 minutes per (demand_id, top_k) pair.
    Prevents re-running the 3-layer skill matching on every Streamlit interaction.
    """
    return _app.recommend(demand_id, top_k=top_k, include_resigning=include_resigning)


@st.cache_data(ttl=120, show_spinner=False)
def cached_simulate(_app, employee_id: str, demand_id: str):
    """Cache simulation results for 2 minutes. Simulations are pure (no state change)."""
    return _app.simulate(employee_id, demand_id)


@st.cache_data(ttl=600, show_spinner="Analysing risks...")
def cached_risk(_app):
    """Cache the full risk report for 10 minutes. Risk doesn't change during a session."""
    return _app.risk_report()


@st.cache_data(ttl=600, show_spinner="Computing forecast...")
def cached_forecast(_app):
    """Cache the supply-demand forecast for 10 minutes."""
    return _app.forecast()


@st.cache_data(ttl=600, show_spinner="Scanning project health...")
def cached_project_health(_app):
    """UC1b: overrunning / ramp-down / delivery-risk projects. Cached 10 min."""
    return _app.project_health()


@st.cache_data(ttl=600, show_spinner="Building allocation report...")
def cached_allocation_report(_app):
    """UC3: per-employee current-state allocation DataFrame. Cached 10 min."""
    return _app.allocation_report()


@st.cache_data(ttl=600, show_spinner=False)
def cached_allocation_summary(_app):
    """UC3: aggregate allocation counts. Cached 10 min."""
    return _app.allocation_summary()


@st.cache_data(ttl=600, show_spinner="Detecting shadow resources...")
def cached_shadow(_app):
    """UC3: shadow employee-project pairs. Cached 10 min."""
    return _app.shadow_resources()


@st.cache_data(ttl=300, show_spinner=False)
def cached_capacity_check(_app, demand_ids_tuple: tuple):
    """UC2a: 'can we take this on?' for a chosen set of demands. Cached 5 min."""
    return _app.capacity_check(list(demand_ids_tuple))


@st.cache_data(ttl=60, show_spinner=False)
def cached_ris(_app):
    """Cache the RIS score for 1 minute — lightweight, but no need to recompute on every click."""
    return _app.ris()


@st.cache_data(ttl=60, show_spinner=False)
def cached_cost_of_indecision(_app, decided_ids_tuple: tuple):
    """
    Cache the cost-of-indecision calculation.
    decided_ids_tuple must be a tuple (not a set) because sets are not hashable by Streamlit.
    """
    return _app.cost_of_indecision(set(decided_ids_tuple))


# ---------------------------------------------------------------------------
# LLM-powered cached functions
# ---------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner="Generating AI explanation...")
def cached_explain(_app, employee_id: str, demand_id: str,
                   composite_score: float, track: str, recommendation_confidence: str):
    """
    Cache LLM recommendation explanation for 1 hour.
    Keyed by (employee_id, demand_id, score, track) — same inputs → same explanation.
    The OpenRouter API call is ~300ms; caching prevents redundant calls on re-render.
    """
    from core.ports import DecisionRecommendation
    recs = _app.recommend(demand_id, top_k=20)
    rec = next((r for r in recs if r.employee_id == employee_id), None)
    if rec is None:
        from core.llm.llm_engine import ExplanationResult
        return ExplanationResult(
            employee_id=employee_id,
            demand_id=demand_id,
            headline=f"{employee_id} — score {composite_score:.3f}",
            detail="Candidate details unavailable.",
            confidence_note=f"Track {track}",
        )
    return _app.explain_recommendation(rec, demand_id)


@st.cache_data(ttl=600, show_spinner="Building employee profile...")
def cached_employee_360(_app, employee_id: str):
    """Cache the assembled Employee 360 profile for 10 minutes."""
    return _app.employee_360(employee_id)


@st.cache_data(ttl=1800, show_spinner=False)
def cached_employee_ids(_app):
    """Cache the list of Delivery employee IDs for the 360 selector."""
    return _app.employee_ids()


@st.cache_data(ttl=300, show_spinner=False)
def cached_portfolio(_app, decided_key: tuple = ()):
    """Deterministic portfolio intelligence (no LLM). decided_key keys the cache."""
    return _app.portfolio_intelligence(set(decided_key) if decided_key else None)


@st.cache_data(ttl=600, show_spinner=False)
def cached_insights(_app):
    """Cross-dataset mined insights (ghost projects, concentration, slippage, bench cohort)."""
    return _app.value_insights()


@st.cache_data(ttl=1800, show_spinner=False)
def cached_data_as_of(_app):
    """Dataset snapshot date (from filenames, not the system clock). Cached 30 min."""
    return _app.data_as_of()


@st.cache_data(ttl=1800, show_spinner=False)
def cached_project_index(_app):
    """Lightweight (project_id, client_id) list for the global search. Cached 30 min."""
    df = _app.engine.get("project").drop_duplicates("project_id")
    return list(zip(df["project_id"].astype(str), df["client_id"].astype(str)))


@st.cache_data(ttl=1800, show_spinner="Generating strategic narrative...")
def cached_portfolio_narration(_app, decided_key: tuple = ()):
    """AI narration of the portfolio (numbers are deterministic; prose is AI)."""
    return _app.narrate_portfolio(set(decided_key) if decided_key else None)


@st.cache_data(ttl=600, show_spinner="Comparing candidates...")
def cached_compare(_app, demand_id: str, emp_a: str, emp_b: str):
    """AI comparison of two candidates using deterministic evidence."""
    return _app.compare_candidates(demand_id, emp_a, emp_b)


@st.cache_data(ttl=1800, show_spinner="Generating executive briefing...")
def cached_briefing(_app):
    """
    Cache the LLM executive briefing for 30 minutes.
    Uses gpt-4o (higher quality); caching is essential to avoid per-click API cost.
    """
    return _app.generate_briefing()


@st.cache_data(ttl=300, show_spinner=False)
def cached_parse_nl_query(_app, query: str):
    """Parse natural language workforce query to structured filter. Cached 5 minutes."""
    return _app.parse_nl_query(query)


@st.cache_data(ttl=600, show_spinner=False)
def cached_chat(_app, question: str):
    """Answer a natural language question about workforce state. Cached 10 minutes."""
    return _app.chat(question)
