"""Delayed, non-focusing hover help for Tk controls."""

import tkinter as tk

from gui.styles import PALETTE


class Tooltip:
    """Show help while the pointer rests over a control."""

    def __init__(self, widget, text: str, wraplength: int = 280):
        self.widget = widget
        self.text = text
        self._wraplength = wraplength
        self._timer = None
        self._popup = None
        widget.bind("<Enter>", self._schedule, add="+")
        for event in ("<Leave>", "<ButtonPress>", "<Unmap>", "<Destroy>"):
            widget.bind(event, self.hide, add="+")

    def _schedule(self, event):
        self.hide(event)
        self._timer = self.widget.after(500, self.show)

    def show(self):
        """Open immediately on activation or after the hover delay."""
        self.hide()
        widget = self.widget
        if not self.text or not widget.winfo_viewable():
            return
        popup = self._popup = tk.Toplevel(widget)
        popup.withdraw()
        popup.overrideredirect(True)
        tk.Label(
            popup,
            text=self.text,
            wraplength=self._wraplength,
            justify=tk.LEFT,
            padx=9,
            pady=6,
            bg=PALETTE["fg"],
            fg=PALETTE["surface"],
        ).pack()
        popup.update_idletasks()
        x = min(
            widget.winfo_rootx(), widget.winfo_screenwidth() - popup.winfo_reqwidth()
        )
        y = widget.winfo_rooty() + widget.winfo_height() + 4
        if y + popup.winfo_reqheight() > widget.winfo_screenheight():
            y = widget.winfo_rooty() - popup.winfo_reqheight() - 4
        popup.geometry(f"+{max(0, x)}+{max(0, y)}")
        popup.deiconify()

    def hide(self, _event=None):
        """Cancel pending help and close any visible popup."""
        if self._timer is not None:
            self.widget.after_cancel(self._timer)
            self._timer = None
        if self._popup is not None:
            self._popup.destroy()
            self._popup = None
