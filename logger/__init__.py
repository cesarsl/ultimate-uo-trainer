"""Console and rotating JSON logs for Stealth training sessions."""

import json
import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4

from logger.sessions import (
    LOG_BACKUPS,
    LOG_NAME,
    SessionFileHandler,
    import_sessions,
)

logger = logging.getLogger("stealth_scripts.uuot")
_session = ContextVar("uuot_session", default=None)
_LOG_DIR = Path(__file__).resolve().parent.parent / "logs"


class _JsonFormatter(logging.Formatter):
    def format(self, record):
        """Write one JSON object per line, including multiline exceptions."""
        utc = timezone.utc  # Stealth also runs Python 3.8-3.10.
        data = {
            "time": datetime.fromtimestamp(record.created, utc).isoformat(),
            "level": record.levelname,
            "event": getattr(record, "event", "message"),
            "message": record.getMessage(),
        }
        context = _session.get()
        if context:
            data.update(context)
        if hasattr(record, "fields"):
            data["fields"] = record.fields
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False, default=str)


def configure_logging(directory: Path = _LOG_DIR) -> None:
    """Configure only this application's logger, once per Stealth launch."""
    level = os.getenv("UUOT_LOG_LEVEL", "INFO").strip().upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        level = "INFO"
    # Handlers apply the chosen level, so session history is kept at any level.
    logger.setLevel(min(logging.getLevelName(level), logging.INFO))
    logger.propagate = False
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    console = logging.StreamHandler()
    console.setLevel(level)
    console.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
    logger.addHandler(console)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        output = RotatingFileHandler(
            directory / LOG_NAME,
            maxBytes=2 * 1024 * 1024,
            backupCount=LOG_BACKUPS,
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("File logging unavailable; using console only: %s", exc)
        return
    output.setLevel(level)
    output.setFormatter(_JsonFormatter())
    logger.addHandler(output)
    sessions = SessionFileHandler(directory)
    sessions.setFormatter(_JsonFormatter())
    logger.addHandler(sessions)
    try:
        import_sessions(directory)
    except OSError as exc:
        logger.warning("Could not import earlier sessions: %s", exc)


@contextmanager
def training_session(skill: str):
    """Attach one run ID and skill to every log emitted by this trainer."""
    token = _session.set({"session": uuid4().hex, "skill": skill})
    try:
        yield
    finally:
        _session.reset(token)


def log_event(event: str, message: str, *args, level=logging.INFO, **fields):
    """Keep console messages readable and file diagnostics machine-readable."""
    logger.log(level, message, *args, extra={"event": event, "fields": fields})
