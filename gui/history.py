"""Read-only session history loader and popup table from trainer JSON logs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

from logger import _LOG_DIR


def _format_duration(seconds: float) -> str:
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


def _log_files(directory: Path) -> list[Path]:
    files = [directory / "trainer.jsonl"]
    files.extend(directory / f"trainer.jsonl.{idx}" for idx in (1, 2, 3))
    return [path for path in files if path.is_file()]


def load_session_history(
    directory: Path = _LOG_DIR, *, limit: int = 50, skill: str | None = None
) -> list[HistoryRow]:
    """Load recent ``session.end`` records newest-first, skipping bad lines."""
    rows: list[HistoryRow] = []
    skill_filter = skill.casefold() if skill else None
    for path in _log_files(directory):
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in content.splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict) or record.get("event") != "session.end":
                continue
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
            except (TypeError, ValueError):
                continue
            rows.append(
                HistoryRow(
                    time=str(record.get("time") or "")[:19].replace("T", " "),
                    skill=name,
                    gain=gain,
                    rate=rate,
                    elapsed_seconds=elapsed_seconds,
                    stop_reason=str(fields.get("stop_reason") or "unknown"),
                )
            )
    rows.sort(key=lambda row: row.time, reverse=True)
    return rows[: max(0, limit)]


def format_history_rows(rows: list[HistoryRow]) -> list[tuple[str, ...]]:
    """Format history rows for tabular display in Tk or CLI output."""
    return [
        (
            row.time,
            row.skill,
            f"{row.gain:+.1f}",
            f"{row.rate:.1f}/h",
            _format_duration(row.elapsed_seconds),
            row.stop_reason,
        )
        for row in rows
    ]


def show_history_window(parent, directory: Path = _LOG_DIR) -> None:
    """Open a read-only Toplevel window showing recent training sessions."""
    import tkinter as tk
    from tkinter import ttk

    existing = getattr(parent, "_uuot_history_window", None)
    if existing is not None:
        try:
            if existing.winfo_exists():
                existing.lift()
                existing.focus_set()
                return
        except tk.TclError:
            pass

    window = tk.Toplevel(parent)
    parent._uuot_history_window = window
    window.title("Session History")
    window.geometry("700x360")
    window.transient(parent)
    window.bind("<Escape>", lambda _event: window.destroy())
    columns = ("time", "skill", "gain", "rate", "duration", "reason")
    headings = ("Time (UTC)", "Skill", "Gain", "Rate", "Duration", "Stop reason")
    widths = (150, 150, 65, 75, 85, 130)

    tree = ttk.Treeview(window, columns=columns, show="headings")
    for col, heading, width in zip(columns, headings, widths):
        tree.heading(col, text=heading)
        tree.column(col, width=width, anchor="w")
    for values in format_history_rows(load_session_history(directory)):
        tree.insert("", "end", values=values)

    scrollbar = ttk.Scrollbar(window, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    tree.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")
