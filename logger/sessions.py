"""Permanent storage for finished sessions, one small JSON file each."""

from __future__ import annotations

import json
import logging
import re
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_OID, uuid5

SESSION_END = "session.end"
LOG_NAME = "trainer.jsonl"
LOG_BACKUPS = 3


def sessions_dir(directory: Path) -> Path:
    """Return where finished sessions are kept inside the log directory."""
    return directory / "sessions"


def _is_finished_session(record) -> bool:
    return isinstance(record, dict) and record.get("event") == SESSION_END


def save_session(directory: Path, line: str) -> bool:
    """Keep one ``session.end`` JSON line; return False if invalid or saved."""
    try:
        record = json.loads(line)
        if not _is_finished_session(record):
            return False
        ended = datetime.fromisoformat(record["time"])
    except (KeyError, TypeError, ValueError):
        return False
    session = str(record.get("session") or "")
    if not re.fullmatch(r"[0-9a-f]{32}", session):
        # A stable ID keeps repeated imports of the same line from duplicating it.
        session = uuid5(NAMESPACE_OID, line).hex
    target = sessions_dir(directory) / f"{ended:%Y%m%dT%H%M%S}-{session}.json"
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    try:
        temp.write_text(line + "\n", encoding="utf-8")
        temp.replace(target)
    except OSError:
        with suppress(OSError):
            temp.unlink()
        raise
    return True


def import_sessions(directory: Path) -> int:
    """Save sessions still held by the rotating logs; return how many were new."""
    saved = 0
    names = [LOG_NAME, *(f"{LOG_NAME}.{idx}" for idx in range(1, LOG_BACKUPS + 1))]
    for path in (directory / name for name in names):
        if not path.is_file():
            continue
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                if SESSION_END in line:
                    saved += save_session(directory, line.strip())
    return saved


def read_sessions(directory: Path) -> list[dict]:
    """Return saved session records, skipping unreadable or malformed files."""
    records = []
    for path in sessions_dir(directory).glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if _is_finished_session(record):
            records.append(record)
    return records


class SessionFileHandler(logging.Handler):
    """Save each finished session as it is logged."""

    def __init__(self, directory: Path) -> None:
        super().__init__(logging.INFO)
        self._directory = directory

    def emit(self, record: logging.LogRecord) -> None:
        """Write finished sessions only; a failure must not stop the trainer."""
        if getattr(record, "event", None) != SESSION_END:
            return
        try:
            save_session(self._directory, self.format(record))
        except Exception:  # noqa: BLE001 - logging must never raise
            self.handleError(record)
