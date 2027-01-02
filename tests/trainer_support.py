"""Shared fake Stealth client and window for the trainer test suites."""

import sys
import types
import unittest
from functools import lru_cache
from pathlib import Path
from unittest.mock import MagicMock

ROOT_DIR = Path(__file__).resolve().parent.parent


@lru_cache(maxsize=1)
def _shared_stealth() -> types.ModuleType:
    stealth_mock = types.ModuleType("stealth")
    stealth_mock.CharName = MagicMock(return_value="TestChar")
    stealth_mock.Connected = MagicMock(return_value=True)
    stealth_mock.Dead = MagicMock(return_value=False)
    stealth_mock.GetSkillValue = MagicMock(return_value=50.0)
    stealth_mock.GetSkillCurrentValue = MagicMock(return_value=50.0)
    stealth_mock.GetSkillCap = MagicMock(return_value=100.0)
    stealth_mock.GetStatLockState = MagicMock(return_value=0)
    stealth_mock.GetSkillID = MagicMock(return_value=1)
    stealth_mock.GetSkillLockState = MagicMock(return_value=0)
    stealth_mock.SetSkillLockState = MagicMock()
    stealth_mock.GetQuantity = MagicMock(return_value=1)
    stealth_mock.IsContainer = MagicMock(return_value=True)
    stealth_mock.IsObjectExists = MagicMock(return_value=True)
    stealth_mock.GetARStatus = MagicMock(return_value=True)
    stealth_mock.MaxWeight = MagicMock(return_value=100)
    stealth_mock.MoveItem = MagicMock(return_value=True)
    stealth_mock.Equip = MagicMock(return_value=True)
    stealth_mock.Wait = MagicMock()
    stealth_mock.Weight = MagicMock(return_value=0)
    stealth_mock.GetParent = MagicMock(return_value=0)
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
    stealth_mock.ShardName = MagicMock(return_value="TestShard")
    stealth_mock.SetFindDistance = MagicMock()
    stealth_mock.Backpack = MagicMock(return_value=0xAAAA)
    stealth_mock.BankLayer = MagicMock(return_value=29)
    stealth_mock.FindType = MagicMock(return_value=0x55555)
    stealth_mock.ObjAtLayer = MagicMock(return_value=0x77777)
    stealth_mock.RhandLayer = MagicMock(return_value=1)
    stealth_mock.LhandLayer = MagicMock(return_value=2)
    stealth_mock.Cast = MagicMock()
    stealth_mock.HorseLayer = MagicMock(return_value=25)
    stealth_mock.IsActiveSpellAbility = MagicMock(return_value=False)
    stealth_mock.WarTargetID = MagicMock(return_value=0)
    stealth_mock.IsNPC = MagicMock(return_value=True)
    stealth_mock.IsDead = MagicMock(return_value=False)
    stealth_mock.Mana = MagicMock(return_value=50)
    stealth_mock.MaxMana = MagicMock(return_value=100)
    stealth_mock.UseObject = MagicMock()
    stealth_mock.FindTypesArrayEx = MagicMock(return_value=0x88888)
    stealth_mock.FindTypeEx = MagicMock(return_value=0x66666)
    stealth_mock.FindFullQuantity = MagicMock(return_value=0)
    stealth_mock.GetClilocByID = MagicMock(
        return_value="You don't have the resources required to make that item."
    )
    stealth_mock.GetType = MagicMock(return_value=0x13B9)
    stealth_mock.GetTooltipRec = MagicMock(return_value=[])
    stealth_mock.BpackLayer = MagicMock(return_value=21)
    stealth_mock.ObjAtLayerEx = MagicMock(return_value=0xBBBB)
    stealth_mock.GetGumpFullLines = MagicMock(return_value=[])
    stealth_mock.GetGumpButtonsDescription = MagicMock(return_value=[])
    stealth_mock.GetGumpTextLines = MagicMock(return_value=[])
    stealth_mock.GetGumpsCount = MagicMock(return_value=0)
    stealth_mock.GetGumpSerial = MagicMock(return_value=0)
    stealth_mock.NumGumpButton = MagicMock()
    stealth_mock.GetFindedList = MagicMock(return_value=[0x12345, 0x23456])
    stealth_mock.Attack = MagicMock()
    stealth_mock.SetWarMode = MagicMock()
    stealth_mock.TargetToXYZ = MagicMock()
    stealth_mock.WaitTargetTile = MagicMock()
    stealth_mock.GetStaticTilesArray = MagicMock(return_value=[])
    stealth_mock.GetLandTilesArray = MagicMock(return_value=[])
    stealth_mock.GetCell = MagicMock()
    stealth_mock.ReadStaticsXY = MagicMock(return_value=[])
    stealth_mock.GetStaticTileData = MagicMock()
    stealth_mock.IsWorldCellPassable = MagicMock(return_value=(False, 0))
    stealth_mock.Ground = MagicMock(return_value=0)
    stealth_mock.WorldNum = MagicMock(return_value=0)
    stealth_mock.GetX = MagicMock(return_value=100)
    stealth_mock.GetY = MagicMock(return_value=200)
    stealth_mock.GetZ = MagicMock(return_value=0)
    stealth_mock.GetColor = MagicMock(return_value=0)
    stealth_mock.GetDirection = MagicMock(return_value=0)
    stealth_mock.GetPathArray3D = MagicMock(return_value=[])
    stealth_mock.StepQ = MagicMock(return_value=0)
    stealth_mock.TargetToTile = MagicMock()
    stealth_mock.HP = MagicMock(return_value=100)
    stealth_mock.Poisoned = MagicMock(return_value=False)
    stealth_mock.Stam = MagicMock(return_value=50)
    stealth_mock.MaxStam = MagicMock(return_value=100)
    stealth_mock.IsPoisoned = MagicMock(return_value=False)
    stealth_mock.GetHP = MagicMock(return_value=0)
    stealth_mock.GetMaxHP = MagicMock(return_value=0)
    stealth_mock.MobileCanBeRenamed = MagicMock(return_value=False)
    stealth_mock.IsWarMode = MagicMock(return_value=False)
    stealth_mock.MaxHP = MagicMock(return_value=100)
    stealth_mock.Str = MagicMock(return_value=100)
    stealth_mock.Dex = MagicMock(return_value=80)
    stealth_mock.Int = MagicMock(return_value=45)
    stealth_mock.GetBuffBarInfo = MagicMock(return_value=[])
    stealth_mock.GetExtInfo = MagicMock(return_value={"StatCap": 255})
    stealth_mock.SetStatState = MagicMock()
    stealth_mock.ClientRequestObjectTarget = MagicMock()
    stealth_mock.ClientPrint = MagicMock()
    stealth_mock.UOSay = MagicMock()
    stealth_mock.WaitForClientTargetResponse = MagicMock(return_value=True)
    stealth_mock.ClientTargetResponse = MagicMock(return_value={"ID": 0xCAFE})
    stealth_mock.HighJournal = MagicMock(return_value=0)
    stealth_mock.Journal = MagicMock(return_value="")
    stealth_mock.AutoSell = MagicMock()
    stealth_mock.ClearContextMenu = MagicMock()
    stealth_mock.GetContextMenuRec = MagicMock(return_value=None)
    stealth_mock.GetTooltip = MagicMock(return_value="")
    stealth_mock.RequestContextMenu = MagicMock()
    stealth_mock.SetContextMenuHook = MagicMock()
    sys.modules["stealth"] = stealth_mock
    return stealth_mock


def _make_mock_window():
    elements = {
        key: MagicMock()
        for key in (
            "status_bar",
            "alert",
            "char_name",
            "requirements_text",
            "training_plan",
            "skill_flag",
            "skill_current",
            "skill_real",
            "skill_cap",
            "skill_session",
            "skill_gain_rate",
            "skill_eta",
            "skill_state",
            "craft_summary",
            "session_clock",
            "rate_hint",
            "skill_progress",
            "skill_combo",
            "toggle",
            "queue",
            "queue_progress",
            "history",
            "sell",
            "tidy",
            "pick_target",
            "resource_container",
            "bank_resources",
            "output_container",
            "bank_output",
            "walk_radius",
            "health_limit",
            "resume",
            "char_stats",
            "stat_total",
            "stat_limit_str",
            "stat_limit_dex",
            "stat_limit_int",
        )
    }
    window = MagicMock()
    window.Element.side_effect = elements.__getitem__
    return window, elements


class EventCollector:
    """Plain event listener for trainer tests that do not need mock widgets."""

    def __init__(self) -> None:
        self.events = []

    def __call__(self, event) -> None:
        self.events.append(event)

    def of_type(self, event_type) -> list:
        """Return emitted events that are instances of *event_type*."""
        return [event for event in self.events if isinstance(event, event_type)]

    @property
    def statuses(self) -> list:
        """Return all emitted Status messages in order."""
        from packages.events import Status

        return [event.message for event in self.of_type(Status)]

    @property
    def last_status(self) -> str:
        """Return the latest emitted Status message, or empty string."""
        messages = self.statuses
        return messages[-1] if messages else ""


def _make_mock_events():
    """Return an ``emit`` that shows events in a mock window, and its elements."""
    from functools import partial

    from gui.run_events import show_event

    window, elements = _make_mock_window()
    return partial(show_event, window), elements


class TrainerTestCase(unittest.TestCase):
    """Unit tests for skill trainers and controller behavior."""

    @classmethod
    def setUpClass(cls):
        """Install a mocked stealth module before running tests."""
        cls.stealth_mock = _shared_stealth()
        if str(ROOT_DIR) not in sys.path:
            sys.path.insert(0, str(ROOT_DIR))
        if str(ROOT_DIR / "scripts") not in sys.path:
            sys.path.insert(0, str(ROOT_DIR / "scripts"))

    def setUp(self):
        """Reset mock return values and call histories."""
        self.stealth_mock.GetGumpsCount.side_effect = None
        self.stealth_mock.GetGumpsCount.return_value = 0
        self.stealth_mock.GetGumpSerial.side_effect = None
        self.stealth_mock.GetGumpSerial.return_value = 0
        self.stealth_mock.TargetToObject.side_effect = None
        self.stealth_mock.Connected.return_value = True
        self.stealth_mock.Dead.return_value = False
        self.stealth_mock.GetSkillValue.return_value = 50.0
        self.stealth_mock.GetSkillCurrentValue.return_value = 50.0
        self.stealth_mock.GetSkillCap.return_value = 100.0
        self.stealth_mock.GetSkillID.return_value = 1
        self.stealth_mock.GetSkillLockState.side_effect = None
        self.stealth_mock.GetSkillLockState.return_value = 0
        self.stealth_mock.SetSkillLockState.reset_mock(side_effect=True)
        self.stealth_mock.GetName.return_value = "Wandering Healer"
        self.stealth_mock.ObjAtLayer.return_value = 0x77777
        # Unmapped Clilocs use their individual English fallbacks.
        self.stealth_mock.GetClilocByID.return_value = ""
        self.stealth_mock.GetGumpFullLines.return_value = []
        self.stealth_mock.GetGumpButtonsDescription.return_value = []
        self.stealth_mock.GetGumpTextLines.return_value = []
        self.stealth_mock.GetType.side_effect = None
        self.stealth_mock.GetType.return_value = 0x13B9
        self.stealth_mock.GetTooltipRec.side_effect = None
        self.stealth_mock.GetTooltipRec.return_value = []
        self.stealth_mock.GetQuantity.side_effect = None
        self.stealth_mock.GetQuantity.return_value = 1
        self.stealth_mock.IsContainer.return_value = True
        self.stealth_mock.MaxWeight.return_value = 100
        self.stealth_mock.MoveItem.reset_mock()
        self.stealth_mock.MoveItem.side_effect = None
        self.stealth_mock.MoveItem.return_value = True
        self.stealth_mock.Equip.reset_mock(side_effect=True)
        self.stealth_mock.Equip.return_value = True
        self.stealth_mock.Wait.reset_mock()
        self.stealth_mock.Weight.side_effect = None
        self.stealth_mock.Weight.return_value = 0
        self.stealth_mock.GetParent.return_value = 0
        self.stealth_mock.GetParent.side_effect = None
        self.stealth_mock.FindFullQuantity.side_effect = None
        self.stealth_mock.FindTypeEx.side_effect = None
        self.stealth_mock.BankLayer.return_value = 29
        self.stealth_mock.GetFindedList.side_effect = None
        self.stealth_mock.GetFindedList.return_value = [0x12345, 0x23456]
        self.stealth_mock.ClientTargetResponse.side_effect = None
        self.stealth_mock.ClientTargetResponse.return_value = {"ID": 0xCAFE}
        self.stealth_mock.WaitForClientTargetResponse.side_effect = None
        self.stealth_mock.WaitForClientTargetResponse.return_value = True
        self.stealth_mock.Hidden.return_value = False
        self.stealth_mock.FindNotoriety.return_value = 0x12345
        self.stealth_mock.FindItem.return_value = 0x12345
        self.stealth_mock.FindType.return_value = 0x55555
        self.stealth_mock.FindTypesArrayEx.side_effect = None
        self.stealth_mock.FindTypesArrayEx.return_value = 0x88888
        self.stealth_mock.ObjAtLayer.return_value = 0x77777
        self.stealth_mock.Mana.return_value = 50
        self.stealth_mock.GetDistance.return_value = 3
        self.stealth_mock.UseSkill.reset_mock()
        self.stealth_mock.Cast.reset_mock()
        self.stealth_mock.MaxMana.return_value = 100
        self.stealth_mock.WarTargetID.return_value = 0
        self.stealth_mock.IsActiveSpellAbility.return_value = False
        self.stealth_mock.GetBuffBarInfo.return_value = []
        self.stealth_mock.WaitForTarget.return_value = True
        self.stealth_mock.UseObject.reset_mock()
        self.stealth_mock.ClientPrint.reset_mock()
        self.stealth_mock.UOSay.reset_mock()
        self.stealth_mock.UOSay.side_effect = None
        self.stealth_mock.NumGumpButton.reset_mock()
        self.stealth_mock.WaitTargetSelf.reset_mock()
        self.stealth_mock.HP.return_value = 100
        self.stealth_mock.Poisoned.return_value = False
        self.stealth_mock.Stam.return_value = 50
        self.stealth_mock.MaxStam.return_value = 100
        self.stealth_mock.GetHP.return_value = 0
        self.stealth_mock.IsPoisoned.return_value = False
        self.stealth_mock.GetMaxHP.return_value = 0
        self.stealth_mock.MobileCanBeRenamed.return_value = False
        self.stealth_mock.IsNPC.return_value = True
        self.stealth_mock.MaxHP.return_value = 100
        self.stealth_mock.Str.return_value = 100
        self.stealth_mock.Dex.return_value = 80
        self.stealth_mock.Int.return_value = 45
        self.stealth_mock.GetExtInfo.return_value = {"StatCap": 255}
        self.stealth_mock.HighJournal.return_value = 0
        self.stealth_mock.Journal.return_value = ""
        self.stealth_mock.CancelTarget.reset_mock()
        self.stealth_mock.WaitForTarget.reset_mock()
        self.stealth_mock.GetGumpFullLines.reset_mock()
        self.stealth_mock.GetGumpButtonsDescription.reset_mock()
        self.stealth_mock.GetGumpTextLines.reset_mock()
        self.stealth_mock.GetStaticTilesArray.reset_mock()
        self.stealth_mock.GetStaticTilesArray.return_value = []
        self.stealth_mock.GetLandTilesArray.return_value = []
        self.stealth_mock.WorldNum.return_value = 0
        self.stealth_mock.TargetToObject.reset_mock()
        self.stealth_mock.WaitTargetTile.reset_mock()
        self.stealth_mock.TargetToTile.reset_mock()
        self.stealth_mock.GetColor.side_effect = None
        self.stealth_mock.GetColor.return_value = 0
        self.stealth_mock.GetPathArray3D.reset_mock(side_effect=True)
        self.stealth_mock.GetPathArray3D.return_value = []
        self.stealth_mock.StepQ.reset_mock(side_effect=True)
        self.stealth_mock.StepQ.return_value = 0
