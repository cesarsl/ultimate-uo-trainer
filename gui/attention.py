"""Draw attention to a window that is in the background."""

from __future__ import annotations

import sys

from logger import logger

_FLASH_TASKBAR = 0x2
_FLASH_UNTIL_FOCUSED = 0xC


class Attention:
    """Sound an alert and mark the window title until the user returns."""

    def __init__(self, root, title: str) -> None:
        self._root = root
        self._title = title
        self._marked = False
        root.bind_all("<FocusIn>", self._clear, add="+")

    def alert(self, message: str) -> None:
        """Ring the bell; mark and flash the window unless it has focus."""
        self._root.bell()
        if self._root.tk.call("focus"):
            return
        self._marked = True
        self._root.title(f"● {message} - {self._title}")
        if sys.platform == "win32":
            _flash_taskbar(self._root)

    def _clear(self, _event=None) -> None:
        if self._marked:
            self._marked = False
            self._root.title(self._title)


def _flash_taskbar(root) -> None:
    """Flash the Windows taskbar button without taking focus."""
    try:
        import ctypes
        from ctypes import wintypes

        class _FlashInfo(ctypes.Structure):
            _fields_ = (
                ("cbSize", wintypes.UINT),
                ("hwnd", wintypes.HWND),
                ("dwFlags", wintypes.DWORD),
                ("uCount", wintypes.UINT),
                ("dwTimeout", wintypes.DWORD),
            )

        info = _FlashInfo(
            ctypes.sizeof(_FlashInfo),
            int(root.wm_frame(), 16),
            _FLASH_TASKBAR | _FLASH_UNTIL_FOCUSED,
            0,
            0,
        )
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except (AttributeError, OSError, ValueError) as exc:
        logger.debug("Could not flash the taskbar: %s", exc)
