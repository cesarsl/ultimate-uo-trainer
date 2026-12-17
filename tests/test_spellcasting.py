"""Spell trainer behavior and catalog integration."""

import json

from tests.trainer_support import ROOT_DIR, TrainerTestCase, _make_mock_window


class SpellcastingTests(TrainerTestCase):
    """Exercise spell selection, targeting and resource checks."""

    def test_registered_spell_trainers_at_50(self):
        """Verify each skill's cast, targeting rule and cooldown at 50 skill."""
        from uuot import SKILL_TRAINERS

        window, _ = _make_mock_window()
        for skill, name, target, cooldown in (
            ("Bushido", "Confidence", False, 3.0),
            ("Chivalry", "Divine Fury", False, 3.0),
            ("Magery", "Greater Heal", True, 3.5),
            ("Mysticism", "Stone Form", False, 3.5),
            ("Necromancy", "Horrific Beast", False, 3.5),
            ("Ninjitsu", "Mirror Image", False, 3.0),
            ("Resisting Spells", "Weaken", True, 3.5),
            ("Spellweaving", "Reaper Form", False, 3.5),
        ):
            with self.subTest(skill=skill):
                self.stealth_mock.Cast.reset_mock()
                self.stealth_mock.WaitTargetSelf.reset_mock()
                trainer = SKILL_TRAINERS[skill](window)
                self.assertEqual(trainer._skill, skill)
                self.assertEqual(trainer._wait_time, cooldown)
                trainer.perform_skill()
                self.stealth_mock.Cast.assert_called_once_with(name)
                self.assertEqual(
                    self.stealth_mock.WaitTargetSelf.call_count, int(target)
                )

    def test_magery_meditates_until_cast_is_affordable(self):
        """Low mana leaves targeting untouched; exact mana allows a cast."""
        from packages.magery import Magery

        window, elements = _make_mock_window()
        trainer = Magery(window)
        cost = trainer._select_spell().mana_cost
        self.stealth_mock.Mana.return_value = cost - 1
        trainer.perform_skill()
        self.stealth_mock.Cast.assert_not_called()
        self.stealth_mock.CancelTarget.assert_not_called()
        self.stealth_mock.WaitTargetSelf.assert_not_called()
        self.stealth_mock.UseSkill.assert_called_once_with("Meditation")
        elements["status_bar"].Update.assert_called_with(
            f"Magery: meditating ({cost - 1}/100 mana)"
        )

        self.stealth_mock.Mana.return_value = cost
        trainer.perform_skill()
        self.stealth_mock.WaitTargetSelf.assert_called_once()
        self.stealth_mock.Cast.assert_called_once_with("Greater Heal")

    def test_resisting_spells_stops_at_low_hp(self):
        """The self-targeted resistance trainer must honor the health guard."""
        from packages.spellcasting import ResistingSpells

        self.stealth_mock.HP.return_value = 20
        window, elements = _make_mock_window()
        self.assertFalse(ResistingSpells(window)._can_continue())
        self.assertIn("low HP", elements["status_bar"].Update.call_args.args[0])

    def test_spell_plans_match_export_and_catalog(self):
        """Validate every bracket against the pinned ServUO spell definitions."""
        from servuo_trainer_export import _trainer_spell_configs
        from uuot import SKILL_TRAINERS

        path = ROOT_DIR / "assets/metadata/servuo_trainer_catalog.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))["spell_trainers"]
        exported = _trainer_spell_configs(ROOT_DIR)
        self.assertEqual(len(exported), len(catalog))
        window, _ = _make_mock_window()
        lower_bounds = {}
        for row, config in zip(catalog, exported):
            skill = row["skill"]
            with self.subTest(skill=skill, spell=row["name"]):
                self.assertEqual(config, {key: row[key] for key in config})
                trainer = SKILL_TRAINERS[skill](window)
                trainer._current = lower_bounds.get(skill, 0.0)
                spell = trainer._select_spell()
                self.assertEqual(spell.name, row["name"])
                self.assertEqual(spell.mana_cost, row["servuo"]["required_mana"])
                self.assertEqual(spell.self_target, row["self_target"])
                lower_bounds[skill] = row["trainer_max_skill"]
