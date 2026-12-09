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
    stealth_mock.TargetToObject = MagicMock()
    stealth_mock.FindItem = MagicMock(return_value=0x12345)
    stealth_mock.FindNotoriety = MagicMock(return_value=0x12345)
    stealth_mock.GetDistance = MagicMock(return_value=3)
    stealth_mock.GetName = MagicMock(return_value="Wandering Healer")
    stealth_mock.Ignore = MagicMock()
    stealth_mock.Self = MagicMock(return_value=0x99999)
    stealth_mock.SetFindDistance = MagicMock()
    sys.modules["stealth"] = stealth_mock
    return stealth_mock


def _make_mock_window():
    elements = {
        key: MagicMock()
        for key in (
            "status_bar",
            "skill_current",
            "skill_real",
            "skill_cap",
            "skill_session",
            "skill_progress",
            "skill_combo",
            "toggle",
        )
    }
    window = MagicMock()
    window.Element.side_effect = elements.__getitem__
    return window, elements


class TrainerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stealth_mock = _install_stealth_mock()
        if str(ROOT_DIR) not in sys.path:
            sys.path.insert(0, str(ROOT_DIR))
        if str(ROOT_DIR / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT_DIR / "scripts"))

    def setUp(self):
        self.stealth_mock.Connected.return_value = True
        self.stealth_mock.Dead.return_value = False
        self.stealth_mock.GetSkillValue.return_value = 50.0
        self.stealth_mock.GetSkillCurrentValue.return_value = 50.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        self.stealth_mock.Hidden.return_value = False
        self.stealth_mock.FindNotoriety.return_value = 0x12345
        self.stealth_mock.FindItem.return_value = 0x12345
        self.stealth_mock.GetDistance.return_value = 3
        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.CancelTarget.reset_mock()
        self.stealth_mock.WaitForTarget.reset_mock()
        self.stealth_mock.TargetToObject.reset_mock()

    def test_skills_metadata_and_registry(self):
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
        for trainer_skill in uuot.SKILL_TRAINERS:
            self.assertIn(trainer_skill, skill_names)

    def test_hiding_stops_on_terminate_and_resets_buttons(self):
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
        from packages.hiding import Hiding

        window, elements = _make_mock_window()

        self.stealth_mock.GetSkillValue.return_value = 100.0
        trainer = Hiding(window)
        trainer.start()
        trainer.join(timeout=1.0)
        self.assertFalse(trainer.is_alive())
        elements["status_bar"].Update.assert_any_call("Hiding reached cap (100.0)")

        self.stealth_mock.GetSkillValue.return_value = 50.0
        self.stealth_mock.Connected.return_value = False
        trainer = Hiding(window)
        trainer.start()
        trainer.join(timeout=1.0)
        self.assertFalse(trainer.is_alive())
        elements["status_bar"].Update.assert_any_call("Disconnected")

        self.stealth_mock.Connected.return_value = True
        self.stealth_mock.Dead.return_value = True
        trainer = Hiding(window)
        trainer.start()
        trainer.join(timeout=1.0)
        self.assertFalse(trainer.is_alive())
        elements["status_bar"].Update.assert_any_call("Character is dead")

    def test_stealth_hides_first_when_not_hidden(self):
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


if __name__ == "__main__":
    unittest.main()
