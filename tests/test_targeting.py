"""Test selection and interruption across Stealth targeting cursors."""

from unittest.mock import call, patch

from tests.trainer_support import TrainerTestCase, _make_mock_window


class TargetingTests(TrainerTestCase):
    """Exercise trainers that customize one or both targeting steps."""

    def test_poisoning_uses_picked_item_after_potion(self):
        """A picked item takes precedence over automatic equipment selection."""
        from packages.poisoning import Poisoning

        trainer = Poisoning(_make_mock_window()[0])
        trainer._custom_target_id = 0xCAFE
        with patch.object(trainer, "_find_target_item") as find:
            trainer.perform_skill()
            find.assert_not_called()
        self.assertEqual(
            self.stealth_mock.TargetToObject.call_args_list,
            [call(0x55555), call(0xCAFE)],
        )

    def test_provocation_uses_picked_mobile_first(self):
        """Skip the player and the selected mobile when choosing the second."""
        from packages.provocation import Provocation

        trainer = Provocation(_make_mock_window()[0])
        trainer._custom_target_id = 0xCAFE
        self.stealth_mock.GetFindedList.return_value = [0x99999, 0xBEEF, 0xCAFE]
        trainer.perform_skill()
        self.assertEqual(
            self.stealth_mock.TargetToObject.call_args_list,
            [call(0xCAFE), call(0xBEEF)],
        )

    def test_provocation_requires_a_distinct_second_mobile(self):
        """A single selected mobile cannot be provoked against itself."""
        from packages.provocation import Provocation

        trainer = Provocation(_make_mock_window()[0])
        trainer._custom_target_id = 0xCAFE
        self.stealth_mock.GetFindedList.return_value = [0xCAFE]
        trainer.perform_skill()
        self.stealth_mock.UseSkill.assert_not_called()
        self.stealth_mock.TargetToObject.assert_not_called()

    def test_first_cursor_timeout_skips_second_target(self):
        """Do not send the weapon if the poison cursor never arrived."""
        from packages.poisoning import Poisoning

        self.stealth_mock.GetType.return_value = 0x0F52  # Dagger
        trainer = Poisoning(_make_mock_window()[0])
        with patch("packages.base.trainer.WaitForTarget", return_value=False) as wait:
            trainer.perform_skill()
            wait.assert_called_once_with(2000)
        self.stealth_mock.TargetToObject.assert_not_called()

    def test_switch_during_second_cursor_blocks_target(self):
        """Check the shard again after the first target was already sent."""
        from packages.provocation import Provocation

        trainer = Provocation(_make_mock_window()[0])
        trainer._custom_target_id = 0xCAFE
        with patch(
            "packages.base.trainer.WaitForTarget", return_value=True
        ) as wait, patch(
            "packages.client.character.ShardName",
            side_effect=lambda: "Other" if wait.call_count == 2 else "TestShard",
        ):
            trainer.perform_skill()
        self.assertTrue(trainer._stop_event.is_set())
        self.stealth_mock.TargetToObject.assert_called_once_with(0xCAFE)

    def test_stop_during_cursor_blocks_object_coordinates_and_tile(self):
        """Stop must cancel the pending action for every cursor shape."""
        from packages.gathering import Lumberjacking
        from packages.mining import Mining
        from packages.veterinary import Veterinary

        client = self.stealth_mock
        client.GetStaticTilesArray.return_value = [(0x0CCD, 101, 200, 0)]
        client.GetLandTilesArray.return_value = [(0x0245, 100, 200, 0)]
        client.TargetToXYZ.reset_mock()
        for cls in (Veterinary, Mining, Lumberjacking):
            with self.subTest(skill=cls.__name__):
                trainer = cls(_make_mock_window()[0])

                with patch("packages.gathering.tools.equipped", return_value=0x88888):
                    self._stop_at_cursor(trainer, trainer.perform_skill)
                client.TargetToObject.assert_not_called()
                client.TargetToXYZ.assert_not_called()
                client.WaitTargetTile.assert_not_called()
                client.TargetToTile.assert_not_called()

    def test_stop_during_auto_heal_prevents_attack(self):
        """A stop during the health check also cancels the next combat action."""
        from packages.combat import Swordsmanship

        trainer = Swordsmanship(_make_mock_window()[0])
        self.stealth_mock.HP.return_value = 50
        self.assertFalse(self._stop_at_cursor(trainer, trainer._poll_session))
        self.stealth_mock.TargetToObject.assert_not_called()

    def _stop_at_cursor(self, trainer, action):
        def stop(_timeout):
            """Stop the trainer as the cursor arrives."""
            trainer.terminate()
            return True

        with patch("packages.base.trainer.WaitForTarget", side_effect=stop) as wait:
            result = action()
            wait.assert_called_once()
        return result
