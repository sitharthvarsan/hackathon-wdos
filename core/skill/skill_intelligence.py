"""
Skill Intelligence -- 3-layer skill matching engine.

Layer 1: Exact match  (subskill name in demand's required_skills)
Layer 2: TF-IDF cosine (fuzzy lexical similarity, threshold 0.40)
Layer 3: MiniLM semantic (sentence embeddings, 0.80 confidence discount)

Two scoring tracks:
  Track A: employees with skill data (286 employees)
           -- cosine similarity on normalised S-matrix rows
  Track B: employees without skill data (756 employees)
           -- COE population average vector (never 0, never invisible)

The 0.80 semantic discount signals "uncertain but possible" --
  a human reviewer should validate MiniLM-only matches.
"""
from __future__ import annotations

import logging
from functools import cached_property
from typing import Any

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from config.settings import (
    COE_CANONICAL,
    MINILM_CONFIDENCE_DISCOUNT,
    MINILM_SIMILARITY_THRESHOLD,
    TFIDF_SIMILARITY_THRESHOLD,
)
from core.trust.trust_engine import TrustEngine

logger = logging.getLogger(__name__)


class SkillIntelligence:
    """
    3-layer skill matching engine.

    Usage:
        skill = SkillIntelligence(engine)
        score_a = skill.match_employee_to_demand("EMP001", ["python", "spark", "dbt"])
        score_b = skill.match_coe_to_demand("Data Engineering", ["python", "spark"])
    """

    def __init__(self, engine: TrustEngine) -> None:
        self._engine = engine
        self._skill_matrix: np.ndarray | None = None
        self._employee_ids: list[str] | None = None
        self._subskill_names: list[str] | None = None
        self._coe_avg_matrix: np.ndarray | None = None
        self._coe_names: list[str] | None = None
        self._tfidf_vectorizer: TfidfVectorizer | None = None
        self._tfidf_matrix: np.ndarray | None = None
        self._minilm_model: Any = None
        self._subskill_embeddings: np.ndarray | None = None
        self._employee_set: set[str] | None = None

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def match_employee_to_demand(
        self,
        employee_id: str,
        required_skills: list[str] | tuple[str, ...],
        coe_fallback: str | None = None,
    ) -> tuple[float, str]:
        """
        Compute skill match score for one employee against a demand.

        Returns:
            (score 0.0-1.0, track "A" or "B")
        """
        if not required_skills:
            # No skill requirements: maximum skill match score
            return (1.0, "A" if self._is_track_a(employee_id) else "B")

        if self._is_track_a(employee_id):
            score = self._score_track_a(employee_id, required_skills)
            return (score, "A")
        else:
            coe = coe_fallback or "Unknown"
            score = self._score_track_b(coe, required_skills)
            return (score, "B")

    def match_coe_to_demand(
        self,
        coe: str,
        required_skills: list[str] | tuple[str, ...],
    ) -> float:
        """COE-level skill match (used for Track B employees)."""
        if not required_skills:
            return 1.0
        return self._score_track_b(coe, required_skills)

    def get_track(self, employee_id: str) -> str:
        """Return 'A' (has skill data) or 'B' (COE surrogate)."""
        return "A" if self._is_track_a(employee_id) else "B"

    def get_employee_skill_vector(self, employee_id: str) -> np.ndarray | None:
        """Return normalised skill vector for a Track A employee."""
        S, emp_ids, _ = self._get_skill_matrix()
        if employee_id not in emp_ids:
            return None
        idx = emp_ids.index(employee_id)
        row = S[idx]
        norm = np.linalg.norm(row)
        return row / norm if norm > 0 else row

    def get_matrix_stats(self) -> dict[str, Any]:
        S, emp_ids, subskills = self._get_skill_matrix()
        coe_avg, coe_names, _ = self._get_coe_avg_matrix()
        return {
            "track_a_employees": len(emp_ids),
            "subskill_count": len(subskills),
            "matrix_shape": S.shape,
            "coe_count": len(coe_names),
            "sparsity_pct": round(100.0 * (S == 0).sum() / max(1, S.size), 1),
        }

    # ------------------------------------------------------------------
    # Track A scoring
    # ------------------------------------------------------------------

    def _score_track_a(
        self,
        employee_id: str,
        required_skills: list[str] | tuple[str, ...],
    ) -> float:
        """Multi-skill score via 3 layers; average across skills then normalise 0-1."""
        S, emp_ids, subskills = self._get_skill_matrix()
        idx = emp_ids.index(employee_id)
        emp_row = S[idx]  # shape: (n_subskills,)

        skill_scores: list[float] = []
        for skill in required_skills:
            s = skill.lower().strip()
            layer1 = self._layer1_exact(s, emp_row, subskills)
            if layer1 is not None:
                skill_scores.append(layer1)
                continue
            layer2 = self._layer2_tfidf(s, emp_row)
            if layer2 is not None:
                skill_scores.append(layer2)
                continue
            layer3 = self._layer3_minilm(s, emp_row)
            skill_scores.append(layer3 if layer3 is not None else 0.0)

        if not skill_scores:
            return 0.0
        raw_avg = float(np.mean(skill_scores))
        # Normalise: max skill score is 5.0
        return min(1.0, raw_avg / 5.0)

    def _layer1_exact(
        self,
        skill: str,
        emp_row: np.ndarray,
        subskills: list[str],
    ) -> float | None:
        """Return score if skill exactly matches a subskill name."""
        if skill in subskills:
            return float(emp_row[subskills.index(skill)])
        return None

    def _layer2_tfidf(
        self,
        skill: str,
        emp_row: np.ndarray,
    ) -> float | None:
        """
        TF-IDF cosine similarity between demand skill and all subskill names.
        If best match > threshold, interpolate employee score.
        """
        vec, tfidf_matrix = self._get_tfidf()
        if vec is None:
            return None

        try:
            query_vec = vec.transform([skill])
            sims = cosine_similarity(query_vec, tfidf_matrix).flatten()
        except Exception:
            return None

        best_idx = int(np.argmax(sims))
        best_sim = float(sims[best_idx])
        if best_sim < TFIDF_SIMILARITY_THRESHOLD:
            return None

        raw_score = float(emp_row[best_idx])
        return raw_score * best_sim

    def _layer3_minilm(
        self,
        skill: str,
        emp_row: np.ndarray,
    ) -> float | None:
        """
        Semantic similarity via MiniLM sentence embeddings.
        Result is discounted by MINILM_CONFIDENCE_DISCOUNT (0.80) since
        semantic matches are less certain than lexical matches.
        """
        model, embeddings = self._get_minilm()
        if model is None or embeddings is None:
            return None

        try:
            query_emb = model.encode([skill], normalize_embeddings=True)
            sims = (embeddings @ query_emb.T).flatten()
        except Exception:
            return None

        best_idx = int(np.argmax(sims))
        best_sim = float(sims[best_idx])
        if best_sim < MINILM_SIMILARITY_THRESHOLD:
            return None

        raw_score = float(emp_row[best_idx])
        return raw_score * best_sim * MINILM_CONFIDENCE_DISCOUNT

    # ------------------------------------------------------------------
    # Track B scoring
    # ------------------------------------------------------------------

    def _score_track_b(
        self,
        coe: str,
        required_skills: list[str] | tuple[str, ...],
    ) -> float:
        """
        Score against COE population average vector.
        Never returns 0 (COE averages are always > 0 for assessed employees).
        """
        coe_avg, coe_names, subskills = self._get_coe_avg_matrix()
        canonical_coe = COE_CANONICAL.get(coe, coe)

        if canonical_coe in coe_names:
            coe_idx = coe_names.index(canonical_coe)
            coe_row = coe_avg[coe_idx]
        else:
            # Unknown COE: use mean across all COEs
            coe_row = coe_avg.mean(axis=0)

        skill_scores: list[float] = []
        for skill in required_skills:
            s = skill.lower().strip()
            layer1 = self._layer1_exact(s, coe_row, subskills)
            if layer1 is not None:
                skill_scores.append(layer1)
                continue
            layer2 = self._layer2_tfidf_coe(s, coe_row)
            if layer2 is not None:
                skill_scores.append(layer2)
                continue
            # Track B uses overall COE average as fallback score
            skill_scores.append(float(coe_row.mean()))

        if not skill_scores:
            return min(1.0, float(coe_row.mean()) / 5.0)
        raw_avg = float(np.mean(skill_scores))
        return min(1.0, raw_avg / 5.0)

    def _layer2_tfidf_coe(
        self, skill: str, coe_row: np.ndarray
    ) -> float | None:
        """TF-IDF matching against COE average vector (same as Layer 2 but different row)."""
        vec, tfidf_matrix = self._get_tfidf()
        if vec is None:
            return None
        try:
            query_vec = vec.transform([skill])
            sims = cosine_similarity(query_vec, tfidf_matrix).flatten()
        except Exception:
            return None
        best_idx = int(np.argmax(sims))
        best_sim = float(sims[best_idx])
        if best_sim < TFIDF_SIMILARITY_THRESHOLD:
            return None
        return float(coe_row[best_idx]) * best_sim

    # ------------------------------------------------------------------
    # Matrix builders (cached on first access)
    # ------------------------------------------------------------------

    @cached_property
    def _skill_matrix_cache(self) -> tuple[np.ndarray, list[str], list[str]]:
        """S matrix: (n_employees, n_subskills). Scores in 0-5 range."""
        skill_df = self._engine.get("skill")
        logger.info("Building S matrix from skill data (%d rows)...", len(skill_df))

        if "employee_id" not in skill_df.columns or "subskill" not in skill_df.columns:
            return np.zeros((0, 0)), [], []

        # Deduplicate (employee_id, subskill) keeping max score
        score_col = "score" if "score" in skill_df.columns else None
        if score_col:
            dedup = skill_df.groupby(["employee_id", "subskill"])[score_col].max().reset_index()
        else:
            dedup = skill_df.drop_duplicates(subset=["employee_id", "subskill"])
            score_col = skill_df.columns[0]

        pivot = dedup.pivot_table(
            index="employee_id",
            columns="subskill",
            values=score_col,
            aggfunc="max",
        ).fillna(0)

        S = pivot.values.astype(np.float32)
        emp_ids = list(pivot.index.astype(str))
        subskills = list(pivot.columns.astype(str))

        logger.info("S matrix built: %s | %d Track A employees | %d subskills",
                    S.shape, len(emp_ids), len(subskills))
        return S, emp_ids, subskills

    @cached_property
    def _coe_avg_matrix_cache(self) -> tuple[np.ndarray, list[str], list[str]]:
        """COE average matrix: (n_coe, n_subskills)."""
        skill_df = self._engine.get("skill")
        logger.info("Building COE average matrix...")

        if "coe" not in skill_df.columns or "subskill" not in skill_df.columns:
            return np.zeros((0, 0)), [], []

        score_col = "score" if "score" in skill_df.columns else None
        if not score_col:
            return np.zeros((0, 0)), [], []

        coe_pivot = (
            skill_df.dropna(subset=["coe", "subskill"])
            .groupby(["coe", "subskill"])[score_col]
            .mean()
            .reset_index()
            .pivot_table(index="coe", columns="subskill", values=score_col, aggfunc="mean")
            .fillna(0)
        )

        # Align subskills with S matrix
        _, _, subskills = self._skill_matrix_cache
        if subskills:
            missing = [s for s in subskills if s not in coe_pivot.columns]
            for s in missing:
                coe_pivot[s] = 0.0
            coe_pivot = coe_pivot[subskills]

        coe_avg = coe_pivot.values.astype(np.float32)
        coe_names = list(coe_pivot.index.astype(str))

        logger.info("COE avg matrix built: %s | %d COEs", coe_avg.shape, len(coe_names))
        return coe_avg, coe_names, subskills

    @cached_property
    def _tfidf_cache(self) -> tuple[TfidfVectorizer | None, np.ndarray | None]:
        """TF-IDF vectorizer + matrix for subskill names."""
        _, _, subskills = self._skill_matrix_cache
        if not subskills:
            return None, None

        logger.info("Building TF-IDF index over %d subskill names...", len(subskills))
        vec = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(2, 4),
            min_df=1,
            max_features=50_000,
        )
        tfidf_matrix = vec.fit_transform(subskills)
        logger.info("TF-IDF index built: %s", tfidf_matrix.shape)
        return vec, tfidf_matrix

    @cached_property
    def _minilm_cache(self) -> tuple[Any, np.ndarray | None]:
        """MiniLM model + subskill embeddings (optional — only if package available)."""
        from config.settings import MINILM_MODEL
        _, _, subskills = self._skill_matrix_cache
        if not subskills:
            return None, None

        try:
            from sentence_transformers import SentenceTransformer
            logger.info("Loading MiniLM model: %s ...", MINILM_MODEL)
            model = SentenceTransformer(MINILM_MODEL)
            embeddings = model.encode(
                subskills, normalize_embeddings=True, show_progress_bar=False
            )
            logger.info("MiniLM embeddings built: %s", embeddings.shape)
            return model, embeddings.astype(np.float32)
        except ImportError:
            logger.warning("sentence_transformers not installed — Layer 3 (MiniLM) disabled. "
                           "Run: pip install sentence-transformers")
            return None, None
        except Exception as exc:
            logger.warning("MiniLM init failed (%s) — Layer 3 disabled.", exc)
            return None, None

    # ------------------------------------------------------------------
    # Accessors for cached objects
    # ------------------------------------------------------------------

    def _get_skill_matrix(self) -> tuple[np.ndarray, list[str], list[str]]:
        return self._skill_matrix_cache

    def _get_coe_avg_matrix(self) -> tuple[np.ndarray, list[str], list[str]]:
        return self._coe_avg_matrix_cache

    def _get_tfidf(self) -> tuple[TfidfVectorizer | None, Any | None]:
        return self._tfidf_cache

    def _get_minilm(self) -> tuple[Any, np.ndarray | None]:
        return self._minilm_cache

    def _is_track_a(self, employee_id: str) -> bool:
        if self._employee_set is None:
            _, emp_ids, _ = self._get_skill_matrix()
            self._employee_set = set(emp_ids)
        return employee_id in self._employee_set
