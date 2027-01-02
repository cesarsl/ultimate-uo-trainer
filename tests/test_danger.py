"""Tests for the gathering safety stop and its escape."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_events, _make_mock_window

ME, SERPENT, BIRD, PET = 0x1, 0xA1, 0xB1, 0xC1


class DangerTests(TrainerTestCase):
    """Detection and escape on an open map with a few creatures."""

    def setUp(self):
        """Place a fishing character on open ground."""
        super().setUp()
        from packages.client import movement
        from packages.fishing import Fishing

        self.emit, self.elements = _make_mock_events()
        self.trainer = Fishing(self.emit)
        self.places = {ME: [1000, 1000, 0]}
        self.notoriety = {}
        self.fighting = set()
        self.pets = set()
        self.people = set()
        self.hp = [100, 100]
        self.facing = 0
        self.blocked = lambda _x, _y: False
        self.on_step = lambda: None
        self.running = set()
        self.identity = self.trainer.character_id
        self.vectors = {value: key for key, value in movement.DIRECTIONS.items()}
        danger = "packages.gathering.danger"
        moving = "packages.client.movement"
        for module in (danger, moving):
            self._patch(f"{module}.Self", lambda: ME)
            for axis, name in enumerate(("GetX", "GetY", "GetZ")):
                self._patch(
                    f"{module}.{name}",
                    lambda serial, axis=axis: self.places[serial][axis],
                )
        self._patch(f"{moving}.GetDirection", lambda _serial: self.facing)
        self._patch(f"{moving}.GetPathArray3D", self._path)
        self._patch(f"{moving}.StepQ", self._step)
        self._patch(f"{moving}.Wait", lambda _ms: None)
        self._patch(f"{danger}.IsWarMode", lambda serial: serial in self.fighting)
        self._patch(
            f"{danger}.GetType", lambda s: 0x190 if s in self.people else 0x96
        )
        self._patch(f"{danger}.MobileCanBeRenamed", lambda s: s in self.pets)
        self._patch(f"{danger}.mobile_ids", self._mobiles)
        self._patch("packages.client.character.health", lambda: tuple(self.hp))
        self._patch("packages.client.character.identity", lambda: self.identity)
        self._patch("packages.client.character.dead", lambda: self.hp[0] <= 0)

    def _patch(self, target, new):
        patcher = patch(target, new)
        patcher.start()
        self.addCleanup(patcher.stop)
        return new

    def _mobiles(self, notoriety):
        return tuple(s for s, value in self.notoriety.items() if value == notoriety)

    def _path(self, x, y, _z, to_x, to_y, _to_z, _world, accuracy, *_rest):
        points = []
        while max(abs(x - to_x), abs(y - to_y)) > accuracy:
            x += (to_x > x) - (to_x < x)
            y += (to_y > y) - (to_y < y)
            if self.blocked(x, y):
                return []
            points.append((x, y, 0))
        return points

    def _step(self, direction, running):
        self.running.add(running)
        if self.facing == direction:
            dx, dy = self.vectors[direction]
            self.places[ME][0] += dx
            self.places[ME][1] += dy
            self.on_step()
        self.facing = direction
        return 1

    def _creature(self, serial, x, y, *, fighting=True, notoriety=4):
        self.places[serial] = [x, y, 0]
        self.notoriety[serial] = notoriety
        if fighting:
            self.fighting.add(serial)

    def _gap(self, serial):
        return max(
            abs(a - b) for a, b in zip(self.places[ME][:2], self.places[serial][:2])
        )

    def _stop(self):
        """Poll once, expect the session to end and return the cause."""
        self.assertFalse(self.trainer._can_continue())
        self.assertTrue(self.trainer._stop_event.is_set())
        return self.trainer._stop_reason, self.trainer._stop_detail

    def test_healthy_character_keeps_gathering(self):
        """A hostile creature alone is no reason to stop."""
        self._creature(SERPENT, 1003, 1000)
        self.hp = [50, 100]  # Exactly at the limit.
        self.assertTrue(self.trainer._can_continue())
        self.assertTrue(self.trainer._can_walk())
        self.assertEqual(self.places[ME], [1000, 1000, 0])

    def test_low_health_runs_away_from_the_attacker(self):
        """Run, alert the user at once and record the cause."""
        self._creature(SERPENT, 1005, 1000)
        self.hp = [40, 100]
        alerts = self.elements["alert"].Update
        self.on_step = alerts.assert_called_once
        reason, detail = self._stop()
        self.assertEqual(reason, "low_hp")
        self.assertIn("low health (40/100); moved away", detail)
        self.assertGreaterEqual(self._gap(SERPENT), 14)
        self.assertLess(self.places[ME][0], 1000)
        self.assertEqual(self.running, {True})

    def test_serpent_outcome_stops_the_next_poll(self):
        """The catch still counts, then the trainer leaves."""
        self._creature(SERPENT, 1000, 1004)
        with self.assertLogs("stealth_scripts.uuot", "WARNING"):
            self.trainer._apply_outcome("serpent", (0xA8, 1000, 1003, -5))
        self.assertFalse(self.trainer._stop_event.is_set())
        self.assertEqual(sum(self.trainer._bank_successes.values()), 1)
        reason, detail = self._stop()
        self.assertEqual(reason, "danger")
        self.assertIn("a sea serpent surfaced; moved away", detail)

    def test_zero_turns_everything_off(self):
        """Neither health nor a serpent stops the session."""
        self.trainer._health_limit = 0
        self.hp = [1, 100]
        with self.assertLogs("stealth_scripts.uuot", "WARNING"):
            self.trainer._apply_outcome("serpent", (0xA8, 1000, 1003, -5))
        self.assertTrue(self.trainer._can_continue())
        self.assertTrue(self.trainer._can_walk())

    def test_unknown_health_is_not_danger(self):
        """Zero values appear while the client is still loading."""
        for hp in ([0, 0], [10, 0], [0, 100]):
            self.hp = hp
            self.assertFalse(self.trainer._in_danger(), hp)

    def test_stays_put_without_a_visible_attacker(self):
        """Never run blindly."""
        self.hp = [10, 100]
        _, detail = self._stop()
        self.assertIn("no attacker in view", detail)
        self.assertEqual(self.places[ME], [1000, 1000, 0])

    def test_ignores_pets_and_idle_animals(self):
        """Run from the creature in combat, even toward an idle animal."""
        self._creature(SERPENT, 1005, 1000)
        self._creature(BIRD, 990, 1000, fighting=False, notoriety=3)
        self._creature(PET, 999, 1000, notoriety=3)
        self.pets.add(PET)
        self.assertEqual(self.trainer._attackers(), [(1005, 1000, 0)])

    def test_ignores_an_idle_attackable_person(self):
        """Staff and grey players nearby are no threat until they fight."""
        self._creature(PET, 1002, 1000, fighting=False, notoriety=3)
        self.people.add(PET)
        self.assertEqual(self.trainer._attackers(), [])
        self.fighting.add(PET)
        self.assertEqual(self.trainer._attackers(), [(1002, 1000, 0)])
        self.fighting.clear()
        self.notoriety[PET] = 6
        self.assertEqual(self.trainer._attackers(), [(1002, 1000, 0)])

    def test_runs_from_a_serpent_that_is_not_fighting_yet(self):
        """A serpent has just surfaced and is still idle."""
        self._creature(SERPENT, 1005, 1000, fighting=False, notoriety=3)
        self.assertEqual(self.trainer._attackers(), [(1005, 1000, 0)])

    def test_runs_between_two_attackers(self):
        """Pick the way that leaves both behind."""
        self._creature(SERPENT, 1005, 1000)
        self._creature(BIRD, 995, 1000)
        self.hp = [40, 100]
        self.assertIn("moved away", self._stop()[1])
        self.assertGreaterEqual(min(self._gap(SERPENT), self._gap(BIRD)), 14)

    def test_tries_other_directions(self):
        """A wall behind the character leaves the sides."""
        self._creature(SERPENT, 1005, 1000)
        self.blocked = lambda x, _y: x < 1000
        self.hp = [40, 100]
        self.assertIn("moved away", self._stop()[1])

    def test_reports_a_dead_end(self):
        """Stop even when there is nowhere to go."""
        self._creature(SERPENT, 1005, 1000)
        self.blocked = lambda _x, _y: True
        self.hp = [40, 100]
        reason, detail = self._stop()
        self.assertEqual(reason, "low_hp")
        self.assertIn("could not get away", detail)

    def test_pursuit_is_limited_in_time(self):
        """An attacker that keeps up cannot make the character run forever."""
        clock = [0.0]
        self._patch("packages.gathering.danger.monotonic", lambda: clock[0])
        self._creature(SERPENT, 1005, 1000)

        def follow():
            """Keep the attacker five tiles away."""
            clock[0] += 0.2
            x, y, _ = self.places[ME]
            self.places[SERPENT] = [x + 5, y, 0]

        self.on_step = follow
        self.hp = [40, 100]
        self.assertIn("could not get away", self._stop()[1])
        self.assertLess(clock[0], 31)

    def test_user_stop_ends_the_escape(self):
        """No step follows a click on Stop, and the click is the cause."""
        self._creature(SERPENT, 1005, 1000)
        self.on_step = lambda: self.trainer.terminate()
        self.hp = [40, 100]
        reason, _ = self._stop()
        self.assertEqual(reason, "manual")
        self.assertEqual(self._gap(SERPENT), 6)

    def test_drop_while_running_does_not_resume(self):
        """A disconnect here must not send the character back."""
        self._creature(SERPENT, 1005, 1000)

        def drop():
            """Lose the connection after one step."""
            self.identity = ""

        self.on_step = drop
        self.hp = [40, 100]
        reason, detail = self._stop()
        self.assertEqual(reason, "low_hp")
        self.assertIn("disconnected", detail)

    def test_unexpected_error_still_ends_as_danger(self):
        """A failed search cannot turn into a restartable error."""
        self.hp = [40, 100]
        self._patch(
            "packages.gathering.danger.mobile_ids", MagicMock(side_effect=ValueError)
        )
        with self.assertLogs("stealth_scripts.uuot", "ERROR"):
            self.assertEqual(self._stop()[0], "low_hp")

    def test_dead_character_is_reported_as_dead(self):
        """Death keeps its own reason and nothing moves."""
        self.trainer._threat = "a sea serpent surfaced"
        self.hp = [0, 100]
        self.assertEqual(self._stop()[0], "dead")

    def test_danger_is_not_hidden_by_an_interrupted_deposit(self):
        """A deposit cut short by danger must not end the session first."""
        self.hp = [40, 100]
        self.trainer._fail("unload", "could not confirm a deposit")
        self.assertIsNone(self.trainer._stop_reason)
        self.assertFalse(self.trainer._can_walk())

    def test_no_final_deposit_in_danger(self):
        """Stopping by hand while in danger moves no items."""
        self.trainer._container_position = (1000, 1001, 0)
        self.trainer._stop_reason = "manual"
        self.trainer._deposit = MagicMock(return_value=True)
        self.hp = [40, 100]
        self.trainer._finish_session()
        self.trainer._deposit.assert_not_called()
        self.hp = [90, 100]
        self.trainer._finish_session()
        self.trainer._deposit.assert_called_once()

    def test_whole_session_ends_without_casting(self):
        """Starting with low health stops before the first action."""
        self.hp = [40, 100]
        self.trainer.perform_skill = MagicMock()
        self.trainer.run()
        self.trainer.perform_skill.assert_not_called()
        self.assertEqual(self.trainer._stop_reason, "low_hp")

    def test_resume_keeps_the_limit(self):
        """A fresh trainer after a disconnect uses the same limit."""
        from packages.base.options import RunOptions
        from packages.fishing import Fishing

        self.trainer.configure(RunOptions(health_limit=70))
        self.trainer._threat = "a sea serpent surfaced"
        fresh = Fishing(self.emit)
        fresh.resume_from(self.trainer)
        self.assertEqual(fresh._health_limit, 70)
        self.assertEqual(fresh._threat, "a sea serpent surfaced")


class HealthLimitOptionTests(TrainerTestCase):
    """The saved limit, its validation and the queue."""

    def test_saved_per_character(self):
        """Default to 50 and accept 0 as off."""
        from gui.settings import Settings

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            settings = Settings(path)
            self.assertEqual(settings.health_limit("a"), 50)
            self.assertTrue(settings.save_health_limit("a", 0))
            for value in (-1, 96):
                self.assertFalse(settings.save_health_limit("a", value))
            self.assertEqual(Settings(path).health_limit("a"), 0)
            self.assertEqual(Settings(path).health_limit("b"), 50)

    def test_start_uses_and_saves_the_limit(self):
        """An invalid limit prevents starting; a valid one reaches the trainer."""
        import uuot

        from gui.settings import Settings

        with tempfile.TemporaryDirectory() as folder:
            window, elements = _make_mock_window()
            window.get_skill_choice.return_value = "Lumberjacking"
            window.get_stat_limits.return_value = dict.fromkeys(
                ("str", "dex", "int"), "0"
            )
            window.get_walk_radius.return_value = "20"
            settings = Settings(Path(folder) / "state.json")
            app = uuot.UltimateUOTrainer(window, settings)
            started = []
            with patch(
                "gui.controller.SingleSkill.run",
                lambda run: started.append(run._options.health_limit),
            ):
                for text in ("", "-5", "96", "half"):
                    window.get_health_limit.return_value = text
                    app._on_start()
                    self.assertIn(
                        "Stop below health",
                        elements["status_bar"].Update.call_args.args[0],
                    )
                self.assertEqual(started, [])
                window.get_health_limit.return_value = "35"
                app._on_start()
                app._thread.join(timeout=5)
            self.assertEqual(started, [35])
            self.assertEqual(settings.health_limit(app.selection.character_id), 35)

    def test_locked_while_training(self):
        """The field cannot change during a session."""
        from gui.controls import lock_skill_controls

        window, elements = _make_mock_window()
        lock_skill_controls(window, True)
        elements["health_limit"].Update.assert_called_with(disabled=True)

    def test_danger_ends_the_queue(self):
        """Skipping failed skills must not continue beside an attacker."""
        from packages.base.options import RunOptions
        from packages.queue import QueueStep, SkillQueue

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillValue.return_value = 10.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        seen = []

        class _Gatherer:
            """End in danger."""

            def __init__(self, _emit):
                self.character_id = "TestShard:99999"
                self._stop_reason = None
                self._stop_detail = ""

            def configure(self, options):
                """Record the applied limit."""
                seen.append(options.health_limit)

            def run(self):
                """Stop beside an attacker."""
                from packages.base.options import SessionResult

                return SessionResult("danger")

        queue = SkillQueue(
            emit,
            [QueueStep("Fishing", 50.0), QueueStep("Mining", 50.0)],
            options=RunOptions(health_limit=65),
            continue_on_failure=True,
        )
        trainers = {"Fishing": _Gatherer, "Mining": _Gatherer}
        with patch.dict("packages.queue.SKILL_TRAINERS", trainers), patch.dict(
            "packages.registry.SKILL_TRAINERS", trainers
        ):
            self.assertEqual(queue.run(), "danger")
        self.assertEqual(seen, [65])


if __name__ == "__main__":
    unittest.main()
