"""Stop gathering and run when the character is attacked or badly hurt."""

from time import monotonic

from stealth import (
    CancelTarget,
    GetType,
    GetX,
    GetY,
    GetZ,
    IsWarMode,
    MobileCanBeRenamed,
    Self,
    SetFindDistance,
)

from logger import logger
from packages.client import character, movement
from packages.client.targeting import mobile_ids
from packages.events import Alert


class DangerMixin:
    """End the session on low health or a known attacker, away from the threat.

    ``_health_limit`` is a percentage of maximum health; 0 turns this off.
    """

    _HOSTILE_NOTORIETIES = (3, 4, 5, 6)  # Attackable, criminal, enemy, murderer.
    _ATTACKABLE = 3  # Also how ServUO shows its staff.
    _PEOPLE = frozenset((0x190, 0x191, 0x25D, 0x25E, 0x29A, 0x29B))
    _THREAT_RANGE = 18
    _SAFE_DISTANCE = 14  # Beyond the reach of ServUO spells and most monsters.
    _RUN_DISTANCES = (18, 9)
    _RUN_ACCURACY = 3
    _ESCAPE_SECONDS = 30.0

    def _low_health(self) -> bool:
        hp, max_hp = character.health()
        return 0 < hp and 0 < max_hp and hp * 100 < max_hp * self._health_limit

    def _in_danger(self) -> bool:
        return self._health_limit > 0 and (bool(self._threat) or self._low_health())

    def _can_continue(self) -> bool:
        """Leave before the usual checks can end or prolong the session."""
        if not character.dead() and self._in_danger():
            self._escape()
            return False
        return super()._can_continue()

    def _escape(self) -> None:
        """Warn the user, run from attackers in view and stop the session.

        The reason is never "disconnected", so a drop while running away cannot
        send the character back into the danger.
        """
        if self._low_health():
            hp, max_hp = character.health()
            reason, cause = "low_hp", f"low health ({hp}/{max_hp})"
        else:
            reason, cause = "danger", self._threat
        logger.warning("Stopping %s: %s.", self._skill, cause)
        self._emit(Alert(f"{self._skill}: {cause}"))
        self._show(f"{cause}; getting away")
        try:
            CancelTarget()
            result = self._run_away()
        except ConnectionError:
            result = "disconnected while getting away"
        except Exception:  # noqa: BLE001 - the session must still end as danger
            logger.exception("%s: could not get away.", self._skill)
            result = "could not get away"
        self._stop_with_status(
            reason, f"{self._skill}: {cause}; {result} ({self._session_summary()})"
        )

    def _run_away(self) -> str:
        """Run until every attacker is far enough and describe the result."""
        deadline = monotonic() + self._ESCAPE_SECONDS

        def _can_run() -> bool:
            return (
                not self._stop_event.is_set()
                and monotonic() < deadline
                and character.identity() == self.character_id
                and not character.dead()
            )

        threats = self._attackers()
        if not threats:
            return "no attacker in view, so stayed in place"
        while self._nearest(threats) < self._SAFE_DISTANCE:
            start = movement.position()
            for x, y, z in self._refuges(threats):
                movement.walk_to(
                    x, y, z, self._RUN_ACCURACY, _can_run, running=True
                )
                if movement.position() != start or not _can_run():
                    break
            if character.identity() != self.character_id:
                return "disconnected while getting away"
            if character.dead():
                return "died while getting away"
            threats = self._attackers()
            if not _can_run() or movement.position() == start:
                break
        if self._nearest(threats) < self._SAFE_DISTANCE:
            return "could not get away"
        return "moved away"

    def _attackers(self) -> list:
        """List the positions of hostile mobiles, preferring those in combat.

        A merely attackable person who is not fighting is a bystander. Creatures
        still count, since a serpent surfaces before it enters combat.
        """
        SetFindDistance(self._THREAT_RANGE)
        me = Self()
        hostile = [
            serial
            for notoriety in self._HOSTILE_NOTORIETIES
            for serial in mobile_ids(notoriety)
            if serial
            and serial != me
            and not MobileCanBeRenamed(serial)
            and (
                notoriety != self._ATTACKABLE
                or IsWarMode(serial)
                or GetType(serial) not in self._PEOPLE
            )
        ]
        fighting = [serial for serial in hostile if IsWarMode(serial)]
        return [
            (int(GetX(serial)), int(GetY(serial)), int(GetZ(serial)))
            for serial in fighting or hostile
        ]

    @staticmethod
    def _nearest(threats) -> float:
        return min(
            (movement.distance(x, y) for x, y, _ in threats), default=float("inf")
        )

    def _refuges(self, threats) -> list:
        """List places to run to, those farthest from every attacker first."""
        here_x, here_y, here_z = movement.position()
        nearest = self._nearest(threats)
        places = []
        for reach in self._RUN_DISTANCES:
            ranked = []
            for dx, dy in movement.DIRECTIONS:
                x, y = here_x + dx * reach, here_y + dy * reach
                gaps = [max(abs(x - tx), abs(y - ty)) for tx, ty, _ in threats]
                if x >= 0 and y >= 0 and min(gaps) > nearest:
                    # The total separates directions with the same nearest gap.
                    total = sum(
                        abs(x - tx) + abs(y - ty) for tx, ty, _ in threats
                    )
                    ranked.append((min(gaps), total, (x, y, here_z)))
            places += [place for *_, place in sorted(ranked, reverse=True)]
        return places
