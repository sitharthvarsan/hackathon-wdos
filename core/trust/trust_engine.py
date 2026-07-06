"""
Trust Engine -- the single data gate for the Workforce Decision Operating System.

Responsibilities:
  1. Load all 8 source datasets via dataset-specific loaders
  2. Validate each dataset, classify issues by severity
  3. Write validated DataFrames to data/validated/*.parquet
  4. Write human-readable JSON quality reports to data/validated/reports/
  5. Expose validated data through a simple get(name) interface

Every other module reads from TrustEngine.get(name) -- never from raw files.
The Trust Engine is idempotent: calling load_and_validate() twice is safe.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, date
from pathlib import Path
from typing import Any

import pandas as pd

from config.settings import RAW_FILES, VALIDATED_FILES, REPORTS_DIR, DELIVERY_DEPARTMENT
from core.exceptions import DataNotLoadedError
from core.ports import DatasetReport, ValidationIssue
from core.trust.loaders import (
    load_employee,
    load_project,
    load_allocation,
    load_timesheet,
    load_skill,
    load_competency,
    load_pipeline,
    load_wsr,
)
from core.trust.validators import (
    validate_employee,
    validate_project,
    validate_allocation,
    validate_timesheet,
    validate_skill,
    validate_pipeline,
    validate_wsr,
)

logger = logging.getLogger(__name__)


class TrustEngine:
    """
    Central data trust layer.

    Usage:
        engine = TrustEngine()
        reports = engine.load_and_validate()
        employees = engine.get("employee")
    """

    def __init__(self) -> None:
        self._data: dict[str, pd.DataFrame] = {}
        self._reports: dict[str, DatasetReport] = {}
        self._loaded = False

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def load_and_validate(self, force_reload: bool = False) -> dict[str, DatasetReport]:
        """Load, validate, and cache all datasets."""
        if self._loaded and not force_reload:
            logger.info("TrustEngine already loaded -- returning cached data.")
            return self._reports

        t0 = time.perf_counter()
        logger.info("=" * 60)
        logger.info("Trust Engine -- starting load and validate")
        logger.info("=" * 60)

        self._data = {}
        self._reports = {}

        self._load_employee()
        self._load_project()
        self._load_allocation()
        self._load_timesheet()
        self._load_skill()
        self._load_competency()
        self._load_pipeline()
        self._load_wsr()

        self._write_parquet()
        self._write_reports()

        self._loaded = True
        elapsed = time.perf_counter() - t0
        logger.info("=" * 60)
        logger.info("Trust Engine complete in %.2fs", elapsed)
        self._log_summary()
        logger.info("=" * 60)

        return self._reports

    def get(self, name: str) -> pd.DataFrame:
        """Return validated DataFrame by name."""
        if not self._loaded:
            raise DataNotLoadedError(f"TrustEngine.get('{name}')")
        if name not in self._data:
            available = list(self._data.keys())
            raise KeyError(f"Dataset '{name}' not found. Available: {available}")
        return self._data[name]

    # Backward-compatible alias — some call sites use get_validated().
    def get_validated(self, name: str) -> pd.DataFrame:
        """Alias for get(); kept so older references never break."""
        return self.get(name)

    def is_loaded(self) -> bool:
        return self._loaded

    def get_report(self, name: str) -> DatasetReport | None:
        return self._reports.get(name)

    def get_all_reports(self) -> dict[str, DatasetReport]:
        return dict(self._reports)

    # ------------------------------------------------------------------
    # Private loaders
    # ------------------------------------------------------------------

    def _load_employee(self) -> None:
        name = "employee"
        try:
            df = load_employee(RAW_FILES[name])
            issues = validate_employee(df)
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=issues,
            )
            self._log_report(self._reports[name])
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    def _load_project(self) -> None:
        name = "project"
        try:
            df = load_project(RAW_FILES[name])
            issues = validate_project(df)
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=issues,
            )
            self._log_report(self._reports[name])
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    def _load_allocation(self) -> None:
        name = "allocation"
        try:
            project_df = self._data.get("project", pd.DataFrame())
            df = load_allocation(RAW_FILES[name], project_df)

            emp_ids: set[str] = set()
            proj_ids: set[str] = set()
            if "employee_id" in self._data.get("employee", pd.DataFrame()).columns:
                emp_ids = set(self._data["employee"]["employee_id"].dropna().astype(str))
            if "project_id" in project_df.columns:
                proj_ids = set(project_df["project_id"].dropna().astype(str))

            issues = validate_allocation(df, emp_ids, proj_ids)
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=issues,
            )
            self._log_report(self._reports[name])
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    def _load_timesheet(self) -> None:
        name = "timesheet"
        try:
            df = load_timesheet(RAW_FILES[name])
            issues = validate_timesheet(df)
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=issues,
            )
            self._log_report(self._reports[name])
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    def _load_skill(self) -> None:
        name = "skill"
        try:
            df = load_skill(RAW_FILES[name])
            emp_ids: set[str] = set()
            if "employee_id" in self._data.get("employee", pd.DataFrame()).columns:
                emp_ids = set(self._data["employee"]["employee_id"].dropna().astype(str))
            issues = validate_skill(df, emp_ids)
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=issues,
            )
            self._log_report(self._reports[name])
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    def _load_competency(self) -> None:
        name = "competency"
        try:
            df = load_competency(RAW_FILES[name])
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=[],
            )
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    def _load_pipeline(self) -> None:
        name = "pipeline"
        try:
            df = load_pipeline(RAW_FILES[name])
            issues = validate_pipeline(df)
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=issues,
            )
            self._log_report(self._reports[name])
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    def _load_wsr(self) -> None:
        name = "wsr"
        try:
            df = load_wsr(RAW_FILES[name])
            proj_ids: set[str] = set()
            if "project_id" in self._data.get("project", pd.DataFrame()).columns:
                proj_ids = set(self._data["project"]["project_id"].dropna().astype(str))
            issues = validate_wsr(df, proj_ids)
            self._data[name] = df
            self._reports[name] = DatasetReport(
                dataset=name,
                validated_at=datetime.now().isoformat(),
                raw_rows=len(df),
                valid_rows=len(df),
                issues=issues,
            )
            self._log_report(self._reports[name])
        except Exception as exc:
            logger.error("FATAL: Could not load %s: %s", name, exc, exc_info=True)
            raise

    # ------------------------------------------------------------------
    # Parquet writing
    # ------------------------------------------------------------------

    def _write_parquet(self) -> None:
        logger.info("Writing validated Parquet files")
        for name, df in self._data.items():
            out_path = VALIDATED_FILES[name]
            try:
                df_out = df.copy()
                # Convert date objects to ISO strings for Parquet compatibility
                for col in df_out.columns:
                    if df_out[col].dtype == object:
                        sample = df_out[col].dropna().head(3)
                        if len(sample) > 0 and hasattr(sample.iloc[0], "year"):
                            df_out[col] = df_out[col].astype(str).replace("None", None)
                df_out.to_parquet(out_path, index=False, engine="pyarrow")
                logger.debug("Parquet written: %s (%d rows)", out_path.name, len(df_out))
            except Exception as exc:
                logger.warning("Could not write Parquet for %s: %s", name, exc)

    # ------------------------------------------------------------------
    # Report writing
    # ------------------------------------------------------------------

    def _write_reports(self) -> None:
        logger.info("Writing quality reports to %s", REPORTS_DIR)
        for name, report in self._reports.items():
            out_path = REPORTS_DIR / f"{name}_quality_report.json"
            try:
                report_dict = {
                    "dataset": report.dataset,
                    "validated_at": report.validated_at,
                    "raw_rows": report.raw_rows,
                    "valid_rows": report.valid_rows,
                    "issue_count_by_severity": self._severity_summary(report.issues),
                    "issues": [
                        {
                            "severity": i.severity,
                            "check": i.check,
                            "description": i.description,
                            "count": i.count,
                            "pct": i.pct,
                            "action": i.action,
                            "sample": [str(s) for s in i.sample[:5]],
                        }
                        for i in report.issues
                    ],
                }
                def _serial(obj):
                    import numpy as np
                    if isinstance(obj, (np.integer,)): return int(obj)
                    if isinstance(obj, (np.floating,)): return float(obj)
                    raise TypeError(f"Not serializable: {type(obj)}")
                out_path.write_text(
                    json.dumps(report_dict, indent=2, ensure_ascii=False, default=_serial),
                    encoding="utf-8",
                )
            except Exception as exc:
                logger.warning("Could not write report for %s: %s", name, exc)

    @staticmethod
    def _severity_summary(issues: list[ValidationIssue]) -> dict[str, int]:
        counts: dict[str, int] = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0, "INFO": 0}
        for issue in issues:
            counts[issue.severity] = counts.get(issue.severity, 0) + 1
        return counts

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------

    def _log_report(self, report: DatasetReport) -> None:
        by_sev: dict[str, list[str]] = {}
        for issue in report.issues:
            by_sev.setdefault(issue.severity, []).append(issue.check)
        if by_sev.get("CRITICAL"):
            logger.error("[%s] CRITICAL: %s", report.dataset.upper(), by_sev["CRITICAL"])
        if by_sev.get("HIGH"):
            logger.warning("[%s] HIGH: %s", report.dataset.upper(), by_sev["HIGH"])
        logger.info("[%s] %d rows | CRITICAL=%d HIGH=%d MEDIUM=%d INFO=%d",
                    report.dataset.upper(), report.raw_rows,
                    len(by_sev.get("CRITICAL", [])),
                    len(by_sev.get("HIGH", [])),
                    len(by_sev.get("MEDIUM", [])),
                    len(by_sev.get("INFO", [])))

    def _log_summary(self) -> None:
        total_critical = sum(len(r.critical_issues) for r in self._reports.values())
        total_high = sum(len(r.high_issues) for r in self._reports.values())
        logger.info("Quality: %d CRITICAL | %d HIGH across %d datasets",
                    total_critical, total_high, len(self._reports))

        emp = self._data.get("employee", pd.DataFrame())
        alloc = self._data.get("allocation", pd.DataFrame())
        pipeline = self._data.get("pipeline", pd.DataFrame())

        logger.info("--- Business Metrics ---")
        logger.info("  Employees:        %d", len(emp))
        if "department_name" in emp.columns:
            delivery = (emp["department_name"].str.strip() == DELIVERY_DEPARTMENT).sum()
            logger.info("  Delivery dept:    %d", delivery)
        if "is_bau" in alloc.columns and "is_current" in alloc.columns:
            non_bau_current = alloc[alloc["is_current"] & ~alloc["is_bau"]]
            logger.info("  Non-BAU current:  %d allocations", len(non_bau_current))
            if "employee_id" in non_bau_current.columns:
                engaged = non_bau_current["employee_id"].nunique()
                logger.info("  Engaged emps:     %d", engaged)
        if "is_sow_confirmed" in pipeline.columns:
            logger.info("  SOW confirmed:    %d demands", int(pipeline["is_sow_confirmed"].sum()))
