"""
Structured logging configuration.

Single call to configure() sets up:
- Console handler at INFO level
- Rotating file handler at DEBUG level  (data/cache/logs/wdos.log)

All modules obtain their logger via:
    import logging
    logger = logging.getLogger(__name__)
"""
import logging
import logging.handlers
from pathlib import Path


_CONFIGURED = False


def configure(log_dir: Path | None = None, level: str = "INFO") -> None:
    """Configure logging for the entire application. Idempotent."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    from config.settings import LOG_DIR
    _log_dir = log_dir or LOG_DIR
    _log_dir.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)-40s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console — INFO and above
    console = logging.StreamHandler()
    console.setLevel(getattr(logging, level.upper(), logging.INFO))
    console.setFormatter(fmt)
    root.addHandler(console)

    # Rotating file — DEBUG and above (max 10 MB, 3 backups)
    file_handler = logging.handlers.RotatingFileHandler(
        filename=_log_dir / "wdos.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    # Silence noisy third-party loggers
    for noisy in ("urllib3", "httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _CONFIGURED = True
