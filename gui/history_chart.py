"""Line chart of accumulated skill gain across saved sessions."""

from __future__ import annotations

import math
import tkinter as tk
from datetime import datetime, timedelta

from gui.history import HistoryRow
from gui.styles import PALETTE

_LEFT, _RIGHT, _TOP, _BOTTOM = 52, 16, 14, 26


def gain_points(rows: list[HistoryRow]) -> list[tuple[datetime, float, HistoryRow]]:
    """Return (time, running total, session) at each session's start and end."""
    points = []
    total = 0.0
    for row in sorted(rows, key=lambda row: row.time):
        ended = datetime.fromisoformat(row.time)
        started = ended - timedelta(seconds=max(0, row.elapsed_seconds))
        if points:
            started = max(started, points[-1][0])
        points.append((started, total, row))
        total = round(total + row.gain, 1)
        points.append((ended, total, row))
    return points


def axis_ticks(low: float, high: float, count: int = 4) -> list[float]:
    """Return round values covering a range, about ``count`` steps apart."""
    raw = max(high - low, 0.1) / count
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= raw * 0.999)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [round(idx * step, 6) for idx in range(first, max(last, first + 1) + 1)]


def _date_format(span: timedelta) -> str:
    if span < timedelta(days=2):
        return "%b %d %H:%M"
    return "%b %d" if span < timedelta(days=300) else "%b %Y"


class GainChart(tk.Canvas):
    """Draw one running total and describe the session under the pointer."""

    def __init__(self, parent, height: int = 170) -> None:
        super().__init__(
            parent, height=height, bg=PALETTE["surface"], highlightthickness=0
        )
        self._points = []
        self._ends = []  # (x, y, total, session)
        self.bind("<Configure>", lambda _event: self._draw())
        self.bind("<Motion>", lambda event: self._hover(event.x))
        self.bind("<Leave>", lambda _event: self.delete("hover"))

    def show(self, rows: list[HistoryRow]) -> None:
        """Replace the plotted sessions."""
        self._points = gain_points(rows)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        self._ends = []
        width, height = self.winfo_width(), self.winfo_height()
        right, bottom = width - _RIGHT, height - _BOTTOM
        if right - _LEFT < 50 or bottom - _TOP < 30:
            return
        if not self._points:
            self.create_text(
                width / 2, height / 2, text="No sessions to show", fill=PALETTE["muted"]
            )
            return
        first, last = self._points[0][0], self._points[-1][0]
        span = max(last - first, timedelta(minutes=1))
        totals = [total for _time, total, _row in self._points]
        ticks = axis_ticks(min(totals), max(totals))
        low, high = ticks[0], ticks[-1]

        def x_at(when: datetime) -> float:
            """Return the horizontal position of a time."""
            return _LEFT + (when - first) / span * (right - _LEFT)

        def y_at(value: float) -> float:
            """Return the vertical position of a total."""
            return bottom - (value - low) / (high - low) * (bottom - _TOP)

        for value in ticks:
            y = y_at(value)
            self.create_line(_LEFT, y, right, y, fill=PALETTE["status_bg"])
            self.create_text(
                _LEFT - 8, y, text=f"{value:g}", anchor="e", fill=PALETTE["muted"]
            )
        self._draw_dates(first, span, bottom)
        line = [xy for when, total, _row in self._points
                for xy in (x_at(when), y_at(total))]
        self.create_line(*line, fill=PALETTE["gold"], width=2, joinstyle="round")
        self._ends = [
            (x_at(when), y_at(total), total, row)
            for when, total, row in self._points[1::2]
        ]
        self._dot(*self._ends[-1][:2])

    def _draw_dates(self, first: datetime, span: timedelta, bottom: int) -> None:
        right = self.winfo_width() - _RIGHT
        steps = max(1, min(4, (right - _LEFT) // 130))
        pattern, previous = _date_format(span), ""
        for idx in range(steps + 1):
            text = (first + span * (idx / steps)).strftime(pattern)
            if text == previous:
                continue
            previous = text
            anchor = "nw" if idx == 0 else "ne" if idx == steps else "n"
            self.create_text(
                _LEFT + idx / steps * (right - _LEFT),
                bottom + 7,
                text=text,
                anchor=anchor,
                fill=PALETTE["muted"],
            )

    def _dot(self, x: float, y: float, tag: str = "line") -> None:
        self.create_oval(
            x - 5, y - 5, x + 5, y + 5,
            fill=PALETTE["gold"], outline=PALETTE["surface"], width=2, tags=tag,
        )

    def _hover(self, pointer: int) -> None:
        self.delete("hover")
        if not self._ends:
            return
        x, y, total, row = min(self._ends, key=lambda end: abs(end[0] - pointer))
        self.create_line(
            x, _TOP, x, self.winfo_height() - _BOTTOM,
            fill=PALETTE["border"], tags="hover",
        )
        self._dot(x, y, "hover")
        on_left = x > self.winfo_width() / 2
        label = self.create_text(
            x - 16 if on_left else x + 16,
            _TOP + 8,
            text=f"{row.skill} {row.gain:+.1f}\nTotal {total:+.1f}\n{row.time[:16]}",
            anchor="ne" if on_left else "nw",
            fill=PALETTE["surface"],
            tags="hover",
        )
        left, top, right, bottom = self.bbox(label)
        box = self.create_rectangle(
            left - 8, top - 5, right + 8, bottom + 5,
            fill=PALETTE["fg"], outline="", tags="hover",
        )
        self.tag_lower(box, label)
