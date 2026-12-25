"""Tests for trainers."""

import ast
import json
import time
from unittest.mock import patch

from tests.trainer_support import ROOT_DIR, TrainerTestCase, _make_mock_window


class TrainerTests(TrainerTestCase):
    """Exercise trainers behavior."""

    def test_character_switch_stops_before_reading_new_skill_values(self):
        """Do not credit a replacement character's skill to this session."""
        from packages.anatomy import Anatomy

        window, elements = _make_mock_window()
        trainer = Anatomy(window)
        with patch("packages.client.character.Self", return_value=123), patch(
            "packages.client.character.GetSkillValue", return_value=90.0
        ) as read:
            self.assertFalse(trainer._poll_session())
            read.assert_not_called()
        self.assertTrue(trainer._stop_event.is_set())
        message = elements["status_bar"].Update.call_args.args[0]
        self.assertIn("Character changed", message)

    def _stat_trainer(self, stats, limits):
        """Build a trainer whose stat locks follow the requested state."""
        from packages.anatomy import Anatomy

        locks = {0: 2, 1: 2, 2: 2}
        for name, side_effect in (
            ("stat_lock_state", lambda key: locks[("str", "dex", "int").index(key)]),
            (
                "set_stat_lock_state",
                lambda key, state: locks.__setitem__(
                    ("str", "dex", "int").index(key), state
                ),
            ),
        ):
            patcher = patch(
                f"packages.client.character.{name}", side_effect=side_effect
            )
            patcher.start()
            self.addCleanup(patcher.stop)
        with patch("packages.client.character.attributes", return_value=stats):
            trainer = Anatomy(_make_mock_window()[0])
        trainer.set_stat_limits(limits)
        return trainer, locks

    def test_stat_above_limit_goes_down_then_locks(self):
        """Lower INT to its target while DEX rises, leaving STR alone."""
        trainer, locks = self._stat_trainer((100, 25, 100), {"dex": 75, "int": 50})
        for values, expected in (
            ((100, 25, 100), {0: 2, 1: 0, 2: 1}),
            ((100, 74, 51), {0: 2, 1: 0, 2: 1}),
            ((100, 75, 50), {0: 2, 1: 2, 2: 2}),
        ):
            self.assertTrue(
                trainer._apply_stat_limits(dict(zip(("str", "dex", "int"), values)))
            )
            self.assertEqual(locks, expected)

    def test_buff_past_limit_does_not_lower_stat(self):
        """Lock a stat that only passes its target during the session."""
        trainer, locks = self._stat_trainer((100, 25, 25), {"str": 100})
        trainer._apply_stat_limits({"str": 111, "dex": 25, "int": 25})
        self.assertEqual(locks[0], 2)

    def test_shard_switch_while_waiting_for_target_stops_action(self):
        """Never send the previous shard's target to a new character."""
        from packages.base import TargetedItemTrainer, TargetedMobileTrainer

        window, _ = _make_mock_window()
        for cls in (TargetedMobileTrainer, TargetedItemTrainer):
            with self.subTest(cls=cls):
                trainer = cls(window, "Anatomy")
                trainer._custom_target_id = 0xCAFE
                with patch(
                    "packages.base.trainer.WaitForTarget", return_value=True
                ) as wait:
                    with patch(
                        "packages.client.character.ShardName",
                        side_effect=lambda: "Other" if wait.called else "TestShard",
                    ):
                        trainer.perform_skill()
                    wait.assert_called_once()
                self.assertTrue(trainer._stop_event.is_set())
                self.stealth_mock.TargetToObject.assert_not_called()

    def test_skills_metadata_and_registry(self):
        """Test skills metadata, setup schema consistency, and registry."""
        import uuot

        from packages.registry import supports_output_container, supports_target

        allowed_labels = {"Bring", "Equip", "Stand", "Target", "Output", "Note"}
        skills_path = ROOT_DIR / "assets" / "metadata" / "skills.json"
        with open(skills_path, "r", encoding="utf-8") as fh:
            skills = json.load(fh)

        skill_names = {info["name"] for info in skills.values()}
        for key, info in skills.items():
            name = info["name"]
            self.assertIn("name", info, f"Missing name for {key}")
            self.assertIn("flag", info, f"Missing flag for {key}")
            self.assertIn("setup", info, f"Missing setup for {key}")
            rows = info["setup"]
            self.assertIsInstance(rows, list, f"setup must be a list for {key}")
            self.assertTrue(1 <= len(rows) <= 3, f"setup must have 1-3 rows for {key}")
            for row in rows:
                self.assertEqual(len(row), 2, f"setup row must be [label, text]: {key}")
                label, text = row
                self.assertIn(label, allowed_labels, f"Unexpected label in {key}")
                self.assertTrue(text and text == text.strip(), f"Empty text in {key}")
                self.assertFalse(text.startswith("*"), f"Bullet prefix in {key}")
                self.assertFalse(text.endswith("."), f"Trailing period in {key}")
                if "Pick Target" in text:
                    self.assertTrue(supports_target(name), f"No Pick Target for {name}")
                if "Pick Output" in text:
                    self.assertTrue(
                        supports_output_container(name), f"No Pick Output for {name}"
                    )
            if "details" in info:
                details = info["details"]
                self.assertIsInstance(details, str, f"details must be str for {key}")
                self.assertTrue(details and details == details.strip())
            flag_path = (ROOT_DIR / "scripts" / info["flag"]).resolve()
            self.assertTrue(flag_path.is_file(), f"Missing flag image: {flag_path}")
        self.assertEqual(skill_names, set(uuot.SKILL_TRAINERS.keys()))

    def test_hiding_stops_on_terminate_and_resets_buttons(self):
        """Test hiding stops on terminate and resets buttons."""
        from packages.hiding import Hiding

        window, elements = _make_mock_window()
        trainer = Hiding(window)
        trainer._poll_interval = 0.02
        trainer.start()
        time.sleep(0.08)
        trainer.terminate()
        trainer.join(timeout=1.0)

        self.assertFalse(trainer.is_alive())
        self.stealth_mock.UseSkill.assert_any_call("Hiding")
        elements["toggle"].Update.assert_called_with(running=False)

    def test_hiding_stops_at_cap_disconnect_and_death(self):
        """Test hiding stops at cap disconnect and death."""
        from packages.hiding import Hiding

        window, elements = _make_mock_window()

        self.stealth_mock.GetSkillValue.return_value = 100.0
        trainer = Hiding(window)
        trainer.start()
        trainer.join(timeout=1.0)
        self.assertFalse(trainer.is_alive())
        last_msg = elements["status_bar"].Update.call_args.args[0]
        self.assertTrue(last_msg.startswith("Hiding reached cap (100.0) (+"))

        self.stealth_mock.GetSkillValue.return_value = 50.0
        self.stealth_mock.Connected.return_value = False
        trainer = Hiding(window)
        trainer.start()
        trainer.join(timeout=1.0)
        self.assertFalse(trainer.is_alive())
        last_msg = elements["status_bar"].Update.call_args.args[0]
        self.assertTrue(last_msg.startswith("Disconnected (+"))

        self.stealth_mock.Connected.return_value = True
        self.stealth_mock.Dead.return_value = True
        trainer = Hiding(window)
        trainer.start()
        trainer.join(timeout=1.0)
        self.assertFalse(trainer.is_alive())
        last_msg = elements["status_bar"].Update.call_args.args[0]
        self.assertTrue(last_msg.startswith("Character is dead (+"))

    def test_stealth_hides_first_when_not_hidden(self):
        """Test stealth hides first when not hidden."""
        from packages.stealth_skill import StealthSkill

        window, _ = _make_mock_window()
        trainer = StealthSkill(window)
        trainer.perform_skill()

        self.stealth_mock.UseSkill.assert_called_once_with("Hiding")

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.Hidden.return_value = True
        trainer.perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Stealth")

    def test_stealth_stops_when_hiding_below_30(self):
        """Test stealth stops when hiding below 30."""
        from packages.stealth_skill import StealthSkill

        window, elements = _make_mock_window()
        self.stealth_mock.GetSkillValue.side_effect = lambda skill: (
            10.0 if skill == "Hiding" else 0.0
        )
        try:
            trainer = StealthSkill(window)
            trainer.start()
            trainer.join(timeout=1.0)
        finally:
            self.stealth_mock.GetSkillValue.side_effect = None

        self.assertFalse(trainer.is_alive())
        self.stealth_mock.UseSkill.assert_not_called()
        elements["status_bar"].Update.assert_any_call(
            "Stealth requires Hiding >= 30.0 (10.0)"
        )

    def test_anatomy_targets_nearby_mobile_or_warns_when_none(self):
        """Test anatomy targets nearby mobile or warns when none."""
        from packages.anatomy import Anatomy

        window, elements = _make_mock_window()
        trainer = Anatomy(window)
        trainer.perform_skill()

        self.stealth_mock.CancelTarget.assert_called_once()
        self.stealth_mock.UseSkill.assert_called_once_with("Anatomy")
        self.stealth_mock.WaitForTarget.assert_called_once_with(2000)
        self.stealth_mock.TargetToObject.assert_called_once_with(0x12345)

        self.stealth_mock.CancelTarget.reset_mock()
        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        self.stealth_mock.FindNotoriety.return_value = 0
        self.stealth_mock.FindItem.return_value = 0
        trainer._target_id = 0
        trainer.perform_skill()

        self.stealth_mock.UseSkill.assert_not_called()
        self.stealth_mock.TargetToObject.assert_not_called()
        elements["status_bar"].Update.assert_called_with(
            "Anatomy: no nearby target found"
        )

    def test_new_easy_win_trainers(self):
        """Test new easy win trainers."""
        from packages.animal_lore import AnimalLore
        from packages.detecting_hidden import DetectingHidden
        from packages.evaluating_intelligence import EvaluatingIntelligence
        from packages.meditation import Meditation
        from packages.spirit_speak import SpiritSpeak

        window, _ = _make_mock_window()

        for cls, skill_name in (
            (EvaluatingIntelligence, "Evaluating Intelligence"),
            (AnimalLore, "Animal Lore"),
        ):
            self.stealth_mock.UseSkill.reset_mock()
            self.stealth_mock.TargetToObject.reset_mock()
            trainer = cls(window)
            trainer.perform_skill()
            self.stealth_mock.UseSkill.assert_called_once_with(skill_name)
            self.stealth_mock.TargetToObject.assert_called_once_with(0x12345)

        for cls, skill_name in (
            (SpiritSpeak, "Spirit Speak"),
            (Meditation, "Meditation"),
        ):
            self.stealth_mock.UseSkill.reset_mock()
            trainer = cls(window)
            trainer.perform_skill()
            self.stealth_mock.UseSkill.assert_called_once_with(skill_name)

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        dh = DetectingHidden(window)
        dh.perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Detecting Hidden")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x99999)

    def test_item_trainers_and_gain_rate(self):
        """Test item trainers and gain rate."""
        from packages.arms_lore import ArmsLore
        from packages.item_identification import ItemIdentification

        window, elements = _make_mock_window()

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        arms = ArmsLore(window)
        arms.perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Arms Lore")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x77777)

        # Fallback to backpack when hands are empty
        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        item_id = ItemIdentification(window)
        item_id.perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Item Identification")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x55555)

        # Gain/hr update
        arms._update_stats()
        elements["skill_gain_rate"].Update.assert_called_with("—")

    def test_musicianship_trainer(self):
        """Use a backpack instrument or report that none was found."""
        from packages.musicianship import Musicianship

        window, elements = _make_mock_window()

        # Musicianship uses found instrument
        musician = Musicianship(window)
        musician.perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0x88888)

        # Musicianship warns when no instrument found
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.FindTypesArrayEx.return_value = 0
        self.stealth_mock.FindItem.return_value = 0
        musician.perform_skill()
        self.stealth_mock.UseObject.assert_not_called()
        elements["status_bar"].Update.assert_called_with(
            "Musicianship: no instrument found in backpack"
        )

    def test_peacemaking_and_healing(self):
        """Check self-targeting for peacemaking and healing."""
        from packages.healing import Healing
        from packages.peacemaking import Peacemaking

        window, elements = _make_mock_window()

        # Peacemaking -> UseSkill + target self
        self.stealth_mock.TargetToObject.reset_mock()
        peace = Peacemaking(window)
        peace.perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Peacemaking")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x99999)

        # Healing -> UseObject bandage + target self
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        heal = Healing(window)
        self.stealth_mock.HP.return_value = 50
        heal.perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0x55555)
        self.stealth_mock.TargetToObject.assert_called_once_with(0x99999)

        # Healing warns when no bandages found
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.FindType.return_value = 0
        self.stealth_mock.FindItem.return_value = 0
        heal.perform_skill()
        self.stealth_mock.UseObject.assert_not_called()
        elements["status_bar"].Update.assert_called_with(
            "Healing: no bandages found in backpack"
        )

    def test_items_and_manaapple(self):
        """Test item properties and mana apple use."""
        from packages.items import Item
        from packages.manaapple import ManaApple

        # Item handles unknown cliloc IDs and durability cleanly
        self.stealth_mock.GetTooltipRec.return_value = [
            {"Cliloc_ID": 99999999, "Params": []},
            {"Cliloc_ID": 1060639, "Params": ["45", "50"]},
            {"Cliloc_ID": 1072789, "Params": ["7"]},
        ]
        item = Item("0x1234")
        self.assertEqual(item.durability, {"current": 45, "total": 50})
        self.assertEqual(item.weight, 7)

        self.stealth_mock.GetTooltipRec.return_value = [
            {"Cliloc_ID": 1072788, "Params": ["1"]},
        ]
        self.assertEqual(Item("0x1234").weight, 1)

        # ManaApple uses found apple and stops cleanly
        self.stealth_mock.UseObject.reset_mock()
        apple = ManaApple(cooldown=0.05)
        apple.start()
        time.sleep(0.03)
        apple.terminate()
        apple.join(timeout=1.0)
        self.assertFalse(apple.is_alive())
        self.stealth_mock.UseObject.assert_called_with(0x66666)

        # ManaApple exits cleanly on ConnectionError without raising
        with patch("packages.manaapple.find_type", side_effect=ConnectionError):
            ManaApple(cooldown=0.05).run()

    def test_taste_forensic_and_begging(self):
        """Test taste identification, forensic evaluation and begging."""
        from packages.begging import Begging
        from packages.forensic_evaluation import ForensicEvaluation
        from packages.taste_identification import TasteIdentification

        window, _ = _make_mock_window()

        self.stealth_mock.UseSkill.reset_mock()
        TasteIdentification(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Taste Identification")

        for cls, skill_name in (
            (ForensicEvaluation, "Forensic Evaluation"),
            (Begging, "Begging"),
        ):
            self.stealth_mock.UseSkill.reset_mock()
            cls(window).perform_skill()
            self.stealth_mock.UseSkill.assert_called_once_with(skill_name)

    def test_discordance_herding_snooping_and_tracking(self):
        """Test discordance herding snooping and tracking."""
        from packages.discordance import Discordance
        from packages.herding import Herding
        from packages.snooping import Snooping
        from packages.tracking import Tracking

        window, _ = _make_mock_window()

        self.stealth_mock.UseSkill.reset_mock()
        Discordance(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Discordance")

        # Herding uses crook and targets animal then self
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        self.stealth_mock.GetType.return_value = 0x0E81
        Herding(window).perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0x77777)
        self.assertEqual(
            [c.args[0] for c in self.stealth_mock.TargetToObject.call_args_list],
            [0x12345, 0x99999],
        )

        # Snooping opens target's backpack
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.IsNPC.return_value = False
        Snooping(window).perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0xBBBB)

        # Tracking uses skill and clicks gump button if gump opens
        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1]
        try:
            t = Tracking(window)
            t.perform_skill()
        finally:
            self.stealth_mock.GetGumpsCount.side_effect = None
        self.stealth_mock.UseSkill.assert_called_once_with("Tracking")
        self.stealth_mock.NumGumpButton.assert_called_once_with(0, 1)

    def test_camping_veterinary_and_provocation(self):
        """Test camping veterinary and provocation."""
        from packages.camping import Camping
        from packages.provocation import Provocation
        from packages.veterinary import Veterinary

        window, _ = _make_mock_window()

        self.stealth_mock.UseObject.reset_mock()
        Camping(window).perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0x55555)

        camping = Camping(window)
        with patch("packages.camping.find_type", return_value=0):
            camping.perform_skill()
        self.assertTrue(camping._skipped)
        self.assertEqual(camping._hint, "Camping: no kindling found in backpack")

        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        Veterinary(window).perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0x55555)
        self.stealth_mock.TargetToObject.assert_called_once_with(0x12345)

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        Provocation(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Provocation")
        self.assertEqual(
            [c.args[0] for c in self.stealth_mock.TargetToObject.call_args_list],
            [0x12345, 0x23456],
        )

    def test_lockpicking_removetrap_taming_and_poisoning(self):
        """Test lockpicking removetrap taming and poisoning."""
        from packages.animal_taming import AnimalTaming
        from packages.lockpicking import Lockpicking
        from packages.poisoning import Poisoning
        from packages.remove_trap import RemoveTrap

        window, _ = _make_mock_window()

        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        Lockpicking(window).perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0x55555)
        self.stealth_mock.TargetToObject.assert_called_once_with(0x88888)

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        RemoveTrap(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Remove Trap")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x88888)

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        AnimalTaming(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Animal Taming")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x12345)

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        self.stealth_mock.GetType.return_value = 0x0F52  # Dagger
        Poisoning(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Poisoning")
        self.assertEqual(
            [c.args[0] for c in self.stealth_mock.TargetToObject.call_args_list],
            [0x55555, 0x77777],
        )

    def test_stealing_focus_combat_and_gathering(self):
        """Test stealing, focus, combat and gathering."""
        from packages.combat import (
            Archery,
            Fencing,
            MaceFighting,
            Parrying,
            Swordsmanship,
            Tactics,
            Throwing,
            Wrestling,
        )
        from packages.fishing import Fishing
        from packages.focus import Focus
        from packages.gathering import Lumberjacking
        from packages.mining import Mining
        from packages.stealing import Stealing

        window, _ = _make_mock_window()

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        self.stealth_mock.ObjAtLayer.return_value = 0  # Both hands free
        Stealing(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Stealing")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x12345)
        self.stealth_mock.ObjAtLayer.return_value = 0x77777

        Focus(window).perform_skill()

        for cls in (
            Archery,
            Fencing,
            MaceFighting,
            Parrying,
            Swordsmanship,
            Tactics,
            Throwing,
            Wrestling,
        ):
            self.stealth_mock.Attack.reset_mock()
            cls(window).perform_skill()
            self.stealth_mock.SetWarMode.assert_called_with(True)
            self.stealth_mock.Attack.assert_called_once_with(0x12345)

        for cls, expected_x in ((Mining, 100), (Lumberjacking, 101), (Fishing, 102)):
            water = cls is Fishing
            self.stealth_mock.UseObject.reset_mock()
            self.stealth_mock.TargetToXYZ.reset_mock()
            self.stealth_mock.TargetToTile.reset_mock()
            if cls is Lumberjacking:
                self.stealth_mock.GetStaticTilesArray.return_value = [
                    (0x0CCD, 101, 200, 0)
                ]
            else:
                self.stealth_mock.GetStaticTilesArray.return_value = []
            self.stealth_mock.GetLandTilesArray.return_value = [
                (0x00A8, 102, 200, 0) if water else (0x0245, 100, 200, 0)
            ]
            skill = 80.0 if water else 50.0
            self.stealth_mock.GetSkillCurrentValue.return_value = skill
            # Lumberjacking chops only with the axe in hand.
            trainer = cls(window)
            trainer._RESULT_POLLS = 1  # No server reply comes in this test.
            with patch("packages.gathering.tools.equipped", return_value=0x88888):
                trainer.perform_skill()
            self.stealth_mock.UseObject.assert_called_once_with(0x88888)
            if cls is Lumberjacking:
                self.stealth_mock.TargetToTile.assert_called_once_with(
                    0x0CCD, expected_x, 200, 0
                )
                self.stealth_mock.TargetToXYZ.assert_not_called()
            else:
                self.stealth_mock.TargetToXYZ.assert_called_once_with(
                    expected_x, 200, 0
                )

    def test_lumberjacking_selects_nearest_tree_tile(self):
        """Target the nearest in-range tree static instead of a fixed offset."""
        from packages.gathering import Lumberjacking

        window, elements = _make_mock_window()
        self.stealth_mock.GetType.return_value = 0x0F43
        self.stealth_mock.GetStaticTilesArray.return_value = [
            (0x0CCA, 102, 200, 0),
            (0x0CCD, 101, 200, 2),
            (0x0CCD, 104, 200, 0),
        ]

        trainer = Lumberjacking(window)
        trainer._RESULT_POLLS = 1
        trainer.perform_skill()

        self.stealth_mock.GetStaticTilesArray.assert_called_once_with(
            80,
            180,
            120,
            220,
            0,
            list(Lumberjacking._TREE_TILE_TYPES),
        )
        self.stealth_mock.UseObject.assert_called_once_with(0x77777)
        self.stealth_mock.TargetToTile.assert_called_once_with(0x0CCD, 101, 200, 2)

        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.TargetToTile.reset_mock()
        self.stealth_mock.GetStaticTilesArray.return_value = []
        Lumberjacking(window).perform_skill()
        self.stealth_mock.UseObject.assert_not_called()
        self.stealth_mock.TargetToTile.assert_not_called()
        elements["status_bar"].Update.assert_called_with(
            "Lumberjacking: no tree within 20 tiles of the start"
        )

    def test_trainer_exception_is_reported_and_controls_reset(self):
        """Report a trainer exception and restore the UI controls."""
        from packages.base import BaseSkillTrainer

        class FailingTrainer(BaseSkillTrainer):
            """Trainer that raises an error for lifecycle testing."""

            def __init__(self, window):
                super().__init__(window, skill_name="Failing Skill")

            def perform_skill(self):
                """Raise an intentional error during the training action."""
                raise RuntimeError("intentional failure")

        window, elements = _make_mock_window()
        trainer = FailingTrainer(window)
        trainer.start()
        trainer.join(timeout=1.0)

        self.assertFalse(trainer.is_alive())
        elements["status_bar"].Update.assert_any_call(
            "Failing Skill: error (intentional failure)"
        )
        elements["skill_combo"].Update.assert_called_with(disabled=False)
        elements["pick_target"].Update.assert_called_with(disabled=False)
        elements["toggle"].Update.assert_called_with(running=False)

    def test_pep8_and_pep257_conformance(self):
        """Verify module/public docstrings and <=88 char line lengths."""
        py_files = (
            list((ROOT_DIR / "gui").rglob("*.py"))
            + list((ROOT_DIR / "packages").rglob("*.py"))
            + list((ROOT_DIR / "logger").glob("*.py"))
            + [ROOT_DIR / "scripts" / "uuot.py"]
            + list((ROOT_DIR / "tests").glob("*.py"))
        )
        for path in py_files:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(path))
            self.assertIsNotNone(
                ast.get_docstring(tree), f"{path}: missing module docstring"
            )
            for node in ast.walk(tree):
                if isinstance(
                    node, (ast.ClassDef, ast.FunctionDef)
                ) and not node.name.startswith("_"):
                    self.assertIsNotNone(
                        ast.get_docstring(node),
                        f"{path}: missing docstring on {node.name}",
                    )
            long_lines = [
                idx + 1 for idx, line in enumerate(src.splitlines()) if len(line) > 88
            ]
            self.assertEqual(long_lines, [], f"{path}: lines >88 chars: {long_lines}")
            trailing_ws = [
                idx + 1
                for idx, line in enumerate(src.splitlines())
                if line != line.rstrip()
            ]
            self.assertEqual(
                trailing_ws, [], f"{path}: trailing whitespace on {trailing_ws}"
            )

    def test_low_hp_guard_and_custom_target(self):
        """Test low HP safety stop and custom target override."""
        from packages.anatomy import Anatomy
        from packages.combat import Swordsmanship

        window, elements = _make_mock_window()

        # Low HP stops CombatTrainer before attacking
        self.stealth_mock.HP.return_value = 20
        self.stealth_mock.MaxHP.return_value = 100
        self.stealth_mock.Attack.reset_mock()
        sword = Swordsmanship(window)
        sword.start()
        sword.join(timeout=1.0)
        self.assertFalse(sword.is_alive())
        self.stealth_mock.Attack.assert_not_called()
        last_msg = elements["status_bar"].Update.call_args.args[0]
        self.assertTrue(last_msg.startswith("Swordsmanship: low HP (20/100) (+"))

        # Custom target overrides auto-discovery
        self.stealth_mock.TargetToObject.reset_mock()
        anatomy = Anatomy(window)
        anatomy._custom_target_id = 0xCAFE
        anatomy.perform_skill()
        self.stealth_mock.TargetToObject.assert_called_once_with(0xCAFE)

    def test_auto_heal_bandage_and_magery_fallback(self):
        """Test auto-heal uses bandages first, then Magery Greater Heal."""
        from packages.combat import Swordsmanship

        window, _ = _make_mock_window()
        sword = Swordsmanship(window)

        # HP at 60/100 (< 70%) with bandage available
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        sword._try_auto_heal(60, 100)
        self.stealth_mock.UseObject.assert_called_once_with(0x55555)
        self.stealth_mock.TargetToObject.assert_called_once_with(0x99999)

        # No bandages -> falls back to Magery Greater Heal
        sword._last_heal_time = None
        self.stealth_mock.FindType.return_value = 0
        self.stealth_mock.FindItem.return_value = 0
        self.stealth_mock.Cast.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        sword._try_auto_heal(60, 100)
        self.stealth_mock.Cast.assert_called_once_with("Greater Heal")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x99999)

    def test_session_gain_and_char_stats(self):
        """Test session gain formatting and character stat gain tracking."""
        from packages.hiding import Hiding

        window, elements = _make_mock_window()
        hiding = Hiding(window)

        self.stealth_mock.GetSkillValue.return_value = 50.5
        self.stealth_mock.Str.return_value = 102
        hiding._update_stats()
        elements["skill_session"].Update.assert_called_with("+0.5")
        rows = elements["char_stats"].Update.call_args.args[0]
        self.assertEqual(rows["str"], "102 (+2)")
        self.assertEqual(rows["dex"], "80")
        self.assertEqual(rows["str_state"], "Up")
        elements["stat_total"].Update.assert_called_with("227 / 255")

        self.stealth_mock.Dex.return_value = 79
        self.stealth_mock.Int.return_value = 44
        hiding._update_stats()
        rows = elements["char_stats"].Update.call_args.args[0]
        self.assertEqual(rows["dex"], "79 (-1)")
        self.assertEqual(rows["int"], "44 (-1)")
        elements["stat_total"].Update.assert_called_with("225 / 255")

        self.stealth_mock.Str.return_value = 99
        hiding._update_stats()
        rows = elements["char_stats"].Update.call_args.args[0]
        self.assertEqual(rows["str"], "99 (-1)")
