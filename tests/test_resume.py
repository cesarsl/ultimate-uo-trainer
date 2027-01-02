"""Tests for resuming training after Stealth reconnects."""

import tempfile
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_events, _make_mock_window

CHARACTER = "TestShard:99999"
CONTAINER = 0x2222


class _Clock:
    """Advance time only when the code under test waits."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class _StopEvent:
    """Stand in for an event whose wait moves the fake clock."""

    def __init__(self, clock, stop_after=None):
        self.clock = clock
        self.stop_at = None if stop_after is None else clock.now + stop_after
        self.stopped = False

    def is_set(self):
        """Report a stop once its time has come."""
        return self.stopped or (
            self.stop_at is not None and self.clock.now >= self.stop_at
        )

    def set(self):
        """Stop now."""
        self.stopped = True

    def wait(self, seconds):
        """Move the clock instead of sleeping."""
        self.clock.now += seconds
        return self.is_set()


class ReconnectorTests(TrainerTestCase):
    """Check when a dropped run may go on."""

    def setUp(self):
        """Use a fake clock and a connected character by default."""
        super().setUp()
        from packages import resume
        from packages.client import inventory

        self.resume = resume
        self.inventory = inventory
        inventory.forget_unconfirmed_moves()
        self.addCleanup(inventory.forget_unconfirmed_moves)
        self.clock = _Clock()
        self.offline_for = 0.0
        self.character = CHARACTER
        self.emit, self.elements = _make_mock_events()
        self._patch("packages.resume.monotonic", self.clock)
        self._patch("packages.resume.character.identity", self._identity)
        self._patch("packages.resume.inventory.find_ids", lambda *_a, **_k: (1,))
        self.is_container = self._patch(
            "packages.resume.IsContainer", MagicMock(return_value=True)
        )
        self.exists = self._patch(
            "packages.resume.IsObjectExists", MagicMock(return_value=True)
        )
        self.parent = self._patch(
            "packages.resume.GetParent", MagicMock(return_value=0)
        )

    def _patch(self, name, value):
        patcher = patch(name, value)
        patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def _identity(self):
        online = self.clock.now >= 1000.0 + self.offline_for
        return self.character if online else ""

    def _wait(self, skill="Hiding", previous=None, stop_after=None, **options):
        reconnector = self.resume.Reconnector(self.emit, CHARACTER, **options)
        event = _StopEvent(self.clock, stop_after)
        return reconnector.wait(event, skill, previous)

    def test_waits_for_the_same_character(self):
        """Resume only after the character has been back for a moment."""
        self.offline_for = 120.0
        self.assertEqual(self._wait(), ("", ""))
        self.assertGreaterEqual(
            self.clock.now, 1120.0 + self.resume.SETTLE_SECONDS
        )

    def test_gives_up_after_the_limit(self):
        """End as a disconnect when Stealth never comes back."""
        self.offline_for = 1e9
        reason, detail = self._wait()
        self.assertEqual(reason, "disconnected")
        self.assertIn("10 min", detail)

    def test_late_wake_up_while_online_still_resumes(self):
        """A script paused past the limit resumes if the client is online."""
        original = _StopEvent.wait

        def _pause(event, seconds):
            original(event, max(seconds, 5000.0) if self.clock.now < 2000 else seconds)

        self.offline_for = 10.0
        with patch.object(_StopEvent, "wait", _pause):
            self.assertEqual(self._wait(), ("", ""))

    def test_other_character_is_refused(self):
        """Never train a different character."""
        self.character = "TestShard:1"
        self.assertEqual(self._wait()[0], "character_changed")

    def test_other_work_brings_its_own_check(self):
        """Work that is not a skill is asked what it is missing instead."""
        for problem, expected in (
            ("", ("", "")),
            ("no chest", ("disconnected", "reconnected, but no chest")),
        ):
            with self.subTest(problem=problem), patch(
                "packages.resume.character.skill_stats", side_effect=AssertionError
            ):
                reconnector = self.resume.Reconnector(self.emit, CHARACTER)
                result = reconnector.wait(
                    _StopEvent(self.clock), "Tidy", check=lambda p=problem: p
                )
                self.assertEqual(result, expected)

    def test_stop_ends_the_wait(self):
        """Report a user's stop without waiting for the limit."""
        self.offline_for = 1e9
        self.assertEqual(self._wait(stop_after=3.0)[0], "manual")
        self.assertLess(self.clock.now, 1010.0)

    def test_unconfirmed_move_is_never_resumed(self):
        """Refuse at once when the result of a move is unknown."""
        self.stealth_mock.MoveItem.side_effect = ConnectionError
        self.addCleanup(setattr, self.stealth_mock.MoveItem, "side_effect", None)
        with patch(
            "packages.client.inventory.count_units", return_value=5
        ), self.assertRaises(ConnectionError):
            self.inventory.move_stack(
                7, 5, CONTAINER, stop_event=threading.Event(), graphic=0x1BF2
            )
        reason, detail = self._wait()
        self.assertEqual(reason, "disconnected")
        self.assertIn("not confirmed", detail)
        self.assertEqual(self.clock.now, 1000.0)

    def test_settled_moves_do_not_block(self):
        """Rejected and verified moves leave nothing in doubt."""
        for accepted, counts in ((False, [5]), (True, [5, 0])):
            with self.subTest(accepted=accepted), patch(
                "packages.client.inventory.count_units", side_effect=counts
            ), patch("packages.client.inventory.MoveItem", return_value=accepted):
                moved = self.inventory.move_stack(
                    7, 5, CONTAINER, stop_event=threading.Event(), graphic=0x1BF2
                )
                self.assertEqual(moved, accepted)
                self.assertEqual(self.inventory.unconfirmed_moves(), frozenset())

    def test_missing_container_is_refused_after_a_grace_period(self):
        """Give the client time to load before naming what is missing."""
        self.is_container.return_value = False
        reason, detail = self._wait("Carpentry", output_container_id=CONTAINER)
        self.assertEqual(reason, "disconnected")
        self.assertIn("output container", detail)
        self.assertGreaterEqual(
            self.clock.now, 1000.0 + self.resume.READY_SECONDS
        )

    def test_container_loading_late_is_accepted(self):
        """Resume as soon as the container appears."""
        self.is_container.side_effect = [False, False, True]
        self.assertEqual(
            self._wait("Carpentry", output_container_id=CONTAINER), ("", "")
        )

    def test_bank_is_refused(self):
        """A container carried by the character cannot be trusted."""
        self.parent.side_effect = lambda serial: (
            0x77 if serial == CONTAINER else 0x99999
        )
        reason, detail = self._wait("Carpentry", resource_container_id=CONTAINER)
        self.assertEqual(reason, "disconnected")
        self.assertIn("bank", detail)

    def test_unrelated_container_is_ignored(self):
        """Skills without containers do not need the saved ones."""
        self.is_container.return_value = False
        self.assertEqual(self._wait(output_container_id=CONTAINER), ("", ""))

    def test_distant_gathering_container_is_accepted(self):
        """A gatherer rechecks its container when it walks back."""
        from packages.base.options import ResumeState

        self.is_container.return_value = False
        previous = MagicMock()
        previous.resume_state.return_value = ResumeState(has_container_position=True)
        self.assertEqual(
            self._wait("Mining", previous, output_container_id=CONTAINER), ("", "")
        )

    def test_missing_target_is_refused(self):
        """Do not restart on a picked target that is gone."""
        from packages.base.options import ResumeState

        self.exists.return_value = False
        previous = MagicMock()
        previous.resume_state.return_value = ResumeState(target_id=0x123)
        self.assertIn("target", self._wait(previous=previous)[1])

    def test_really_empty_backpack_is_accepted(self):
        """Wait for the contents, then accept that there are none."""
        with patch("packages.resume.inventory.find_ids", return_value=()):
            self.assertEqual(self._wait(), ("", ""))
        self.assertGreaterEqual(
            self.clock.now, 1000.0 + self.resume.READY_SECONDS
        )

    def test_read_errors_wait_between_attempts(self):
        """A client that keeps failing ends the wait instead of spinning."""
        with patch(
            "packages.resume.character.skill_stats", side_effect=ConnectionError
        ):
            self.assertIn("could not be read", self._wait()[1])

    def test_number_of_resumes_is_limited(self):
        """An unstable connection ends the run."""
        reconnector = self.resume.Reconnector(self.emit, CHARACTER)
        event = _StopEvent(self.clock)
        for _ in range(self.resume.MAX_RESUMES):
            self.assertEqual(reconnector.wait(event, "Hiding"), ("", ""))
        self.assertIn("already resumed", reconnector.wait(event, "Hiding")[1])

    def test_status_mentions_auto_reconnect_off(self):
        """Tell the user when Stealth will not reconnect by itself."""
        self.offline_for = 5.0
        with patch("packages.resume.GetARStatus", return_value=False):
            self._wait()
        messages = [
            call[0][0] for call in self.elements["status_bar"].Update.call_args_list
        ]
        self.assertTrue(any("auto-reconnect is off" in text for text in messages))


def _scripted(reasons, made, goal_reached=False):
    """Build a Hiding trainer whose runs end with the given reasons."""
    from packages.hiding import Hiding

    class _Scripted(Hiding):
        def __init__(self, emit):
            super().__init__(emit)
            made.append(self)

        def run(self):
            """End at once with the next reason."""
            from packages.base.options import SessionResult

            reason = reasons.pop(0)
            self._goal_reached = goal_reached
            self._stop_with_status(reason, "ended")
            return SessionResult(reason, "ended", goal_reached=goal_reached)

    return _Scripted


class ResumeRunTests(TrainerTestCase):
    """Check that single skills and queues restart the dropped step."""

    def setUp(self):
        """Prepare a reconnector whose answers each test sets."""
        super().setUp()
        self.emit, self.elements = _make_mock_events()
        self.reconnector = MagicMock()
        self.reconnector.wait.return_value = ("", "")
        self.made = []
        self.stealth_mock.GetSkillValue.return_value = 10.0
        self.stealth_mock.GetSkillCap.return_value = 100.0

    def _single(self, reasons, goal_reached=False, **options):
        """Build a single-skill run that uses scripted trainers."""
        from packages.base.options import RunOptions
        from packages.queue import SingleSkill

        trainer = _scripted(reasons, self.made, goal_reached)
        patcher = patch.dict("packages.queue.SKILL_TRAINERS", {"Hiding": trainer})
        patcher.start()
        self.addCleanup(patcher.stop)
        options.setdefault("reconnector", self.reconnector)
        return SingleSkill(
            self.emit,
            "Hiding",
            expected_character_id=CHARACTER,
            options=RunOptions(stat_limits={"str": 50}, target_id=0x123),
            **options,
        )

    def _queue(self, reasons, skills=("Hiding",), goal_reached=False, **options):
        from packages.base.options import RunOptions
        from packages.queue import QueueStep, SkillQueue

        options.setdefault("reconnector", self.reconnector)
        queue = SkillQueue(
            self.emit,
            [QueueStep(skill, 50.0) for skill in skills],
            expected_character_id=CHARACTER,
            options=RunOptions(stat_limits={"str": 50}),
            **options,
        )
        trainer = _scripted(reasons, self.made, goal_reached)
        with patch.dict(
            "packages.queue.SKILL_TRAINERS", {skill: trainer for skill in skills}
        ):
            return queue, queue.run()

    def test_single_skill_restarts_with_the_same_options(self):
        """Use a fresh trainer with the picked target and no queue records."""
        run = self._single(["disconnected", "skill_cap"])
        with patch("packages.queue.log_event") as log:
            run.run()
        log.assert_not_called()
        self.assertEqual(len(self.made), 2)
        for trainer in self.made:
            self.assertEqual(trainer._stat_limits, {"str": 50})
            self.assertEqual(trainer._custom_target_id, 0x123)
        self.assertEqual((run.summary(), run.alert()), ("", "Hiding finished"))

    def test_single_skill_at_cap_still_runs(self):
        """Let the trainer report the cap instead of skipping silently."""
        self.stealth_mock.GetSkillValue.return_value = 100.0
        run = self._single(["skill_cap"])
        run.run()
        self.assertEqual(len(self.made), 1)
        self.assertEqual((run.summary(), run.alert()), ("", "Hiding finished"))

    def test_single_skill_refusal_explains_and_alerts(self):
        """Keep the reason on screen when the run cannot go on."""
        self.reconnector.wait.return_value = ("disconnected", "the target is gone")
        run = self._single(["disconnected"])
        run.run()
        self.assertEqual(len(self.made), 1)
        self.assertEqual(
            run.summary(), "Hiding: stopped after a disconnect; the target is gone"
        )
        self.assertEqual(run.alert(), "Hiding stopped")

    def test_single_skill_other_stops_are_final(self):
        """Only an unfinished skill is resumed, and only when opted in."""
        for reasons, options in (
            (["low_hp"], {}),
            (["disconnected"], {"goal_reached": True}),
            (["disconnected"], {"reconnector": None}),
        ):
            with self.subTest(reasons=reasons, **options):
                run = self._single(list(reasons), **options)
                self.assertEqual(run.run(), reasons[0])
                self.reconnector.wait.assert_not_called()
                self.assertEqual(
                    (run.summary(), run.alert()), ("", "Hiding stopped")
                )

    def test_single_skill_stop_while_waiting(self):
        """Report the user's stop, not a disconnect."""
        run = self._single(["disconnected"])

        def _stop(*_args):
            run.terminate()
            return "manual", "stopped while waiting to reconnect"

        self.reconnector.wait.side_effect = _stop
        self.assertEqual(run.run(), "manual")
        self.assertEqual(len(self.made), 1)
        self.assertEqual(
            run.summary(), "Hiding: stopped while waiting to reconnect"
        )

    def test_single_skill_drop_while_restarting_waits_again(self):
        """Do not start a trainer built while offline."""
        run = self._single(["disconnected", "skill_cap"])
        with patch(
            "packages.base.trainer.character.identity",
            side_effect=[CHARACTER, CHARACTER, CHARACTER, "", CHARACTER, CHARACTER],
        ):
            run.run()
        self.assertEqual(self.reconnector.wait.call_count, 2)
        self.assertIsNone(self.made[1]._stop_reason)
        self.assertEqual(self.made[2]._stop_reason, "skill_cap")
        self.assertEqual(self.made[2]._custom_target_id, 0x123)

    def test_single_skill_never_starts_while_offline(self):
        """Explain a drop before the first trainer without waiting for it."""
        run = self._single([])
        with patch("packages.queue.character.identity", return_value=""):
            self.assertEqual(run.run(), "disconnected")
        self.reconnector.wait.assert_not_called()
        self.assertEqual(
            run.summary(), "Could not start Hiding (client disconnected)."
        )

    def test_single_skill_errors_are_explained(self):
        """Name a failure to build the first or the replacement trainer."""
        for dropped, text in (
            (False, "Could not start Hiding (ValueError)."),
            (True, "Hiding: could not resume (ValueError)"),
        ):
            with self.subTest(dropped=dropped):
                run = self._single(["disconnected"])
                target = "resume_from" if dropped else "configure"
                with patch(
                    f"packages.hiding.Hiding.{target}", side_effect=ValueError("bad")
                ), self.assertLogs("stealth_scripts.uuot", "ERROR"):
                    self.assertEqual(run.run(), "error")
                self.assertEqual(run.summary(), text)

    def test_queue_retries_the_dropped_step(self):
        """Resume the same step, then go on to the next one."""
        queue, reason = self._queue(
            ["disconnected", "skill_target", "skill_target"], ("Hiding", "Stealth")
        )
        self.assertEqual(reason, "completed")
        self.assertEqual(len(self.made), 3)
        self.assertEqual(len(queue.results), 2)
        self.assertEqual(queue.problems, [])
        self.assertEqual(self.made[1]._stop_at, 50.0)

    def test_queue_ends_when_resuming_is_refused(self):
        """Record the failure with its reason, once."""
        self.reconnector.wait.return_value = ("disconnected", "the bank is closed")
        queue, reason = self._queue(["disconnected"], ("Hiding", "Stealth"))
        self.assertEqual(reason, "disconnected")
        self.assertEqual(len(queue.problems), 1)
        self.assertIn("the bank is closed", queue.problems[0].detail)

    def test_queue_without_the_option_is_unchanged(self):
        """End on the first disconnect when the user did not opt in."""
        queue, reason = self._queue(
            ["disconnected"], ("Hiding", "Stealth"), reconnector=None
        )
        self.assertEqual(reason, "disconnected")
        self.assertEqual(len(self.made), 1)
        self.assertEqual(len(queue.problems), 1)

    def test_queue_keeps_a_goal_reached_before_the_drop(self):
        """Go on without repeating the step, noting its unfinished ending."""
        queue, reason = self._queue(
            ["disconnected", "skill_target"], ("Hiding", "Stealth"), goal_reached=True
        )
        self.assertEqual(reason, "completed_with_problems")
        self.assertEqual(len(self.made), 2)
        self.assertEqual(len(queue.completed), 2)

    def test_queue_drop_between_steps_is_resumed(self):
        """Wait when the client is offline before a step starts."""
        with patch(
            "packages.queue.SkillQueue._check_character",
            side_effect=[("disconnected", "client disconnected"), ("", "")],
        ):
            _, reason = self._queue(["skill_target"])
        self.assertEqual(reason, "completed")
        self.reconnector.wait.assert_called_once()

    def test_queue_stop_while_waiting(self):
        """Report the user's stop, not a disconnect."""
        from packages.queue import SkillQueue

        def _stop(event, *_args):
            event.set()
            return "manual", "stopped"

        self.reconnector.wait.side_effect = _stop
        with patch.object(SkillQueue, "_record_failure") as failure:
            _, reason = self._queue(["disconnected"])
        self.assertEqual(reason, "manual")
        failure.assert_not_called()

    def test_gatherer_keeps_its_start_and_haul(self):
        """Do not move the work area or adopt the haul as starting items."""
        from packages.base.options import RunOptions
        from packages.mining import Mining

        before, after = Mining(self.emit), Mining(self.emit)
        before.configure(RunOptions(walk_radius=7, output_container_id=CONTAINER))
        before._home, before._world = (10, 20, 0), 1
        before._baseline = {0x19B9: 3}
        before._container_position = (11, 20, 0)
        after.resume_from(before)
        for name in (
            "_walk_radius",
            "_output_container_id",
            "_home",
            "_world",
            "_baseline",
            "_container_position",
        ):
            self.assertEqual(getattr(after, name), getattr(before, name), name)
        self.assertEqual(after._walk_radius, 7)


class ResumeOptionTests(TrainerTestCase):
    """Check the saved choice and how the controller uses it."""

    def test_choice_is_saved_per_character(self):
        """Default to off and forget the entry when cleared."""
        from gui.settings import Settings

        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(Path(folder) / "settings.json")
            self.assertFalse(settings.resume("A"))
            self.assertTrue(settings.save_resume("A", True))
            self.assertTrue(settings.resume("A"))
            self.assertFalse(settings.resume("B"))
            self.assertTrue(settings.save_resume("A", False))
            self.assertFalse(settings.resume("A"))
            self.assertFalse(settings.save_resume("", True))

    def _app(self, folder):
        from gui.controller import UltimateUOTrainer
        from gui.settings import Settings

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Hiding"
        window.get_stat_limits.return_value = dict.fromkeys(
            ("str", "dex", "int"), "0"
        )
        app = UltimateUOTrainer(
            window=window, settings=Settings(Path(folder) / "settings.json")
        )
        return app, window, elements

    def test_controller_uses_the_choice_on_start(self):
        """Prepare to resume only when the option is ticked."""
        for enabled in (True, False):
            with self.subTest(enabled=enabled), tempfile.TemporaryDirectory() as folder:
                app, window, _ = self._app(folder)
                window.get_resume.return_value = enabled
                app._save_resume()
                self.assertEqual(app._settings.resume(CHARACTER), enabled)
                with patch("threading.Thread.start"):
                    app._on_start()
                self.assertEqual(app._run._reconnector is not None, enabled)

    def test_controller_unlocks_and_alerts_once(self):
        """Only the runner unlocks the window, whatever ended the skill."""
        for reasons, alerts in (
            (["skill_cap"], ["Hiding finished"]),
            (["disconnected", "skill_cap"], ["Hiding finished"]),
            (["low_hp"], ["Hiding stopped"]),
            (["manual"], []),
            (["window_closed"], []),
        ):
            with self.subTest(reasons=reasons), tempfile.TemporaryDirectory() as folder:
                app, _, elements = self._app(folder)
                toggle = elements["toggle"].Update
                toggle.reset_mock()
                trainer = _scripted(list(reasons), [])
                with patch.dict(
                    "packages.queue.SKILL_TRAINERS", {"Hiding": trainer}
                ), patch.object(app, "_reconnector") as reconnector:
                    reconnector.return_value.wait.return_value = ("", "")
                    app._on_start()
                    app._thread.join(timeout=5)
                self.assertFalse(app._thread.is_alive())
                self.assertEqual(
                    [call.kwargs for call in toggle.call_args_list],
                    [{"running": True}, {"running": False}],
                )
                self.assertEqual(
                    [c.args[0] for c in elements["alert"].Update.call_args_list],
                    alerts,
                )
                self.assertEqual(
                    elements["status_bar"].Update.call_args.args[0], "ended"
                )
