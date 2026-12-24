"""Set Lumberjacking to Up so the connected character can gain skill."""

from stealth import AddToSystemJournal, GetSkillID, SetSkillLockState


SKILL_UP = 0
LUMBERJACKING = GetSkillID("Lumberjacking")

if LUMBERJACKING < 0:
    AddToSystemJournal("Could not find the Lumberjacking skill.")
else:
    SetSkillLockState(LUMBERJACKING, SKILL_UP)
    AddToSystemJournal("Lumberjacking set to Up.")
