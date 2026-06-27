"""
Custom exceptions for the Workforce Decision Operating System.

Hierarchy:
    WDOSError                   — base for all domain errors
    ├── DataNotLoadedError      — modules called before Trust Engine ran
    ├── ValidationError         — critical data quality failure (halts pipeline)
    │   └── CriticalDataError   — unrecoverable data issue
    ├── DemandNotFoundError     — demand_id does not exist in catalog
    ├── EmployeeNotFoundError   — employee_id does not exist
    └── OptimisationError       — ILP solver failure
"""


class WDOSError(Exception):
    """Base exception for all Workforce Decision Operating System errors."""


class DataNotLoadedError(WDOSError):
    """Raised when a module is called before the Trust Engine has loaded data."""

    def __init__(self, module: str = "") -> None:
        msg = (
            f"Module '{module}' attempted to access data before the Trust Engine ran. "
            "Call TrustEngine.load_and_validate() first."
        )
        super().__init__(msg)


class ValidationError(WDOSError):
    """Raised when dataset validation fails at HIGH or CRITICAL severity."""

    def __init__(self, dataset: str, check: str, detail: str) -> None:
        super().__init__(f"[{dataset}] Validation failed — {check}: {detail}")
        self.dataset = dataset
        self.check = check
        self.detail = detail


class CriticalDataError(ValidationError):
    """Raised when a dataset has a CRITICAL issue that makes downstream analysis impossible."""


class DemandNotFoundError(WDOSError):
    def __init__(self, demand_id: str) -> None:
        super().__init__(f"Demand '{demand_id}' not found in catalog.")
        self.demand_id = demand_id


class EmployeeNotFoundError(WDOSError):
    def __init__(self, employee_id: str) -> None:
        super().__init__(f"Employee '{employee_id}' not found.")
        self.employee_id = employee_id


class OptimisationError(WDOSError):
    """Raised when the ILP solver cannot produce a feasible result."""

    def __init__(self, status: str, detail: str = "") -> None:
        super().__init__(f"ILP solver returned status '{status}'. {detail}")
        self.status = status
