"""Regression checks for the offline ServUO bracket audit."""

from scripts.audit_training_plans import _gaps, _rows, _spell_window
from tests.trainer_support import EventCollector, TrainerTestCase


class TrainingAuditTests(TrainerTestCase):
    """Exercise the gain rules independently of the chosen spell thresholds."""

    def test_exclusive_bounds(self):
        """Detect gaps on either side without counting the next bracket."""
        self.assertEqual(_gaps(0, 600, 200, 575), ["0–20", "57.5–60"])
        self.assertEqual(_gaps(200, 575, 200, 575), [])
        self.assertEqual(_gaps(575, 600, 200, 575), ["57.5–60"])
        self.assertEqual(_gaps(800, 1200, 0, 0), ["80–120"])

    def test_override_windows(self):
        """Use the special gain paths for moves, transformations and resistance."""
        cases = (
            ("Bushido", "MomentumStrike", 70, (70, 120)),
            ("Necromancy", "VampiricEmbraceSpell", 99, (99, 120)),
            ("Resisting Spells", "ManaVampireSpell", None, (0, 0)),
            ("Resisting Spells", "WeakenSpell", None, (0, 120)),
        )
        for skill, name, required, expected in cases:
            with self.subTest(name=name):
                definition = {"class": name, "required_skill": required}
                self.assertEqual(_spell_window(skill, definition), expected)

    def test_imbuing_formula_matches_the_live_gump(self):
        """Reproduce chances shown at 68.7 skill, and where each value gains."""
        from scripts.audit_training_plans import _imbuing_chance, _imbuing_gain_start

        self.assertAlmostEqual(_imbuing_chance(68.7, 4), 189.5)
        self.assertAlmostEqual(_imbuing_chance(68.7, 100), 62.9)
        self.assertEqual(_imbuing_gain_start(14), 23.4)
        self.assertEqual(_imbuing_gain_start(100), 61.6)

    def test_registered_plans(self):
        """Exercise all selectors and check recipe coverage and circle rounding."""
        from packages.registry import SKILL_TRAINERS, training_plan
        from packages.servuo_data import _catalog

        rows = list(_rows(_catalog()))
        self.assertEqual(
            len(rows), sum(len(training_plan(skill)) for skill in SKILL_TRAINERS)
        )
        for skill, name, _, window, gap in rows:
            with self.subTest(skill=skill, name=name):
                self.assertFalse(gap, gap)
                if skill == "Magery" and name == "Greater Heal":
                    self.assertEqual(window, "22.9–62.9")
                if name == "Decode Treasure Map":
                    self.assertEqual(window, "81–121")

    def test_effective_selection_does_not_advance_base_progress(self):
        """Use bonuses and penalties for actions, keeping rates and cap on base."""
        from packages.crafting import Carpentry
        from packages.events import SkillProgress
        from packages.spellcasting import Magery

        client = self.stealth_mock
        client.GetSkillValue.return_value = 20
        client.GetSkillCurrentValue.return_value = 25

        collector = EventCollector()
        trainer = Carpentry(collector)
        self.assertEqual(trainer._select_recipe().name, "Foot Stool")
        client.GetSkillCurrentValue.return_value = 19
        trainer._update_stats()
        self.assertEqual(trainer._select_recipe().name, "Barrel Staves")
        progress = collector.of_type(SkillProgress)[-1]
        self.assertEqual((progress.real, progress.effective), (20, 19))
        self.assertEqual(trainer._gain, 0)
        client.GetSkillCurrentValue.return_value = 100
        mage = Magery(collector)
        self.assertTrue(mage._can_continue())
        self.assertEqual(mage._select_spell().name, "Air Elemental")

    def test_racial_floor_uses_servuo_status_packet_ids(self):
        """Humans already exceed Healing Stone's limit at zero base skill."""
        from packages.client.character import effective_skill
        from packages.spellcasting import Mysticism

        client = self.stealth_mock
        client.GetSkillValue.return_value = 0
        client.GetSkillCurrentValue.return_value = 0
        client.GetExtInfo.return_value = {"Race": 1}
        trainer = Mysticism(EventCollector())
        self.assertEqual(trainer._select_spell().name, "Sleep")
        self.assertEqual(trainer._current, 0)
        client.GetExtInfo.return_value = {"Race": 2}
        self.assertEqual(effective_skill("Mysticism"), 0)
        client.GetExtInfo.return_value = {"Race": 3}
        self.assertEqual(effective_skill("Imbuing"), 30)
        self.assertEqual(effective_skill("Throwing"), 20)
        self.assertEqual(effective_skill("Mysticism"), 0)

    def test_pentagram_needs_secondary_skill(self):
        """Do not consume supplies when Magery is too low for the pentagram."""
        from packages.crafting import Carpentry

        collector = EventCollector()
        trainer = Carpentry(collector)
        trainer._effective = 103.9
        self.stealth_mock.GetSkillCurrentValue.return_value = 74.9
        trainer.perform_skill()
        self.assertIn("75.0 effective Magery", collector.last_status)
        self.stealth_mock.UseObject.assert_not_called()
