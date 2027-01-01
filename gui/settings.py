"""Persistent GUI preferences, independent of the Stealth client."""

import json
import threading
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

from logger import logger

STATE_FILE = Path(__file__).resolve().parent.parent / ".uuot_state.json"
STAT_LIMIT_KEYS = ("str", "dex", "int")
MAX_STAT_VALUE = 255
DEFAULT_WALK_RADIUS = 20
MIN_WALK_RADIUS = 2
MAX_WALK_RADIUS = 50
DEFAULT_HEALTH_LIMIT = 50
MAX_HEALTH_LIMIT = 95
MAX_SKILL_TARGET = 120.0


class Settings:
    """Store the last skill and character-specific training preferences."""

    def __init__(self, path: Path = STATE_FILE) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data) -> bool:
        temp = None
        try:
            with NamedTemporaryFile(
                mode="w", dir=self.path.parent, encoding="utf-8", delete=False
            ) as stream:
                temp = Path(stream.name)
                json.dump(data, stream, indent=2)
                stream.write("\n")
            temp.replace(self.path)
            return True
        except OSError as exc:
            if temp is not None:
                with suppress(OSError):
                    temp.unlink()
            logger.warning("Could not save preferences: %s", exc)
            return False

    def last_skill(self) -> str:
        """Ignore missing, unreadable or malformed preferences."""
        choice = self._read().get("last_skill")
        return choice if isinstance(choice, str) else ""

    def save_last_skill(self, choice: str) -> None:
        """Keep training available even when the project is read-only."""
        with self._lock:
            data = self._read()
            data["last_skill"] = choice
            self._write(data)

    def containers(self, character: str) -> dict:
        """Return valid serials and bank shortcuts for one character."""
        profiles = self._read().get("containers")
        choices = profiles.get(character) if isinstance(profiles, dict) else None
        if not character or not isinstance(choices, dict):
            return {}
        return {
            key: value
            for key, value in choices.items()
            if value == "bank" or (type(value) is int and 0 < value < 0xFFFFFFFF)
        }

    def save_container(self, character: str, key: str, value) -> bool:
        """Set one choice, or forget it when cleared."""
        if not character:
            return False
        with self._lock:
            data = self._read()
            profiles = data.get("containers")
            if not isinstance(profiles, dict):
                profiles = data["containers"] = {}
            choices = profiles.get(character)
            if not isinstance(choices, dict):
                choices = profiles[character] = {}
            if value:
                choices[key] = value
            else:
                choices.pop(key, None)
                if not choices:
                    profiles.pop(character)
            return self._write(data)

    def tidy(self, character: str) -> dict:
        """Return the container serial chosen for each Tidy category."""
        profiles = self._read().get("tidy")
        choices = profiles.get(character) if isinstance(profiles, dict) else None
        if not character or not isinstance(choices, dict):
            return {}
        return {
            key: value
            for key, value in choices.items()
            if type(value) is int and 0 < value < 0xFFFFFFFF
        }

    def save_tidy(self, character: str, key: str, serial: int) -> bool:
        """Save one category's container, or forget it when the serial is 0."""
        if not character:
            return False
        with self._lock:
            data = self._read()
            profiles = data.get("tidy")
            if not isinstance(profiles, dict):
                profiles = data["tidy"] = {}
            choices = profiles.get(character)
            if not isinstance(choices, dict):
                choices = profiles[character] = {}
            if serial:
                choices[key] = serial
            else:
                choices.pop(key, None)
                if not choices:
                    profiles.pop(character)
            return self._write(data)

    def stat_limits(self, character: str) -> dict:
        """Return configured stat targets for one character."""
        profiles = self._read().get("stat_limits")
        limits = profiles.get(character) if isinstance(profiles, dict) else None
        if not character or not isinstance(limits, dict):
            return {}
        return {
            key: value
            for key in STAT_LIMIT_KEYS
            if type(value := limits.get(key)) is int and 1 <= value <= MAX_STAT_VALUE
        }

    def save_stat_limits(self, character: str, limits: dict) -> bool:
        """Save positive targets and remove unset stat limits."""
        if not character:
            return False
        with self._lock:
            data = self._read()
            profiles = data.get("stat_limits")
            if not isinstance(profiles, dict):
                profiles = data["stat_limits"] = {}
            saved = {
                key: value
                for key in STAT_LIMIT_KEYS
                if type(value := limits.get(key)) is int
                and 1 <= value <= MAX_STAT_VALUE
            }
            if saved:
                profiles[character] = saved
            else:
                profiles.pop(character, None)
                if not profiles:
                    data.pop("stat_limits", None)
            return self._write(data)

    def walk_radius(self, character: str) -> int:
        """Return one character's walking radius, or the default."""
        profiles = self._read().get("walk_radius")
        value = profiles.get(character) if isinstance(profiles, dict) else None
        if type(value) is int and MIN_WALK_RADIUS <= value <= MAX_WALK_RADIUS:
            return value
        return DEFAULT_WALK_RADIUS

    def save_walk_radius(self, character: str, value: int) -> bool:
        """Save a valid walking radius for one character."""
        if not character or not MIN_WALK_RADIUS <= value <= MAX_WALK_RADIUS:
            return False
        with self._lock:
            data = self._read()
            profiles = data.get("walk_radius")
            if not isinstance(profiles, dict):
                profiles = data["walk_radius"] = {}
            profiles[character] = value
            return self._write(data)

    def health_limit(self, character: str) -> int:
        """Return one character's gathering health limit in percent; 0 is off."""
        profiles = self._read().get("health_limit")
        value = profiles.get(character) if isinstance(profiles, dict) else None
        if type(value) is int and 0 <= value <= MAX_HEALTH_LIMIT:
            return value
        return DEFAULT_HEALTH_LIMIT

    def save_health_limit(self, character: str, value: int) -> bool:
        """Save a valid gathering health limit for one character."""
        if not character or not 0 <= value <= MAX_HEALTH_LIMIT:
            return False
        with self._lock:
            data = self._read()
            profiles = data.get("health_limit")
            if not isinstance(profiles, dict):
                profiles = data["health_limit"] = {}
            profiles[character] = value
            return self._write(data)

    def resume(self, character: str) -> bool:
        """Return whether one character resumes training after a disconnect."""
        profiles = self._read().get("resume")
        return (
            bool(character)
            and isinstance(profiles, dict)
            and profiles.get(character) is True
        )

    def save_resume(self, character: str, enabled: bool) -> bool:
        """Remember one character's choice; off is the default."""
        if not character:
            return False
        with self._lock:
            data = self._read()
            profiles = data.get("resume")
            if not isinstance(profiles, dict):
                profiles = data["resume"] = {}
            if enabled:
                profiles[character] = True
            else:
                profiles.pop(character, None)
                if not profiles:
                    data.pop("resume")
            return self._write(data)

    def queue(self, character: str, skills) -> tuple:
        """Return one character's saved (skill, target) steps and skip option."""
        profiles = self._read().get("queues")
        saved = profiles.get(character) if isinstance(profiles, dict) else None
        if not character or not isinstance(saved, dict):
            return [], False
        entries = saved.get("steps")
        steps = []
        for entry in entries if isinstance(entries, list) else ():
            if not isinstance(entry, dict):
                continue
            skill, target = entry.get("skill"), entry.get("target")
            if not isinstance(skill, str) or skill not in skills:
                continue
            if target is not None and (
                type(target) not in (int, float)
                or not 0.0 < target <= MAX_SKILL_TARGET
            ):
                continue
            steps.append((skill, None if target is None else float(target)))
        return steps, saved.get("continue_on_failure") is True

    def save_queue(self, character: str, steps, continue_on_failure: bool) -> bool:
        """Remember one character's (skill, target) steps and skip option."""
        if not character:
            return False
        with self._lock:
            data = self._read()
            profiles = data.get("queues")
            if not isinstance(profiles, dict):
                profiles = data["queues"] = {}
            profiles[character] = {
                "steps": [
                    {"skill": skill, "target": target} for skill, target in steps
                ],
                "continue_on_failure": bool(continue_on_failure),
            }
            return self._write(data)
