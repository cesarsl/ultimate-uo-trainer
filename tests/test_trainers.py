"""Unit tests for Ultimate UO Trainer skill trainers, controller, and style."""

import ast
import json
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT_DIR = Path(__file__).resolve().parent.parent


def _install_stealth_mock() -> types.ModuleType:
    stealth_mock = types.ModuleType("stealth")
    stealth_mock.CharName = MagicMock(return_value="TestChar")
    stealth_mock.Connected = MagicMock(return_value=True)
    stealth_mock.Dead = MagicMock(return_value=False)
    stealth_mock.GetSkillValue = MagicMock(return_value=50.0)
    stealth_mock.GetSkillCurrentValue = MagicMock(return_value=50.0)
    stealth_mock.GetSkillCap = MagicMock(return_value=100.0)
    stealth_mock.UseSkill = MagicMock()
    stealth_mock.Hidden = MagicMock(return_value=False)
    stealth_mock.CancelTarget = MagicMock()
    stealth_mock.WaitForTarget = MagicMock(return_value=True)
    stealth_mock.WaitTargetSelf = MagicMock()
    stealth_mock.TargetToObject = MagicMock()
    stealth_mock.FindItem = MagicMock(return_value=0x12345)
    stealth_mock.FindNotoriety = MagicMock(return_value=0x12345)
    stealth_mock.GetDistance = MagicMock(return_value=3)
    stealth_mock.GetName = MagicMock(return_value="Wandering Healer")
    stealth_mock.Ignore = MagicMock()
    stealth_mock.Self = MagicMock(return_value=0x99999)
    stealth_mock.SetFindDistance = MagicMock()
    stealth_mock.Backpack = MagicMock(return_value=0xAAAA)
    stealth_mock.FindType = MagicMock(return_value=0x55555)
    stealth_mock.ObjAtLayer = MagicMock(return_value=0x77777)
    stealth_mock.RhandLayer = MagicMock(return_value=1)
    stealth_mock.LhandLayer = MagicMock(return_value=2)
    stealth_mock.Cast = MagicMock()
    stealth_mock.Mana = MagicMock(return_value=50)
    stealth_mock.MaxMana = MagicMock(return_value=100)
    stealth_mock.UseObject = MagicMock()
    stealth_mock.FindTypesArrayEx = MagicMock(return_value=0x88888)
    stealth_mock.FindTypeEx = MagicMock(return_value=0x66666)
    stealth_mock.GetType = MagicMock(return_value=0x13B9)
    stealth_mock.GetTooltipRec = MagicMock(return_value=[])
    stealth_mock.BpackLayer = MagicMock(return_value=21)
    stealth_mock.ObjAtLayerEx = MagicMock(return_value=0xBBBB)
    stealth_mock.GetGumpsCount = MagicMock(return_value=0)
    stealth_mock.NumGumpButton = MagicMock()
    stealth_mock.GetFindedList = MagicMock(return_value=[0x12345, 0x23456])
    stealth_mock.Attack = MagicMock()
    stealth_mock.SetWarMode = MagicMock()
    stealth_mock.TargetToXYZ = MagicMock()
    stealth_mock.GetX = MagicMock(return_value=100)
    stealth_mock.GetY = MagicMock(return_value=200)
    stealth_mock.GetZ = MagicMock(return_value=0)
    stealth_mock.HP = MagicMock(return_value=100)
    stealth_mock.MaxHP = MagicMock(return_value=100)
    stealth_mock.Str = MagicMock(return_value=100)
    stealth_mock.Dex = MagicMock(return_value=80)
    stealth_mock.Int = MagicMock(return_value=45)
    stealth_mock.GetExtInfo = MagicMock(return_value={"StatCap": 255})
    stealth_mock.ClientRequestObjectTarget = MagicMock()
    stealth_mock.WaitForClientTargetResponse = MagicMock(return_value=True)
    stealth_mock.ClientTargetResponse = MagicMock(return_value={"ID": 0xCAFE})
    stealth_mock.HighJournal = MagicMock(return_value=0)
    stealth_mock.Journal = MagicMock(return_value="")
    sys.modules["stealth"] = stealth_mock
    return stealth_mock


def _make_mock_window():
    elements = {
        key: MagicMock()
        for key in (
            "status_bar",
            "char_name",
            "requirements_text",
            "skill_flag",
            "skill_current",
            "skill_real",
            "skill_cap",
            "skill_session",
            "skill_gain_rate",
            "skill_progress",
            "skill_combo",
            "toggle",
            "pick_target",
            "char_stats",
            "stat_total",
        )
    }
    window = MagicMock()
    window.Element.side_effect = elements.__getitem__
    return window, elements


class TrainerTests(unittest.TestCase):
    """Unit tests for skill trainers and controller behavior."""

    @classmethod
    def setUpClass(cls):
        """Install a mocked stealth module before running tests."""
        cls.stealth_mock = _install_stealth_mock()
        if str(ROOT_DIR) not in sys.path:
            sys.path.insert(0, str(ROOT_DIR))
        if str(ROOT_DIR / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT_DIR / "scripts"))

    def setUp(self):
        """Reset mock return values and call histories."""
        self.stealth_mock.Connected.return_value = True
        self.stealth_mock.Dead.return_value = False
        self.stealth_mock.GetSkillValue.return_value = 50.0
        self.stealth_mock.GetSkillCurrentValue.return_value = 50.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        self.stealth_mock.Hidden.return_value = False
        self.stealth_mock.FindNotoriety.return_value = 0x12345
        self.stealth_mock.FindItem.return_value = 0x12345
        self.stealth_mock.FindType.return_value = 0x55555
        self.stealth_mock.FindTypesArrayEx.return_value = 0x88888
        self.stealth_mock.ObjAtLayer.return_value = 0x77777
        self.stealth_mock.Mana.return_value = 50
        self.stealth_mock.GetDistance.return_value = 3
        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.Cast.reset_mock()
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.NumGumpButton.reset_mock()
        self.stealth_mock.WaitTargetSelf.reset_mock()
        self.stealth_mock.HP.return_value = 100
        self.stealth_mock.MaxHP.return_value = 100
        self.stealth_mock.Str.return_value = 100
        self.stealth_mock.Dex.return_value = 80
        self.stealth_mock.Int.return_value = 45
        self.stealth_mock.GetExtInfo.return_value = {"StatCap": 255}
        self.stealth_mock.HighJournal.return_value = 0
        self.stealth_mock.Journal.return_value = ""
        self.stealth_mock.CancelTarget.reset_mock()
        self.stealth_mock.WaitForTarget.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()

    def test_skills_metadata_and_registry(self):
        """Test skills metadata and registry."""
        import uuot

        skills_path = ROOT_DIR / "assets" / "metadata" / "skills.json"
        with open(skills_path, "r", encoding="utf-8") as fh:
            skills = json.load(fh)

        skill_names = {info["name"] for info in skills.values()}
        for key, info in skills.items():
            self.assertIn("name", info, f"Missing name for {key}")
            self.assertIn("requirements", info, f"Missing requirements for {key}")
            self.assertIn("flag", info, f"Missing flag for {key}")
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
        self.stealth_mock.GetSkillValue.side_effect = (
            lambda skill: 10.0 if skill == "Hiding" else 0.0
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
        elements["skill_gain_rate"].Update.assert_called_with("0.0")

    def test_magery_and_musicianship_trainers(self):
        """Test magery and musicianship trainers."""
        from packages.magery import Magery
        from packages.musicianship import Musicianship

        window, elements = _make_mock_window()

        # Magery casts Greater Heal at 50.0 when mana is sufficient
        magery = Magery(window)
        magery.perform_skill()
        self.stealth_mock.WaitTargetSelf.assert_called_once()
        self.stealth_mock.Cast.assert_called_once_with("Greater Heal")

        # Magery meditates when mana is too low
        self.stealth_mock.Cast.reset_mock()
        self.stealth_mock.Mana.return_value = 2
        magery.perform_skill()
        self.stealth_mock.Cast.assert_not_called()
        self.stealth_mock.UseSkill.assert_called_once_with("Meditation")

        # Musicianship uses found instrument
        musician = Musicianship(window)
        musician.perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0x88888)

        # Musicianship warns when no instrument found
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.FindTypesArrayEx.return_value = 0
        self.stealth_mock.FindItem.return_value = 0
        musician._instrument_id = 0
        musician.perform_skill()
        self.stealth_mock.UseObject.assert_not_called()
        elements["status_bar"].Update.assert_called_with(
            "Musicianship: no instrument found in backpack"
        )

    def test_chivalry_necromancy_peacemaking_and_healing(self):
        """Test chivalry necromancy peacemaking and healing."""
        from packages.chivalry import Chivalry
        from packages.healing import Healing
        from packages.necromancy import Necromancy
        from packages.peacemaking import Peacemaking

        window, elements = _make_mock_window()

        # Chivalry at 50.0 -> Divine Fury
        chiv = Chivalry(window)
        chiv.perform_skill()
        self.stealth_mock.Cast.assert_called_once_with("Divine Fury")

        # Necromancy at 50.0 -> Horrific Beast
        self.stealth_mock.Cast.reset_mock()
        necro = Necromancy(window)
        necro.perform_skill()
        self.stealth_mock.Cast.assert_called_once_with("Horrific Beast")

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

    def test_bushido_ninjitsu_items_and_manaapple(self):
        """Test bushido ninjitsu items and manaapple."""
        from packages.bushido import Bushido
        from packages.items import Item
        from packages.manaapple import ManaApple
        from packages.ninjitsu import Ninjitsu

        window, _ = _make_mock_window()

        self.stealth_mock.Cast.reset_mock()
        Bushido(window).perform_skill()
        self.stealth_mock.Cast.assert_called_once_with("Confidence")

        self.stealth_mock.Cast.reset_mock()
        Ninjitsu(window).perform_skill()
        self.stealth_mock.Cast.assert_called_once_with("Mirror Image")

        # Item handles unknown cliloc IDs and durability cleanly
        self.stealth_mock.GetTooltipRec.return_value = [
            {"Cliloc_ID": 99999999, "Params": []},
            {"Cliloc_ID": 1060639, "Params": ["45", "50"]},
            {"Cliloc_ID": 1072789, "Params": ["7"]},
        ]
        item = Item("0x1234")
        self.assertEqual(item.durability, {"current": 45, "total": 50})
        self.assertEqual(item.weight, 7)

        # ManaApple uses found apple and stops cleanly
        self.stealth_mock.UseObject.reset_mock()
        apple = ManaApple(cooldown=0.05)
        apple.start()
        time.sleep(0.03)
        apple.terminate()
        apple.join(timeout=1.0)
        self.assertFalse(apple.is_alive())
        self.stealth_mock.UseObject.assert_called_with(0x66666)

    def test_spellweaving_mysticism_taste_forensic_and_begging(self):
        """Test spellweaving mysticism taste forensic and begging."""
        from packages.begging import Begging
        from packages.forensic_evaluation import ForensicEvaluation
        from packages.mysticism import Mysticism
        from packages.spellweaving import Spellweaving
        from packages.taste_identification import TasteIdentification

        window, _ = _make_mock_window()

        self.stealth_mock.Cast.reset_mock()
        Spellweaving(window).perform_skill()
        self.stealth_mock.Cast.assert_called_once_with("Reaper Form")

        self.stealth_mock.Cast.reset_mock()
        Mysticism(window).perform_skill()
        self.stealth_mock.Cast.assert_called_once_with("Stone Form")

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
        Snooping(window).perform_skill()
        self.stealth_mock.UseObject.assert_called_once_with(0xBBBB)

        # Tracking uses skill and clicks gump button if gump opens
        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        try:
            t = Tracking(window)
            t._stop_event.set()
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
        Poisoning(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Poisoning")
        self.assertEqual(
            [c.args[0] for c in self.stealth_mock.TargetToObject.call_args_list],
            [0x55555, 0x77777],
        )

    def test_resist_stealing_focus_combat_and_gathering(self):
        """Test resist stealing focus combat and gathering."""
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
        from packages.focus import Focus
        from packages.gathering import Fishing, Lumberjacking, Mining
        from packages.resisting_spells import ResistingSpells
        from packages.stealing import Stealing

        window, _ = _make_mock_window()

        self.stealth_mock.Cast.reset_mock()
        self.stealth_mock.WaitTargetSelf.reset_mock()
        ResistingSpells(window).perform_skill()
        self.stealth_mock.WaitTargetSelf.assert_called_once()
        self.stealth_mock.Cast.assert_called_once_with("Weaken")

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()
        Stealing(window).perform_skill()
        self.stealth_mock.UseSkill.assert_called_once_with("Stealing")
        self.stealth_mock.TargetToObject.assert_called_once_with(0x55555)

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
            self.stealth_mock.UseObject.reset_mock()
            self.stealth_mock.TargetToXYZ.reset_mock()
            cls(window).perform_skill()
            self.stealth_mock.UseObject.assert_called_once_with(0x88888)
            self.stealth_mock.TargetToXYZ.assert_called_once_with(expected_x, 200, 0)

    def test_crafting_trainers(self):
        """Test crafting trainers."""
        from packages.crafting import (
            Alchemy,
            Blacksmithy,
            BowcraftFletching,
            Carpentry,
            Cartography,
            Cooking,
            Imbuing,
            Inscription,
            Tailoring,
            Tinkering,
        )

        window, _ = _make_mock_window()

        for cls in (
            Alchemy,
            Blacksmithy,
            BowcraftFletching,
            Carpentry,
            Cartography,
            Cooking,
            Inscription,
            Tailoring,
            Tinkering,
        ):
            self.stealth_mock.UseObject.reset_mock()
            self.stealth_mock.NumGumpButton.reset_mock()
            self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1, 1]
            try:
                t = cls(window)
                t._stop_event.set()
                t.perform_skill()
                # Second call in same bracket uses Make Last (21)
                self.stealth_mock.GetGumpsCount.side_effect = [0, 1]
                t.perform_skill()
            finally:
                self.stealth_mock.GetGumpsCount.side_effect = None
            self.stealth_mock.UseObject.assert_called_with(0x88888)
            # First craft selected category + item, second craft clicked Make Last (21)
            self.assertEqual(
                self.stealth_mock.NumGumpButton.call_args_list[-1].args,
                (0, 21),
            )

        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.NumGumpButton.reset_mock()
        self.stealth_mock.GetGumpsCount.side_effect = [0, 1, 1]
        try:
            imb = Imbuing(window)
            imb._stop_event.set()
            imb.perform_skill()
        finally:
            self.stealth_mock.GetGumpsCount.side_effect = None
        self.stealth_mock.UseSkill.assert_called_once_with("Imbuing")
        self.stealth_mock.NumGumpButton.assert_called_once_with(0, 2)

    def test_controller_lifecycle_and_selection(self):
        """Test controller lifecycle and selection."""
        import tempfile
        from unittest.mock import patch

        import uuot

        mock_window, elements = _make_mock_window()
        mock_window.get_skill_choice.return_value = "Hiding"

        # Test controller uses temporary state file
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / ".uuot_state.json"
            with (
                patch.object(uuot, "STATE_FILE", state_path),
                patch.object(uuot, "TrainerWindow", return_value=mock_window),
            ):
                app = uuot.UltimateUOTrainer()
                app._on_skill_selected("Hiding")
                self.assertTrue(state_path.is_file())

                # Re-creating controller restores last selected skill
                mock_window2, elements2 = _make_mock_window()
                with patch.object(uuot, "TrainerWindow", return_value=mock_window2):
                    uuot.UltimateUOTrainer()
                elements2["skill_combo"].Update.assert_any_call("Hiding")

        elements["status_bar"].Update.assert_called_with("Ready")
        elements["char_name"].Update.assert_called_with("TestChar")

        # Selecting a valid skill populates info and enables toggle
        app._on_skill_selected("Hiding")
        elements["skill_real"].Update.assert_called_with("50.0")
        elements["skill_cap"].Update.assert_called_with("100.0")
        elements["skill_progress"].Update.assert_called_with(50.0)
        elements["toggle"].Update.assert_called_with(disabled=False)
        elements["pick_target"].Update.assert_called_with(
            visible=False, disabled=True
        )

        # Selecting a targeted skill shows Pick Target
        app._on_skill_selected("Anatomy")
        elements["pick_target"].Update.assert_called_with(
            visible=True, disabled=False
        )

        # Selecting "Choose a skill..." resets fields and disables toggle
        app._on_skill_selected("Choose a skill...")
        elements["skill_current"].Update.assert_called_with("-")
        elements["skill_gain_rate"].Update.assert_called_with("0.0")
        elements["toggle"].Update.assert_called_with(disabled=True)

        # Toggle starts and stops the trainer thread
        app._on_toggle()
        self.assertIsNotNone(app._thread)
        elements["skill_combo"].Update.assert_called_with(disabled=True)
        elements["toggle"].Update.assert_called_with(running=True)

        app._on_toggle()
        self.assertIsNone(app._thread)
        elements["skill_combo"].Update.assert_called_with(disabled=False)
        elements["toggle"].Update.assert_called_with(running=False)

        # Closing terminates an active thread
        app._on_toggle()
        self.assertIsNotNone(app._thread)
        app._on_close()
        self.assertIsNone(app._thread)

    def test_pep8_and_pep257_conformance(self):
        """Verify module/public docstrings and <=88 char line lengths."""
        py_files = (
            list((ROOT_DIR / "gui").rglob("*.py"))
            + list((ROOT_DIR / "packages").glob("*.py"))
            + list((ROOT_DIR / "logger").glob("*.py"))
            + [ROOT_DIR / "scripts" / "uuot.py", Path(__file__).resolve()]
        )
        for path in py_files:
            src = path.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(path))
            self.assertIsNotNone(
                ast.get_docstring(tree), f"{path}: missing module docstring"
            )
            for node in ast.walk(tree):
                if (
                    isinstance(node, (ast.ClassDef, ast.FunctionDef))
                    and not node.name.startswith("_")
                ):
                    self.assertIsNotNone(
                        ast.get_docstring(node),
                        f"{path}: missing docstring on {node.name}",
                    )
            long_lines = [
                idx + 1 for idx, line in enumerate(src.splitlines()) if len(line) > 88
            ]
            self.assertEqual(
                long_lines, [], f"{path}: lines >88 chars: {long_lines}"
            )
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
        from unittest.mock import patch

        import uuot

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

        # Pick Target locks target on controller
        window.get_skill_choice.return_value = "Anatomy"
        with (
            patch.object(uuot, "STATE_FILE", ROOT_DIR / ".test_uuot_state.json"),
            patch.object(uuot, "TrainerWindow", return_value=window),
        ):
            app = uuot.UltimateUOTrainer()
        state_tmp = ROOT_DIR / ".test_uuot_state.json"
        if state_tmp.exists():
            state_tmp.unlink()
        app._on_pick_target()
        time.sleep(0.05)
        self.assertEqual(app._custom_target_id, 0xCAFE)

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
        elements["char_stats"].Update.assert_called_with(
            "102 / 80 / 45 (+2/+0/+0)"
        )
        elements["stat_total"].Update.assert_called_with("227 / 255")


if __name__ == "__main__":
    unittest.main()
