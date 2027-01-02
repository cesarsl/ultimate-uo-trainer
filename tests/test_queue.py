"""Tests for sequential multi-skill training queues and _stop_at goals."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from tests.trainer_support import TrainerTestCase, _make_mock_events, _make_mock_window


class SkillQueueTests(TrainerTestCase):
    """Exercise queue parsing, skipping, advancing and early stops."""

    def test_parse_queue_spec_valid_and_invalid(self):
        """Accept case-insensitive skills with optional targets; reject bad input."""
        from packages.queue import QueueStep, parse_queue_spec

        self.assertEqual(
            parse_queue_spec("hiding:30, Stealth: 100, magery"),
            [
                QueueStep("Hiding", 30.0),
                QueueStep("Stealth", 100.0),
                QueueStep("Magery", None),
            ],
        )
        for bad in ("", " , ", "NotASkill", "Hiding:abc", "Hiding:0", "Hiding:121"):
            with self.subTest(spec=bad), self.assertRaises(ValueError):
                parse_queue_spec(bad)

    def test_queue_skips_met_steps_and_advances_on_target(self):
        """Skip satisfied steps and proceed after reaching a step target."""
        from packages.base.options import RunOptions
        from packages.queue import QueueStep, SkillQueue

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillValue.side_effect = lambda name: (
            35.0 if name == "Hiding" else 20.0
        )
        self.addCleanup(
            setattr, self.stealth_mock.GetSkillValue, "side_effect", None
        )
        self.stealth_mock.GetSkillCap.return_value = 100.0

        ran = []

        class _FakeTrainer:
            """Finish immediately with skill_target."""

            def __init__(self, _emit):
                self.character_id = "TestShard:99999"
                self._stop_reason = None
                self.options = None

            def configure(self, options):
                """Record the configured options."""
                self.options = options

            def run(self):
                """Record the step and complete at its target."""
                from packages.base.options import SessionResult

                ran.append((self.options.stop_at, self.options.stat_limits))
                return SessionResult("skill_target", goal_reached=True)

        queue = SkillQueue(
            emit,
            [QueueStep("Hiding", 30.0), QueueStep("Stealth", 80.0)],
            options=RunOptions(stat_limits={"int": 100}),
        )
        with patch.dict(
            "packages.queue.SKILL_TRAINERS", {"Stealth": _FakeTrainer}
        ):
            reason = queue.run()
        self.assertEqual(reason, "completed")
        self.assertEqual(len(queue.completed), 2)
        self.assertEqual(ran, [(80.0, {"int": 100})])

    def test_queue_stops_on_non_cap_failure(self):
        """Abort remaining steps when a trainer stops early (e.g. low HP)."""
        from packages.queue import QueueStep, SkillQueue

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillValue.return_value = 10.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        ran = []

        class _FailingTrainer:
            """Stop with low_hp."""

            def __init__(self, _emit):
                self.character_id = "TestShard:99999"
                self._stop_reason = None

            def configure(self, options):
                """Accept the options."""

            def run(self):
                """Stop due to low HP."""
                from packages.base.options import SessionResult

                ran.append("ran")
                return SessionResult("low_hp")

        queue = SkillQueue(
            emit,
            [QueueStep("Magery", 50.0), QueueStep("Meditation", 50.0)],
        )
        with patch.dict(
            "packages.queue.SKILL_TRAINERS",
            {"Magery": _FailingTrainer, "Meditation": _FailingTrainer},
        ):
            reason = queue.run()
        self.assertEqual(reason, "low_hp")
        self.assertEqual(ran, ["ran"])
        self.assertEqual(queue.completed, [])

    def test_base_trainer_stops_at_custom_goal_before_cap(self):
        """_can_continue stops with skill_target when _stop_at is reached."""
        from packages.hiding import Hiding

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillValue.return_value = 30.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        trainer = Hiding(emit)
        trainer._stop_at = 30.0
        self.assertFalse(trainer._can_continue())
        self.assertEqual(trainer._stop_reason, "skill_target")

    def test_parse_target_text_for_queue_dialog(self):
        """Blank means cap; valid numbers parse; out-of-range raises."""
        from gui.queue_dialog import parse_target_text

        self.assertIsNone(parse_target_text(""))
        self.assertIsNone(parse_target_text("   "))
        self.assertEqual(parse_target_text("30"), 30.0)
        self.assertEqual(parse_target_text(" 100.5 "), 100.5)
        for bad in ("abc", "0", "-5", "121"):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                parse_target_text(bad)

    def test_queued_base_trainer_skips_control_reset(self):
        """Queued trainers leave control unlocking to the queue owner."""
        from packages.hiding import Hiding
        from packages.queue import QueueStep, SkillQueue

        emit, elements = _make_mock_events()
        self.stealth_mock.GetSkillValue.return_value = 20.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        calls = []

        class _CappingHiding(Hiding):
            """Hit target on the first perform_skill call."""

            def perform_skill(self):
                """Advance mocked skill to target."""
                self.test_mock.return_value = 30.0
                calls.append(self)

        _CappingHiding.test_mock = self.stealth_mock.GetSkillValue
        queue = SkillQueue(
            emit,
            [QueueStep("Hiding", 30.0)],
            expected_character_id="TestShard:99999",
        )
        with patch.dict("packages.queue.SKILL_TRAINERS", {"Hiding": _CappingHiding}), \
                patch.object(_CappingHiding, "_wait_cooldown", return_value=True):
            reason = queue.run()
        self.assertEqual(reason, "completed")
        self.assertEqual(len(calls), 1)
        for call in elements["toggle"].Update.call_args_list:
            self.assertNotEqual(call.kwargs.get("running"), False)

    def test_queue_stops_on_disconnect_zero_cap_and_character_change(self):
        """Never mark unavailable or switched-character steps as completed."""
        from packages.queue import QueueStep, SkillQueue

        emit, _ = _make_mock_events()
        steps = [QueueStep("Hiding", 30.0), QueueStep("Stealth", 50.0)]

        # Disconnect -> stops disconnected, 0 completed
        self.stealth_mock.Connected.return_value = False
        q1 = SkillQueue(emit, steps, expected_character_id="TestShard:99999")
        self.assertEqual(q1.run(), "disconnected")
        self.assertEqual(q1.completed, [])

        # Zero cap while connected -> stops skill_unavailable, 0 completed
        self.stealth_mock.Connected.return_value = True
        self.stealth_mock.GetSkillValue.return_value = 0.0
        self.stealth_mock.GetSkillCap.return_value = 0.0
        q2 = SkillQueue(emit, steps, expected_character_id="TestShard:99999")
        self.assertEqual(q2.run(), "skill_unavailable")
        self.assertEqual(q2.completed, [])

        # Wrong character -> stops character_changed, 0 completed
        self.stealth_mock.GetSkillCap.return_value = 100.0
        q3 = SkillQueue(emit, steps, expected_character_id="OtherShard:1")
        self.assertEqual(q3.run(), "character_changed")
        self.assertEqual(q3.completed, [])

    def test_queue_propagates_containers_and_walk_radius_only(self):
        """Apply containers and radius to matching skills, never custom target."""
        from packages.base.options import RunOptions
        from packages.queue import QueueStep, SkillQueue

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillValue.return_value = 10.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        seen = []

        def _record(trainer):
            """Record options and complete at cap."""
            from packages.base.options import SessionResult

            seen.append((
                getattr(trainer, "_walk_radius", None),
                getattr(trainer, "_resource_container_id", None),
                trainer._output_container_id,
                trainer._custom_target_id,
            ))
            return SessionResult("skill_cap", goal_reached=True)

        queue = SkillQueue(
            emit,
            [QueueStep("Carpentry", 50.0), QueueStep("Lumberjacking", 50.0)],
            expected_character_id="TestShard:99999",
            options=RunOptions(
                target_id=0x333,
                walk_radius=8,
                resource_container_id=0x111,
                output_container_id=0x222,
            ),
        )
        with patch("packages.base.trainer.BaseSkillTrainer.run", _record):
            self.assertEqual(queue.run(), "completed")
        self.assertEqual(seen, [(None, 0x111, 0x222, 0), (8, None, 0x222, 0)])

    def test_minutes_to_cap_uses_stop_at_goal(self):
        """ETA targets _stop_at when queued below the character cap."""
        from packages.hiding import Hiding

        emit, _ = _make_mock_events()
        trainer = Hiding(emit)
        trainer._current = 20.0
        trainer._cap = 100.0
        trainer._stop_at = 30.0
        trainer._rate_time = trainer._last_gain = trainer._time_start + 120
        trainer._weighted_rate = 60.0 * (1 - 2 ** (-120 / trainer._RATE_HALF_LIFE))
        # 10 points remaining at 60/hr -> 10 minutes, not 80.
        self.assertEqual(trainer._minutes_to_cap(), 10)

    def test_queue_emits_end_event_on_connection_error(self):
        """ConnectionError in skill_stats stops cleanly and logs queue.end."""
        from packages.queue import QueueStep, SkillQueue

        emit, _ = _make_mock_events()
        queue = SkillQueue(
            emit,
            [QueueStep("Hiding", 30.0)],
            expected_character_id="TestShard:99999",
        )
        with patch(
                    "packages.queue.character.skill_stats", side_effect=ConnectionError
                ), \
                patch("packages.queue.log_event") as log:
            reason = queue.run()
        self.assertEqual(reason, "disconnected")
        self.assertEqual(queue.stop_reason, "disconnected")
        self.assertTrue(any(c.args[0] == "queue.end" for c in log.call_args_list))

    def test_controller_queue_start_failure_and_character_mismatch(self):
        """Reset controls if thread.start fails and reject switched characters."""
        from gui.controller import UltimateUOTrainer
        from gui.settings import Settings
        from packages.queue import QueuePlan, QueueStep

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = "Hiding"
        window.get_stat_limits.return_value = {"str": "0", "dex": "0", "int": "0"}
        window.get_walk_radius.return_value = "20"
        window.prompt_queue_steps.return_value = QueuePlan(
            [QueueStep("Hiding", 30.0)]
        )
        settings = Settings.__new__(Settings)
        settings.last_skill = lambda: "Hiding"
        settings.stat_limits = lambda _cid: {}
        settings.walk_radius = lambda _cid: 20
        settings.health_limit = lambda _cid: 50
        settings.resume = lambda _cid: False
        settings.containers = lambda _cid: {}
        settings.save_stat_limits = lambda *_a: True
        settings.save_walk_radius = lambda *_a: True
        settings.queue = lambda *_a: ([], False)
        settings.save_queue = lambda *_a: True

        app = UltimateUOTrainer(window=window, settings=settings)
        # Character changes while dialog is open -> queue never starts.
        with patch("gui.controller.character.identity", return_value="Other:1"):
            app._on_queue()
        self.assertIsNone(app._run)
        self.assertIn(
            "Character changed", elements["status_bar"].Update.call_args[0][0]
        )

        # thread.start raises -> _queue/_thread cleared and controls unlocked.
        app.selection.character_id = "TestShard:99999"
        with patch("gui.controller.threading.Thread.start", side_effect=RuntimeError):
            app._on_queue()
        self.assertIsNone(app._run)
        self.assertIsNone(app._thread)
        elements["toggle"].Update.assert_called_with(running=False)

    def test_controller_queue_resolves_containers_and_keeps_start_disabled(self):
        """Resolve saved containers from any skill and keep Start disabled."""
        from gui.config.window import CHOOSE_SKILL
        from gui.controller import UltimateUOTrainer
        from gui.settings import Settings
        from packages.queue import QueuePlan, QueueStep

        window, elements = _make_mock_window()
        window.get_skill_choice.return_value = CHOOSE_SKILL
        window.get_stat_limits.return_value = {"str": "0", "dex": "0", "int": "0"}
        window.get_walk_radius.return_value = "20"
        window.prompt_queue_steps.return_value = QueuePlan(
            [QueueStep("Carpentry", 50.0)]
        )
        settings = Settings.__new__(Settings)
        settings.last_skill = lambda: ""
        settings.stat_limits = lambda _cid: {}
        settings.walk_radius = lambda _cid: 20
        settings.health_limit = lambda _cid: 50
        settings.resume = lambda _cid: False
        settings.containers = lambda _cid: {
            "resource_container": 0x1111,
            "output_container": 0x2222,
        }
        settings.save_stat_limits = lambda *_a: True
        settings.save_walk_radius = lambda *_a: True
        settings.queue = lambda *_a: ([], False)
        settings.save_queue = lambda *_a: True

        app = UltimateUOTrainer(window=window, settings=settings)
        self.assertEqual(app.selection.resources.serial, 0)
        self.assertEqual(app.selection.output.serial, 0)

        # Unavailable saved container blocks queue start.
        self.stealth_mock.IsContainer.return_value = False
        app._on_queue()
        self.assertIsNone(app._run)
        self.assertIn("unavailable", elements["status_bar"].Update.call_args[0][0])

        # Valid saved containers are resolved and passed to SkillQueue.
        self.stealth_mock.IsContainer.return_value = True
        with patch("gui.controller.threading.Thread.start", side_effect=RuntimeError):
            app._on_queue()
        self.assertEqual(app.selection.resources.serial, 0x1111)
        self.assertEqual(app.selection.output.serial, 0x2222)
        elements["toggle"].Update.assert_called_with(disabled=True)

    def test_zero_cap_is_not_treated_as_cap_reached(self):
        """A zero skill cap from an unloaded client does not end training as cap."""
        from packages.hiding import Hiding

        emit, _ = _make_mock_events()
        trainer = Hiding(emit)
        trainer._current = 50.0
        trainer._cap = 0.0
        self.assertTrue(trainer._can_continue())
        self.assertIsNone(trainer._stop_reason)

    def test_zero_cap_retries_without_acting_then_recovers(self):
        """A transient zero cap waits without acting and trains once cap loads."""
        from packages.hiding import Hiding

        emit, _ = _make_mock_events()
        acted = []
        with patch.object(
            self.stealth_mock,
            "GetSkillCap",
            side_effect=[0.0, 0.0, 100.0, 100.0, 100.0],
        ):
            trainer = Hiding(emit)
            trainer._SKILL_READY_POLL = 0.0
            trainer._SKILL_READY_TIMEOUT = 5.0

            def act():
                """Record one action and stop cleanly."""
                acted.append(trainer._cap)
                trainer.terminate()

            trainer.perform_skill = act
            trainer.run()
        self.assertEqual(acted, [100.0])
        self.assertEqual(trainer._stop_reason, "manual")

    def test_zero_cap_times_out_as_skill_unavailable_without_acting(self):
        """A persistent zero cap stops without performing any skill action."""
        from packages.hiding import Hiding

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillCap.return_value = 0.0
        trainer = Hiding(emit)
        trainer._SKILL_READY_POLL = 0.0
        trainer._SKILL_READY_TIMEOUT = 0.0
        acted = []
        trainer.perform_skill = lambda: acted.append(True)
        trainer.run()
        self.assertEqual(acted, [])
        self.assertEqual(trainer._stop_reason, "skill_unavailable")

    def test_queue_records_completed_step_when_final_deposit_fails(self):
        """A deposit failure at cap still marks the skill done and halts the queue."""
        from packages.hiding import Hiding
        from packages.queue import QueueStep, SkillQueue

        class _FailDepositAtCap(Hiding):
            """Fail during _on_skill_cap after reaching the goal."""

            def _on_skill_cap(self):
                self._stop_with_status("unload", "deposit failed")

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillCap.return_value = 100.0
        self.stealth_mock.GetSkillValue.side_effect = [29.0, 29.0, 30.0]
        queue = SkillQueue(
            emit,
            [QueueStep("Hiding", 30.0), QueueStep("Stealth", 50.0)],
            expected_character_id="TestShard:99999",
        )
        with patch.dict(
            "packages.queue.SKILL_TRAINERS", {"Hiding": _FailDepositAtCap}
        ):
            reason = queue.run()
        self.assertEqual(reason, "unload")
        self.assertEqual(queue.completed, [QueueStep("Hiding", 30.0)])

    def _run_outcomes(self, reasons, **options):
        """Run one fake step per (reason, goal reached) pair."""
        from packages.queue import QueueStep, SkillQueue

        emit, _ = _make_mock_events()
        self.stealth_mock.GetSkillValue.return_value = 10.0
        pending = list(reasons)
        ran = []

        class _Scripted:
            """Stop with the next scripted reason."""

            def __init__(self, _emit):
                self.character_id = "TestShard:99999"

            def configure(self, options):
                """Accept the options."""

            def run(self):
                """Record the attempt and stop."""
                from packages.base.options import SessionResult

                reason, goal_reached = pending.pop(0)
                ran.append(reason)
                return SessionResult(
                    reason, f"{reason} detail", goal_reached=goal_reached
                )

        skills = ["Hiding", "Stealth", "Magery"][: len(reasons)]
        steps = [QueueStep(name, 50.0) for name in skills]
        queue = SkillQueue(emit, steps, **options)
        with patch.dict(
            "packages.queue.SKILL_TRAINERS", dict.fromkeys(skills, _Scripted)
        ):
            reason = queue.run()
        return queue, reason, ran

    def test_queue_continues_past_failure_when_enabled(self):
        """Skip a failed step, report it and pass progress to the callback."""
        progress = []
        queue, reason, ran = self._run_outcomes(
            [("skill_target", True), ("spell", False), ("skill_target", True)],
            continue_on_failure=True,
            on_step=lambda *args: progress.append(args[2:]),
        )
        self.assertEqual(reason, "completed_with_problems")
        self.assertEqual(ran, ["skill_target", "spell", "skill_target"])
        self.assertEqual([step.skill for step in queue.completed], ["Hiding", "Magery"])
        self.assertEqual(progress, [(1, 0), (2, 0), (3, 1)])
        self.assertIn("2 completed, 1 failed", queue.summary())
        self.assertIn("Stealth (spell)", queue.summary())

    def test_queue_always_ends_on_final_reasons(self):
        """Never continue after a user stop, lost character or danger."""
        for reason in (
            "manual", "window_closed", "disconnected", "character_changed",
            "dead", "low_hp",
        ):
            with self.subTest(reason=reason):
                queue, final, ran = self._run_outcomes(
                    [(reason, False), ("skill_target", True)],
                    continue_on_failure=True,
                )
                self.assertEqual((final, ran), (reason, [reason]))
                self.assertEqual(queue.completed, [])

    def test_queue_continues_after_failed_deposit_and_reports_it(self):
        """A skill at its goal is completed, but its failed deposit is shown."""
        queue, reason, ran = self._run_outcomes(
            [("unload", True), ("skill_target", True)], continue_on_failure=True
        )
        self.assertEqual(reason, "completed_with_problems")
        self.assertEqual(len(ran), 2)
        self.assertIn("2 completed", queue.summary())
        self.assertIn("Hiding (unload)", queue.summary())

    def test_queue_summary_counts_unfinished_steps(self):
        """Steps after an ending failure are listed as not finished."""
        queue, _, _ = self._run_outcomes([("spell", False), ("skill_cap", True)])
        self.assertEqual(
            queue.summary(),
            "Queue finished (spell): 0 completed, 1 failed, 1 not finished "
            "— spell detail",
        )

    def test_controller_alerts_once_when_queue_ends_on_its_own(self):
        """Alert at the end of a queue, but not after the user stops it."""
        from gui.controller import UltimateUOTrainer
        from gui.settings import Settings
        from packages.queue import QueuePlan, QueueStep

        for reason, alerts in (("completed", 1), ("dead", 1), ("manual", 0)):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as folder:
                window, elements = _make_mock_window()
                window.get_skill_choice.return_value = "Hiding"
                window.get_stat_limits.return_value = dict.fromkeys(
                    ("str", "dex", "int"), "0"
                )
                window.get_walk_radius.return_value = "20"
                window.prompt_queue_steps.return_value = QueuePlan(
                    [QueueStep("Hiding", 60.0), QueueStep("Stealth", 60.0)]
                )
                app = UltimateUOTrainer(
                    window=window, settings=Settings(Path(folder) / "state.json")
                )

                def run(queue, reason=reason):
                    """End the queue at once."""
                    queue.stop_reason = reason

                with patch("gui.controller.SkillQueue.run", run):
                    app._on_queue()
                    app._thread.join(timeout=5)
                self.assertFalse(app._thread.is_alive())
                self.assertEqual(elements["alert"].Update.call_count, alerts)

    def test_settings_round_trip_and_ignore_bad_queue_data(self):
        """Keep queues per character and drop unusable saved steps."""
        from gui.settings import Settings

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            settings = Settings(path)
            steps = [("Hiding", 30.0), ("Magery", None)]
            skills = {"Hiding", "Magery"}
            self.assertFalse(settings.save_queue("", steps, True))
            self.assertTrue(settings.save_queue("a", steps, True))
            self.assertEqual(Settings(path).queue("a", skills), (steps, True))
            self.assertEqual(settings.queue("b", skills), ([], False))

            bad = [
                7, {}, {"skill": "Nope"}, {"skill": ["Hiding"]},
                {"skill": "Hiding", "target": 121}, {"skill": "Hiding", "target": True},
                {"skill": "Hiding", "target": "30"}, {"skill": "Hiding", "target": 40},
            ]
            path.write_text(json.dumps(
                {"queues": {"a": {"steps": bad, "continue_on_failure": 1}, "b": 3}}
            ))
            self.assertEqual(settings.queue("a", skills), ([("Hiding", 40.0)], False))
            self.assertEqual(settings.queue("b", skills), ([], False))

    def test_controller_restores_and_saves_queue(self):
        """Offer the saved queue after a restart, then save the new choice."""
        from gui.controller import UltimateUOTrainer
        from gui.settings import Settings
        from packages.queue import QueuePlan, QueueStep

        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(Path(folder) / "state.json")
            settings.save_queue("TestShard:99999", [("Hiding", 30.0)], True)
            window, _ = _make_mock_window()
            window.get_skill_choice.return_value = "Hiding"
            window.get_stat_limits.return_value = {"str": "0", "dex": "0", "int": "0"}
            window.get_walk_radius.return_value = "20"
            window.get_health_limit.return_value = "40"
            window.prompt_queue_steps.return_value = QueuePlan(
                [QueueStep("Stealth", None)], False
            )
            app = UltimateUOTrainer(window=window, settings=settings)
            with patch(
                "gui.controller.threading.Thread.start", side_effect=RuntimeError
            ):
                app._on_queue()
            self.assertEqual(
                window.prompt_queue_steps.call_args[0][1],
                QueuePlan([QueueStep("Hiding", 30.0)], True),
            )
            self.assertEqual(
                settings.queue("TestShard:99999", {"Stealth"}),
                ([("Stealth", None)], False),
            )

    def test_queue_switching_skill_clears_picked_target_and_reconciles_controls(self):
        """A → queue B → Start B must not forward A's target or leave A's controls."""
        from gui.controller import UltimateUOTrainer
        from gui.settings import Settings
        from packages.queue import QueuePlan, QueueStep

        with tempfile.TemporaryDirectory() as folder:
            window, elements = _make_mock_window()
            selected = ["Anatomy"]
            window.get_skill_choice.side_effect = lambda: selected[0]
            window.get_stat_limits.return_value = {"str": "0", "dex": "0", "int": "0"}
            window.get_walk_radius.return_value = "20"
            window.get_health_limit.return_value = "40"

            def update_combo(value=None, **_kwargs):
                """Mirror skill_combo updates back into get_skill_choice."""
                if value is not None:
                    selected[0] = value

            elements["skill_combo"].Update.side_effect = update_combo
            app = UltimateUOTrainer(
                window=window, settings=Settings(Path(folder) / "state.json")
            )
            app._on_skill_selected("Anatomy")
            app.selection.target_id = 0xCAFE

            window.prompt_queue_steps.return_value = QueuePlan(
                [QueueStep("Arms Lore", 60.0)], False
            )

            def run_queue(queue):
                """Advance the queue to step B, then stop."""
                queue._on_step("Arms Lore", 50.0, 1, 0)
                queue.stop_reason = "completed"

            with patch("gui.controller.SkillQueue.run", run_queue):
                app._on_queue()
                app._thread.join(timeout=5)

            self.assertEqual(selected[0], "Arms Lore")
            self.assertEqual(app.selection.target_id, 0)
            elements["pick_target"].Update.assert_any_call(
                visible=True, disabled=True, text="Pick Target"
            )
            elements["pick_target"].Update.assert_called_with(
                visible=True, disabled=False
            )

            captured = {}

            def run_single(single):
                """Record the single-skill run's options without training."""
                captured["options"] = single._options
                single.stop_reason = "manual"

            with patch("gui.controller.SkillQueue.run", run_single):
                app._on_start()
                app._thread.join(timeout=5)

            self.assertEqual(captured["options"].target_id, 0)

            # Switching to a gathering skill also reconciles non-target controls.
            window.prompt_queue_steps.return_value = QueuePlan(
                [QueueStep("Mining", 60.0)], False
            )

            def run_mining(queue):
                """Advance the queue to Mining, then stop."""
                queue._on_step("Mining", 50.0, 1, 0)
                queue.stop_reason = "completed"

            with patch("gui.controller.SkillQueue.run", run_mining):
                app._on_queue()
                app._thread.join(timeout=5)

            elements["pick_target"].Update.assert_called_with(
                visible=False, disabled=True
            )
            elements["walk_radius"].Update.assert_called_with(
                visible=True, disabled=False
            )
            elements["output_container"].Update.assert_called_with(
                visible=True, disabled=False, text="Pick Output"
            )
