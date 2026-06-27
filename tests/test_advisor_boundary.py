"""
Advisor Boundary Guard Tests — ADR-009.

These tests enforce the non-negotiable architectural invariant:

    The Strategic Advisor (LLM, Decision Journal, Portfolio Analytics) is a
    PARALLEL, READ-ONLY layer. It must NEVER feed back into the deterministic
    Decision Engine, optimisation, or scoring.

If any of these fail, the advisory layer has gained a write path into the
maths and the "deterministic, reproducible, unbiased" guarantee is broken.

Run: pytest tests/test_advisor_boundary.py -v
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

sys.path.insert(0, ".")


@pytest.fixture(scope="session")
def app():
    """Boot WDOSApp once for the test session."""
    import logging
    from application.orchestrator import WDOSApp
    logging.disable(logging.CRITICAL)
    wdos = WDOSApp(log_level="ERROR")
    wdos.boot()
    return wdos


DECISION_ENGINE = Path("core/decision/decision_engine.py")

# Modules the Decision Engine must NEVER import (they are downstream/advisory).
FORBIDDEN_IMPORTS = (
    "core.llm",                 # language layer
    "core.memory",             # decision journal
    "core.strategy",           # portfolio analytics
    "core.explainability",     # RIS / narration consumes the engine, not vice-versa
    "openai",                  # no model calls inside the engine
)


def _imported_modules(py_file: Path) -> set[str]:
    """Return the set of module paths imported by a Python file (AST, not runtime)."""
    tree = ast.parse(py_file.read_text(encoding="utf-8-sig"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mods.add(node.module)
    return mods


# ------------------------------------------------------------------
# AB-01: Decision Engine imports nothing from the advisory layer
# ------------------------------------------------------------------

class TestNoWritePath:
    def test_decision_engine_does_not_import_advisory_modules(self):
        mods = _imported_modules(DECISION_ENGINE)
        for forbidden in FORBIDDEN_IMPORTS:
            offenders = [m for m in mods if m == forbidden or m.startswith(forbidden + ".")]
            assert not offenders, (
                f"Decision Engine imports forbidden advisory module(s) {offenders}. "
                f"The advisor must never feed back into the deterministic engine (ADR-009)."
            )

    def test_decision_engine_takes_no_memory_dependency(self):
        """The DecisionEngine constructor must not accept a DecisionMemory/advisor arg."""
        import inspect
        from core.decision.decision_engine import DecisionEngine
        params = set(inspect.signature(DecisionEngine.__init__).parameters)
        for banned in ("memory", "decision_memory", "advisor", "llm", "portfolio"):
            assert banned not in params, (
                f"DecisionEngine.__init__ accepts '{banned}' — that is a write path "
                f"from the advisory layer into scoring (ADR-009 violation)."
            )


# ------------------------------------------------------------------
# AB-02: History factor remains inert (no acceptance-rate feedback loop)
# ------------------------------------------------------------------

class TestHistoryInert:
    def test_history_score_is_constant_placeholder(self, app):
        """
        The 'history' evidence factor must remain a fixed placeholder. If a future
        change wires the Decision Journal into history_score, recommendations would
        become biased by past human choices — exactly what ADR-009 forbids without
        an explicit new decision.
        """
        confirmed = [d for d in app.demand.get_catalog() if d.confidence_tier == "CONFIRMED"]
        assert confirmed, "No confirmed demands to test against."
        recs = app.recommend(confirmed[0].demand_id, top_k=5)
        assert recs, "Expected at least one recommendation."
        for rec in recs:
            hist = next((e for e in rec.evidence if e.factor == "history"), None)
            assert hist is not None, "history evidence factor missing."
            assert hist.raw_score == 0.5, (
                f"history raw_score is {hist.raw_score}, expected inert 0.5. "
                f"The Decision Journal appears to be feeding the engine (ADR-009 violation)."
            )


# ------------------------------------------------------------------
# AB-03: Recommendations are reproducible (deterministic)
# ------------------------------------------------------------------

class TestDeterminism:
    def test_recommendation_is_reproducible(self, app):
        confirmed = [d for d in app.demand.get_catalog() if d.confidence_tier == "CONFIRMED"]
        did = confirmed[0].demand_id
        run1 = [(r.employee_id, round(r.composite_score, 6)) for r in app.recommend(did, top_k=10)]
        run2 = [(r.employee_id, round(r.composite_score, 6)) for r in app.recommend(did, top_k=10)]
        assert run1 == run2, "Decision Engine output is not reproducible across identical calls."

    def test_recording_an_override_does_not_change_scores(self, app):
        """Recording a Business Exception must not alter subsequent recommendations."""
        confirmed = [d for d in app.demand.get_catalog() if d.confidence_tier == "CONFIRMED"]
        did = confirmed[0].demand_id
        before = [(r.employee_id, round(r.composite_score, 6)) for r in app.recommend(did, top_k=10)]
        app.record_decision(
            demand_id=did,
            recommended_employee=before[0][0],
            chosen_employee=before[-1][0] if len(before) > 1 else before[0][0],
            decided_by="GUARD_TEST",
            decision_type="EXCEPTION",
            business_reason="MANAGER_JUDGEMENT",
        )
        after = [(r.employee_id, round(r.composite_score, 6)) for r in app.recommend(did, top_k=10)]
        assert before == after, (
            "Recording an override changed the recommendations — the journal is "
            "biasing the engine (ADR-009 violation)."
        )
