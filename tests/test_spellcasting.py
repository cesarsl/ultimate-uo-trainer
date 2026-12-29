"""Spell trainer behavior and catalog integration."""

import json
from unittest.mock import patch

from tests.trainer_support import ROOT_DIR, TrainerTestCase, _make_mock_window


class SpellcastingTests(TrainerTestCase):
    """Exercise spell selection, targeting and resource checks."""

    def test_registered_spell_trainers_at_50(self):
        """Verify each skill's cast, targeting rule and cooldown at 50 skill."""
        from uuot import SKILL_TRAINERS

        window, _ = _make_mock_window()
        self.stealth_mock.ObjAtLayer.return_value = 0
        for skill, name, target, cooldown in (
            ("Bushido", "Confidence", False, 3.0),
            ("Chivalry", "Divine Fury", False, 3.0),
            ("Magery", "Greater Heal", True, 3.5),
            ("Mysticism", "Stone Form", False, 3.5),
            ("Necromancy", "Wraith Form", False, 3.5),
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
        from packages.spellcasting import Magery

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

    def test_low_mana_keeps_trance_and_weapon(self):
        """Do not break a trance or let Meditation disarm a weapon bracket."""
        from packages.spellcasting import Bushido, Magery, Necromancy

        client = self.stealth_mock
        client.Mana.return_value = 1
        client.WarTargetID.return_value = 11
        client.GetDistance.return_value = 1
        for trainer_type, skill in ((Necromancy, 10), (Bushido, 65), (Bushido, 100)):
            with self.subTest(trainer=trainer_type.__name__, skill=skill):
                trainer = trainer_type(_make_mock_window()[0])
                trainer._effective = skill
                trainer._cap = 120
                trainer.perform_skill()
                self.assertFalse(trainer._stop_event.is_set())
                self.assertIn("waiting for mana", trainer._activity())
        with patch("packages.client.character.meditating", return_value=True):
            trainer = Magery(_make_mock_window()[0])
            trainer.perform_skill()
        self.assertIn("meditating", trainer._activity())
        client.UseSkill.assert_not_called()
        client.Cast.assert_not_called()

    def test_chivalry_never_casts_the_enemy_of_one_toggle(self):
        """Every Chivalry cast from 35 to 70 must reach a skill roll."""
        from packages.spellcasting import Chivalry

        trainer = Chivalry(_make_mock_window()[0])
        for skill, expected in ((60, "Divine Fury"), (69.9, "Divine Fury"),
                                (70, "Holy Light")):
            trainer._effective = skill
            self.assertEqual(trainer._select_spell().name, expected)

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
                trainer._effective = lower_bounds.get(
                    skill, trainer._MIN_TRAINING_SKILL
                )
                spell = trainer._select_spell()
                self.assertEqual(spell.name, row["name"])
                self.assertEqual(spell.mana_cost, row["servuo"]["required_mana"])
                self.assertEqual(spell.self_target, row["self_target"])
                lower_bounds[skill] = row["trainer_max_skill"]

    def test_minimum_and_ceiling_do_not_cast(self):
        """An out-of-range character should get instructions before using mana."""
        from packages.registry import SKILL_TRAINERS

        for skill, value in (
            ("Chivalry", 4.9),
            ("Chivalry", 115),
            ("Bushido", 24.9),
            ("Ninjitsu", 19.9),
            ("Magery", 120),
        ):
            with self.subTest(skill=skill, value=value):
                trainer = SKILL_TRAINERS[skill](_make_mock_window()[0])
                trainer._effective = value
                trainer.perform_skill()
                self.assertEqual(trainer._stop_reason, "spell")
                self.assertIn("effective skill", trainer._stop_detail)
        self.stealth_mock.Cast.assert_not_called()

    def test_hp_and_tithing_guards(self):
        """Check combat health and tithing before sending a cast."""
        from packages.spellcasting import Chivalry, Necromancy

        window, _ = _make_mock_window()
        self.stealth_mock.HP.return_value = 30
        self.assertFalse(Necromancy(window)._can_continue())
        self.stealth_mock.GetExtInfo.return_value = {"Tithing_points": 29}
        chivalry = Chivalry(window)
        chivalry._effective = 105
        chivalry.perform_skill()
        self.assertIn("30 tithing", chivalry._stop_detail)
        self.stealth_mock.Cast.assert_not_called()

    def test_word_of_death_only_attacks_selected_opponent(self):
        """Never auto-select or self-target the final Spellweaving spell."""
        from packages.registry import supports_target
        from packages.spellcasting import Spellweaving

        client = self.stealth_mock
        self.assertTrue(supports_target("Spellweaving"))
        client.WarTargetID.return_value = 52
        for target in (0, 51, client.Self(), 52):
            trainer = Spellweaving(_make_mock_window()[0])
            trainer._effective = 85
            trainer._custom_target_id = target
            trainer.perform_skill()
            if target != 52:
                self.assertIn("Pick Target", trainer._stop_detail)
                client.Cast.assert_not_called()
        client.TargetToObject.assert_called_once_with(52)
        client.WaitTargetSelf.assert_not_called()
        client.Cast.assert_called_once_with("Word of Death")

    def test_combat_moves_require_setup_and_do_not_toggle_off(self):
        """Reject idle combat and avoid cancelling a move before the hit."""
        from packages.spellcasting import Bushido, Ninjitsu

        client = self.stealth_mock
        window, _ = _make_mock_window()
        idle = Bushido(window)
        idle._effective = 95
        idle.perform_skill()
        self.assertIn("melee", idle._stop_detail)
        ninja = Ninjitsu(window)
        ninja._effective = 65
        ninja.perform_skill()
        self.assertIn("stealth", ninja._stop_detail)
        client.Cast.assert_not_called()

        active = Bushido(window)
        active._effective = 95
        client.WarTargetID.return_value = 11
        client.GetDistance.return_value = 1
        active.perform_skill()
        client.IsActiveSpellAbility.return_value = True
        active.perform_skill()
        client.Cast.assert_called_once_with("Lightning Strike")

    @patch("packages.spellcasting.trainer.monotonic")
    def test_spell_specific_cooldown(self, clock):
        """Wait out Evasion without delaying the next eligible spell."""
        from packages.spellcasting import Bushido

        trainer = Bushido(_make_mock_window()[0])
        trainer._effective = 80
        for now in (0, 3, 19):
            clock.return_value = now
            trainer.perform_skill()
        self.stealth_mock.Cast.assert_called_once_with("Evasion")
        trainer._effective = 70
        trainer.perform_skill()
        self.stealth_mock.Cast.assert_called_with("Counter Attack")

    @patch("packages.spellcasting.trainer.monotonic")
    def test_fizzle_clears_spell_cooldown_and_summon_wait(self, clock):
        """A fizzled cast clears Evasion's cooldown instead of waiting 22s."""
        from packages.spellcasting import Bushido

        trainer = Bushido(_make_mock_window()[0])
        trainer._effective = 80
        clock.return_value = 0
        trainer.perform_skill()
        self.stealth_mock.HighJournal.return_value = 1
        self.stealth_mock.Journal.return_value = "The spell fizzles."
        clock.return_value = 4
        trainer.perform_skill()
        self.assertEqual(self.stealth_mock.Cast.call_count, 2)

    @patch("packages.spellcasting.trainer.monotonic")
    def test_renewal_waits_after_buff(self, clock):
        """Gift of Renewal stays locked for a minute after the visible buff."""
        from packages.spellcasting import Spellweaving

        trainer = Spellweaving(_make_mock_window()[0])
        trainer._effective = 5
        client = self.stealth_mock
        clock.return_value = 0
        client.GetBuffBarInfo.return_value = [{"ClilocID1": 1031602}]
        trainer.perform_skill()
        client.GetBuffBarInfo.return_value = []
        clock.return_value = 55
        trainer.perform_skill()
        client.Cast.assert_not_called()
        clock.return_value = 65
        trainer.perform_skill()
        client.Cast.assert_called_once_with("Gift of Renewal")

    def test_summons_and_mana(self):
        """Wait for temporary summons and stop on insufficient maximum mana."""
        from packages.spellcasting import Magery

        window, _ = _make_mock_window()
        client = self.stealth_mock
        client.GetExtInfo.return_value = {"PetsMax": 5, "PetsCurrent": 3}
        trainer = Magery(window)
        trainer._effective = 100
        trainer.perform_skill()
        client.GetExtInfo.return_value["PetsCurrent"] = 5
        trainer.perform_skill()
        self.assertFalse(trainer._stop_event.is_set())
        self.assertIn("follower slots", trainer._activity())
        client.Cast.assert_called_once_with("Summon Air Elemental")
        client.Mana.return_value = client.MaxMana.return_value = 10
        trainer._effective = 50
        trainer.perform_skill()
        self.assertIn("needs 11 mana", trainer._stop_detail)
        client.UseSkill.assert_not_called()

    def test_missing_spell_stops_on_journal_feedback(self):
        """Do not keep casting a spell the server says is missing."""
        from packages.spellcasting import Magery

        trainer = Magery(_make_mock_window()[0])
        trainer.perform_skill()
        self.stealth_mock.HighJournal.return_value = 1
        self.stealth_mock.Journal.return_value = "You do not have that spell!"
        trainer.perform_skill()
        self.assertIn("Greater Heal", trainer._stop_detail)
        self.stealth_mock.Cast.assert_called_once_with("Greater Heal")

    def test_opponent_changes_during_word_of_death(self):
        """Verify the picked opponent again before submitting a harmful target."""
        from packages.spellcasting import Spellweaving

        client = self.stealth_mock
        trainer = Spellweaving(_make_mock_window()[0])
        trainer._effective = 90
        trainer._custom_target_id = 52
        with patch(
            "packages.spellcasting.requirements.WarTargetID", side_effect=[52, 53]
        ):
            trainer.perform_skill()
        client.Cast.assert_called_once_with("Word of Death")
        client.TargetToObject.assert_not_called()
        self.assertIn("Pick Target", trainer._stop_detail)

    def test_lightning_strike_checks_personal_cap(self):
        """An equipment bonus can prevent a roll below the plan's 120 limit."""
        from packages.spellcasting import Bushido

        client = self.stealth_mock
        client.GetSkillValue.return_value = 95
        client.GetSkillCurrentValue.return_value = 100
        trainer = Bushido(_make_mock_window()[0])
        trainer.perform_skill()
        self.assertIn("remove Bushido bonuses", trainer._stop_detail)
        client.Cast.assert_not_called()
