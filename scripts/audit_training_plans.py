"""Check active trainer brackets against the pinned ServUO gain rules offline.

Run python3 -m scripts.audit_training_plans [--all] from the project root.
This checks skill ranges only. See docs/training-audit.md for action prerequisites.
"""

import argparse
import math

from packages.servuo_data import _catalog

_REVISION = "d76bf4443cf76d081ddaf8f57c87ff33749256af"
_CIRCLES = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]
_IMBUING_UNRAVEL_WINDOWS = {
    "Unravel ≤200 weight (manual)": (0, 45),
    "Unravel >200–<480 weight (manual)": (45, 95),
    # This path is only available at 95 effective skill, although its
    # CheckSkill interval begins at 90.1.
    "Unravel ≥480 weight (manual)": (90.1, 120),
}


def _imbuing_chance(skill, weight):
    """Return Imbuing.GetSuccessChance for a human at a plain Soulforge."""
    curve = 1554.96118 * math.exp(53.81743328 / (weight + 230.0038452))
    points = math.floor(20 * skill + 10 * curve - 16648.57794 - 2400)
    return max(0, round(points / 1000, 3) * 100)


def _imbuing_window(name):
    """Return where TryImbueItem's CheckSkill can raise the skill.

    It rolls between 120 - 1.2 * chance and at least 120. Hit Dispel uses its
    easier 7% value (weight 14); the 50% value (weight 100) starts later.
    """
    if name == "Unravel or repeat last imbue":
        return 0, 45  # Unravel's check for items of at most 200 weight.
    if name == "Dagger or Butcher Knife · Hit Dispel":
        return _imbuing_gain_start(14), 120
    if name.startswith("Plate Jingasa "):
        # The trainer tunes each plate to at least a 65% success chance.
        return 120 - 1.2 * 65, 120
    raise ValueError(f"Unreviewed Imbuing plan row: {name}")


def _imbuing_gain_start(weight):
    """Return the first skill whose success chance allows a gain."""
    return next(
        tenth / 10
        for tenth in range(1200)
        if tenth / 10 >= 120 - 1.2 * min(100, _imbuing_chance(tenth / 10, weight))
    )


def _spell_window(skill, definition):
    """Combine CheckCast gates and gain checks for players using spellbooks."""
    name = definition["class"]
    if skill == "Resisting Spells":
        # SpellHelper.GetOffset checks resistance on these AOS stat curses.
        if name in {"ClumsySpell", "WeakenSpell", "CurseSpell"}:
            return 0, 120
        if name == "ManaVampireSpell":
            return 0, 0  # Only the pre-AOS branch calls CheckResisted.
    elif skill in {"Magery", "Mysticism"}:
        center = _CIRCLES.index(definition["circle"]) * 100 / 7
        return max(0, center - 20), center + 20
    else:
        required = definition["required_skill"]
        # LightningStrike.CheckGain switches to 0..cap with a 25% roll
        # from 87.5 on SA, continuous with SamuraiMove below 87.5.
        if name in {"LightningStrike", "MomentumStrike", "VampiricEmbraceSpell"}:
            return required, 120
        if skill == "Chivalry":
            return required, required + 50
        if skill == "Necromancy":
            return required, required + 40
        if skill in {"Bushido", "Ninjitsu", "Spellweaving"}:
            # CheckCast / Validate rejects attempts below RequiredSkill even
            # though the skill roll itself starts 12.5 points earlier.
            return required, required + 37.5
    raise ValueError(f"Review the ServUO gain path for {skill} / {name}")


def _span(low, high):
    return f"{low / 10:g}–{high / 10:g}" if low < high else "none"


def _gaps(start, end, low, high):
    """Return uncovered intervals in integer tenths, with exclusive upper ends."""
    if high <= start or low >= end or low >= high:
        return [_span(start, end)]
    gaps = []
    if start < low:
        gaps.append(_span(start, low))
    if high < end:
        gaps.append(_span(high, end))
    return gaps


def _rows(catalog):
    # Load the same registered trainers as the GUI, without a Stealth connection.
    from tests.trainer_support import _make_mock_window, _shared_stealth

    _shared_stealth()
    from packages.registry import SKILL_TRAINERS, training_plan, training_plan_minimum

    spells = {(r["skill"], r["name"]): r["servuo"] for r in catalog["spell_trainers"]}
    recipes = {
        (plan["skill"], r["trainer_label"]): (r["min_skill"], r["max_skill"])
        for plan in catalog["crafting_trainers"]
        for r in plan["recipes"]
    }
    # TreasureMap.Decode, AOS level 4, GetMinSkillLevel() == 91.
    recipes["Cartography", "Decode Treasure Map"] = (91 - 10, 91 + 30)
    window, _ = _make_mock_window()
    for skill, cls in SKILL_TRAINERS.items():
        plan = training_plan(skill)
        if not plan:
            continue
        trainer = cls(window)
        trainer._cap = plan[-1][0]
        manual_kind = getattr(cls, "_TRAINING_PLAN_KIND", None)
        start = round(training_plan_minimum(skill) * 10)
        for limit, name in plan:
            end = round(limit * 10)
            if end <= start:
                raise ValueError(f"Unreachable bracket for {skill} / {name}")
            if manual_kind == "manual_unravel":
                try:
                    low, high = _IMBUING_UNRAVEL_WINDOWS[name]
                except KeyError as exc:
                    raise ValueError(f"Unreviewed Imbuing plan row: {name}") from exc
            elif manual_kind == "imbuing_tiers":
                low, high = _imbuing_window(name)
            elif (skill, name) in recipes:
                low, high = recipes[skill, name]
            else:
                low, high = _spell_window(skill, spells[skill, name])
            if manual_kind is None:
                select = (
                    trainer._select_recipe
                    if (skill, name) in recipes
                    else trainer._select_spell
                )
                for value in range(start, end):
                    trainer._effective = value / 10
                    action = select()
                    if (action.name, action.max_skill) != (name, limit):
                        raise ValueError(f"Plan disagrees with {skill} at {value / 10}")
            # First representable tenth at or above each exact server bound.
            low, high = math.ceil(low * 10), math.ceil(high * 10)
            gaps = _gaps(start, end, low, high)
            yield skill, name, _span(start, end), _span(low, high), ", ".join(gaps)
            start = end


def main():
    """Print the audit as Markdown and return a nonzero status for coverage gaps."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="Include covered brackets")
    args = parser.parse_args()
    catalog = _catalog()
    if catalog["source"]["revision"] != _REVISION:
        parser.error("Review gain rules against the new ServUO revision first.")
    rows = list(_rows(catalog))
    issues = [row for row in rows if row[-1]]
    print("| Skill | Action | Trainer | ServUO | Outside range |")
    print("|---|---|---|---|---|")
    for row in rows if args.all else issues:
        print("| " + " | ".join(row) + " |")
    print(f"\n{len(issues)} of {len(rows)} brackets have a gap.")
    return int(bool(issues))


if __name__ == "__main__":
    raise SystemExit(main())
