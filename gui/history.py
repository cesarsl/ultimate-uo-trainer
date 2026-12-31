"""Load, format and export saved training sessions."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from logger import _LOG_DIR
from logger.sessions import read_sessions


def format_duration(seconds: float) -> str:
    """Format elapsed seconds as a compact human-readable duration."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


class HistoryRow(NamedTuple):
    """Summary of one completed training session."""

    time: str
    skill: str
    gain: float
    rate: float
    elapsed_seconds: int
    stop_reason: str
    character_id: str = ""
    character_name: str = ""
    start: float | None = None
    end: float | None = None


def load_session_history(
    directory: Path = _LOG_DIR, *, limit: int | None = None, skill: str | None = None
) -> list[HistoryRow]:
    """Load saved sessions newest-first, skipping malformed ones."""
    rows: list[HistoryRow] = []
    skill_filter = skill.casefold() if skill else None
    for record in read_sessions(directory):
        name = str(record.get("skill") or "")
        if skill_filter and name.casefold() != skill_filter:
            continue
        fields = record.get("fields")
        if not isinstance(fields, dict):
            fields = {}
        try:
            gain = float(fields.get("gain", 0.0))
            rate = float(fields.get("gain_per_hour", 0.0))
            elapsed_seconds = int(fields.get("elapsed_seconds", 0))
            start, end = (
                None if fields.get(key) is None else float(fields[key])
                for key in ("initial", "current")
            )
            time = str(record.get("time") or "")[:19].replace("T", " ")
            datetime.fromisoformat(time)
        except (TypeError, ValueError):
            continue
        rows.append(
            HistoryRow(
                time=time,
                skill=name,
                gain=gain,
                rate=rate,
                elapsed_seconds=elapsed_seconds,
                stop_reason=str(fields.get("stop_reason") or "unknown"),
                character_id=str(fields.get("character_id") or ""),
                character_name=str(fields.get("character_name") or ""),
                start=start,
                end=end,
            )
        )
    rows.sort(key=lambda row: row.time, reverse=True)
    return rows if limit is None else rows[: max(0, limit)]


def format_history_rows(rows: list[HistoryRow]) -> list[tuple[str, ...]]:
    """Format history rows for tabular display in Tk or CLI output."""
    return [
        (
            row.time,
            row.character_name or row.character_id or "—",
            row.skill,
            f"{row.gain:+.1f}",
            f"{row.rate:.1f}/h",
            format_duration(row.elapsed_seconds),
            row.stop_reason,
        )
        for row in rows
    ]


def character_labels(rows: list[HistoryRow]) -> dict[str, str]:
    """Return a distinct label per character ID, using each one's latest name."""
    names: dict[str, str] = {}
    for row in sorted(rows, key=lambda row: row.time, reverse=True):
        if not names.get(row.character_id):
            names[row.character_id] = row.character_name
    taken = list(names.values())
    labels = {}
    for key, name in names.items():
        if not key:
            labels[key] = "Not recorded"
        elif not name:
            labels[key] = key
        else:
            labels[key] = name if taken.count(name) == 1 else f"{name} ({key})"
    return labels


def export_csv(rows: list[HistoryRow], path: Path) -> None:
    """Write sessions as a CSV file that spreadsheet programs open as UTF-8."""
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "Time (UTC)",
                "Character",
                "Character ID",
                "Skill",
                "Start",
                "End",
                "Gain",
                "Gain per hour",
                "Duration (seconds)",
                "Stop reason",
            )
        )
        for row in rows:
            writer.writerow(
                (
                    row.time,
                    row.character_name,
                    row.character_id,
                    row.skill,
                    row.start,
                    row.end,
                    row.gain,
                    row.rate,
                    row.elapsed_seconds,
                    row.stop_reason,
                )
            )
