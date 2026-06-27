"""
Decision Memory -- institutional memory of workforce decisions and outcomes.

Stores every decision made (or overridden) by managers with outcomes.
This is NOT ML learning -- it is structured audit memory.

Schema:
  demand_id, recommended_employee, chosen_employee, recommendation_followed,
  decision_timestamp, outcome, outcome_notes, decided_by

Enables:
  - Acceptance rate tracking (by COE, manager, demand type)
  - Outcome correlation (did following recommendations lead to better delivery?)
  - Audit trail (who decided what and when)
  - Decision Timeline visualization
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from config.settings import CACHE_DIR

logger = logging.getLogger(__name__)

DB_PATH: Path = CACHE_DIR / "decision_memory.db"

OUTCOME_OPTIONS = (
    "SUCCESSFUL_DELIVERY",
    "DELAYED",
    "CLIENT_DISSATISFIED",
    "EMPLOYEE_LEFT_MIDWAY",
    "SCOPE_CHANGED",
    "PENDING",
)

# How the decision relates to the deterministic recommendation.
DECISION_TYPES = ("ACCEPT", "EXCEPTION")

# Structured taxonomy for Business Exception overrides (governance, not ML).
# When a manager picks a mathematically-valid candidate that is NOT the top
# recommendation, they must classify WHY. This turns shadow overrides into
# reportable governance intelligence. It NEVER feeds back into scoring.
BUSINESS_REASONS = (
    "CLIENT_CONTINUITY",        # keep a person the client already trusts
    "CRITICAL_DELIVERY",        # protect an at-risk critical engagement
    "MANAGER_JUDGEMENT",        # informed call not captured by the data
    "RESOURCE_UNAVAILABLE",     # top pick unavailable in practice
    "COMMERCIAL_DECISION",      # rate / margin / commercial reason
    "SKILL_SPECIALISM",         # niche skill the model under-weighted
    "OTHER",                    # free-text in notes
)


@dataclass
class DecisionRecord:
    """Immutable record of one workforce decision."""
    demand_id: str
    recommended_employee: str       # Top recommendation from Decision Engine
    chosen_employee: str            # Actual selection (may differ)
    recommendation_followed: bool   # chosen == recommended?
    decided_by: str                 # Manager / system
    decision_timestamp: str         # ISO format
    outcome: str = "PENDING"
    outcome_notes: str = ""
    demand_client: str = ""
    demand_coe: str = ""
    decision_type: str = "ACCEPT"   # ACCEPT | EXCEPTION
    business_reason: str = ""       # one of BUSINESS_REASONS (when EXCEPTION)
    record_id: int | None = None


class DecisionMemory:
    """
    Persistent institutional memory for workforce decisions.

    Usage:
        memory = DecisionMemory()
        memory.record_decision(demand_id, "EMP100", "EMP200", decided_by="MGR_42")
        memory.record_outcome(record_id=1, outcome="SUCCESSFUL_DELIVERY")
        rate = memory.get_acceptance_rate()
    """

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or DB_PATH
        self._init_db()

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def record_decision(
        self,
        demand_id: str,
        recommended_employee: str,
        chosen_employee: str,
        decided_by: str = "SYSTEM",
        demand_client: str = "",
        demand_coe: str = "",
        business_reason: str = "",
        decision_type: str | None = None,
    ) -> int:
        """
        Record a decision. Returns the new record_id.

        If chosen != recommended, this is a Business Exception and a
        business_reason from BUSINESS_REASONS should be supplied for governance.
        decision_type is inferred when not given.
        """
        followed = recommended_employee == chosen_employee
        if decision_type is None:
            decision_type = "ACCEPT" if followed else "EXCEPTION"
        if decision_type not in DECISION_TYPES:
            raise ValueError(f"decision_type must be one of {DECISION_TYPES}")
        if business_reason and business_reason not in BUSINESS_REASONS:
            raise ValueError(f"business_reason must be one of {BUSINESS_REASONS}")
        record = DecisionRecord(
            demand_id=demand_id,
            recommended_employee=recommended_employee,
            chosen_employee=chosen_employee,
            recommendation_followed=followed,
            decided_by=decided_by,
            decision_timestamp=datetime.now().isoformat(),
            demand_client=demand_client,
            demand_coe=demand_coe,
            decision_type=decision_type,
            business_reason=business_reason,
        )
        record_id = self._insert(record)
        logger.info(
            "Decision recorded: %s -> %s (%s%s) by %s | id=%d",
            demand_id, chosen_employee, decision_type,
            f"/{business_reason}" if business_reason else "", decided_by, record_id,
        )
        return record_id

    def get_override_breakdown(self) -> dict[str, int]:
        """Count of Business Exceptions by business_reason — governance report."""
        decisions = self.get_all_decisions()
        out: dict[str, int] = {}
        for d in decisions:
            if d.decision_type == "EXCEPTION":
                key = d.business_reason or "OTHER"
                out[key] = out.get(key, 0) + 1
        return out

    def record_outcome(
        self,
        record_id: int,
        outcome: str,
        notes: str = "",
    ) -> None:
        """Update the outcome for a previously recorded decision."""
        if outcome not in OUTCOME_OPTIONS:
            raise ValueError(f"outcome must be one of {OUTCOME_OPTIONS}")
        with self._connect() as conn:
            conn.execute(
                "UPDATE decisions SET outcome=?, outcome_notes=? WHERE record_id=?",
                (outcome, notes, record_id),
            )
        logger.info("Outcome updated: record_id=%d outcome=%s", record_id, outcome)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def get_all_decisions(self) -> list[DecisionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM decisions ORDER BY decision_timestamp DESC"
            ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_decision(self, record_id: int) -> DecisionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM decisions WHERE record_id=?", (record_id,)
            ).fetchone()
        return self._row_to_record(row) if row else None

    def get_decisions_for_demand(self, demand_id: str) -> list[DecisionRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM decisions WHERE demand_id=? ORDER BY decision_timestamp DESC",
                (demand_id,),
            ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def get_acceptance_rate(
        self, coe: str | None = None, decided_by: str | None = None
    ) -> dict[str, float | int]:
        """
        Overall acceptance rate (how often managers follow recommendations).
        Can be filtered by COE or manager.
        """
        decisions = self.get_all_decisions()
        if coe:
            decisions = [d for d in decisions if d.demand_coe == coe]
        if decided_by:
            decisions = [d for d in decisions if d.decided_by == decided_by]

        if not decisions:
            return {"total": 0, "followed": 0, "acceptance_rate": 0.0}

        followed = sum(1 for d in decisions if d.recommendation_followed)
        return {
            "total": len(decisions),
            "followed": followed,
            "overridden": len(decisions) - followed,
            "acceptance_rate": round(followed / len(decisions), 4),
        }

    def get_outcome_distribution(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT outcome, COUNT(*) as cnt FROM decisions GROUP BY outcome"
            ).fetchall()
        return {r[0]: r[1] for r in rows}

    def get_timeline(self, demand_id: str) -> list[dict]:
        """Return chronological decision timeline for a demand."""
        decisions = self.get_decisions_for_demand(demand_id)
        timeline = []
        for d in decisions:
            timeline.append({
                "timestamp": d.decision_timestamp,
                "event": "DECISION_MADE",
                "employee": d.chosen_employee,
                "followed_recommendation": d.recommendation_followed,
                "outcome": d.outcome,
                "decided_by": d.decided_by,
            })
        return timeline

    def get_cost_of_indecision(self) -> dict[str, int | float]:
        """
        How many CONFIRMED demands have NO decision recorded yet?
        These are demands with legal commitment but no action taken.
        """
        all_decisions = self.get_all_decisions()
        decided_demand_ids = {d.demand_id for d in all_decisions}
        return {
            "decided_demands": len(decided_demand_ids),
            "undecided_demands": "unknown (compare with confirmed demand count)",
        }

    # ------------------------------------------------------------------
    # Database management
    # ------------------------------------------------------------------

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS decisions (
                    record_id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    demand_id          TEXT NOT NULL,
                    recommended_employee TEXT NOT NULL,
                    chosen_employee    TEXT NOT NULL,
                    recommendation_followed INTEGER NOT NULL,
                    decided_by         TEXT NOT NULL,
                    decision_timestamp TEXT NOT NULL,
                    outcome            TEXT NOT NULL DEFAULT 'PENDING',
                    outcome_notes      TEXT DEFAULT '',
                    demand_client      TEXT DEFAULT '',
                    demand_coe         TEXT DEFAULT '',
                    decision_type      TEXT NOT NULL DEFAULT 'ACCEPT',
                    business_reason    TEXT DEFAULT ''
                )
            """)
            # Migrate older databases that pre-date the governance columns.
            existing = {r[1] for r in conn.execute("PRAGMA table_info(decisions)").fetchall()}
            if "decision_type" not in existing:
                conn.execute("ALTER TABLE decisions ADD COLUMN decision_type TEXT NOT NULL DEFAULT 'ACCEPT'")
            if "business_reason" not in existing:
                conn.execute("ALTER TABLE decisions ADD COLUMN business_reason TEXT DEFAULT ''")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_demand_id ON decisions(demand_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_decided_by ON decisions(decided_by)"
            )
        logger.debug("Decision Memory database ready: %s", self._db_path)

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(str(self._db_path))

    def _insert(self, record: DecisionRecord) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """INSERT INTO decisions
                   (demand_id, recommended_employee, chosen_employee,
                    recommendation_followed, decided_by, decision_timestamp,
                    outcome, outcome_notes, demand_client, demand_coe,
                    decision_type, business_reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    record.demand_id, record.recommended_employee,
                    record.chosen_employee, int(record.recommendation_followed),
                    record.decided_by, record.decision_timestamp,
                    record.outcome, record.outcome_notes,
                    record.demand_client, record.demand_coe,
                    record.decision_type, record.business_reason,
                ),
            )
            return cursor.lastrowid

    @staticmethod
    def _row_to_record(row: tuple) -> DecisionRecord:
        return DecisionRecord(
            record_id=row[0],
            demand_id=row[1],
            recommended_employee=row[2],
            chosen_employee=row[3],
            recommendation_followed=bool(row[4]),
            decided_by=row[5],
            decision_timestamp=row[6],
            outcome=row[7],
            outcome_notes=row[8],
            demand_client=row[9],
            demand_coe=row[10],
            decision_type=row[11] if len(row) > 11 else "ACCEPT",
            business_reason=row[12] if len(row) > 12 else "",
        )
