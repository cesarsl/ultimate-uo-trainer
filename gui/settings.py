"""Persistent GUI preferences, independent of the Stealth client."""

import json
from pathlib import Path

STATE_FILE = Path(__file__).resolve().parent.parent / ".uuot_state.json"


class Settings:
    """Store the last skill selected across sessions."""

    def __init__(self, path: Path = STATE_FILE) -> None:
        self.path = path

    def last_skill(self) -> str:
        """Ignore missing, unreadable or malformed preferences."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
        choice = data.get("last_skill") if isinstance(data, dict) else None
        return choice if isinstance(choice, str) else ""

    def save_last_skill(self, choice: str) -> None:
        """Keep training available even when the project is read-only."""
        try:
            self.path.write_text(
                json.dumps({"last_skill": choice}, indent=2) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass
