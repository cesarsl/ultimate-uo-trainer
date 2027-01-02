"""Tests for the skill lock check at session start."""

from unittest.mock import MagicMock, patch

from tests.trainer_support import TrainerTestCase, _make_mock_events, _make_mock_window


class SkillLockTests(TrainerTestCase):
    """The trained skill must be Up before the first training action."""

    def _run(self, states, on_set=None):
        """Run one session that stops after its first training action."""
        from packages.anatomy import Anatomy

        emit, elements = _make_mock_events()
        trainer = Anatomy(emit)
        self.stealth_mock.GetSkillLockState.side_effect = states
        if on_set:
            self.stealth_mock.SetSkillLockState.side_effect = lambda *_: on_set(
                trainer
            )
        with patch.object(
            trainer, "perform_skill", side_effect=trainer.terminate
        ) as perform, patch("packages.base.progress.log_event") as log:
            trainer._run_session()
        events = [c for c in log.call_args_list if c.args[0] == "session.skill_lock"]
        return trainer, perform, events, elements

    def test_up_sends_nothing(self):
        """An Up skill gets no lock request."""
        _, perform, events, _ = self._run(lambda _: 0)
        self.stealth_mock.SetSkillLockState.assert_not_called()
        perform.assert_called_once()
        self.assertEqual(events, [])

    def test_down_and_locked_are_set_to_up(self):
        """Down and Locked skills are raised, then training starts."""
        for previous, label in ((1, "down"), (2, "locked")):
            with self.subTest(label):
                self.stealth_mock.SetSkillLockState.reset_mock()
                _, perform, events, _ = self._run([previous, previous, 0])
                self.stealth_mock.SetSkillLockState.assert_called_once_with(1, 0)
                perform.assert_called_once()
                self.assertEqual(events[0].kwargs["previous_state"], label)
                self.assertEqual(events[0].kwargs["state"], "up")

    def test_unconfirmed_or_unknown_skill_does_not_train(self):
        """Stop before training when Up cannot be confirmed."""
        for skill_id in (1, -1):
            with self.subTest(skill_id=skill_id):
                self.stealth_mock.GetSkillID.return_value = skill_id
                trainer, perform, _, elements = self._run(lambda _: 2)
                perform.assert_not_called()
                self.assertEqual(trainer._stop_reason, "skill_lock")
                elements["status_bar"].Update.assert_called_with(
                    "Anatomy: could not set the skill to Up"
                )

    def test_stop_at_cap_leaves_the_lock_alone(self):
        """A capped skill stops before the lock check."""
        self.stealth_mock.GetSkillValue.return_value = 100.0
        trainer, perform, _, _ = self._run(lambda _: 2)
        self.stealth_mock.SetSkillLockState.assert_not_called()
        perform.assert_not_called()
        self.assertEqual(trainer._stop_reason, "skill_cap")

    def test_manual_stop_during_wait_keeps_its_reason(self):
        """Stop during confirmation stays a manual stop."""
        trainer, perform, _, _ = self._run(
            lambda _: 2, on_set=lambda trainer: trainer.terminate()
        )
        perform.assert_not_called()
        self.assertEqual(trainer._stop_reason, "manual")

    def test_selection_shows_the_state(self):
        """Selecting a skill shows its lock; no skill or connection shows a dash."""
        import uuot

        from gui.config.window import CHOOSE_SKILL

        window, elements = _make_mock_window()
        app = uuot.UltimateUOTrainer(window, MagicMock(last_skill=lambda: None))
        shown = elements["skill_state"].Update
        self.stealth_mock.GetSkillLockState.return_value = 1
        app._refresh_skill("Anatomy")
        shown.assert_called_with("Down")
        app._refresh_skill(CHOOSE_SKILL)
        shown.assert_called_with("—")
        self.stealth_mock.GetSkillLockState.side_effect = RuntimeError("no data")
        app._refresh_skill("Anatomy")
        shown.assert_called_with("—")
        app.selection.character_id = ""
        app._refresh_skill("Anatomy")
        shown.assert_called_with("—")
        self.stealth_mock.SetSkillLockState.assert_not_called()

    def test_training_shows_the_confirmed_change_and_later_ones(self):
        """Show Up once confirmed and keep a later user change."""
        from packages.anatomy import Anatomy

        emit, elements = _make_mock_events()
        trainer = Anatomy(emit)
        shown = elements["skill_state"].Update
        self.stealth_mock.GetSkillLockState.side_effect = [2, 2, 0]
        self.assertTrue(trainer._poll_session())
        shown.assert_called_with("Locked")
        self.assertTrue(trainer._ensure_skill_up())
        shown.assert_called_with("Up")
        self.stealth_mock.SetSkillLockState.reset_mock()
        self.stealth_mock.GetSkillLockState.side_effect = None
        self.stealth_mock.GetSkillLockState.return_value = 1
        self.assertTrue(trainer._poll_session())
        shown.assert_called_with("Down")
        self.stealth_mock.SetSkillLockState.assert_not_called()
