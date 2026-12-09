# Ultimate UO Trainer for Stealth Client

This is a side project that I do for fun. Feel free to collaborate or use my work, provided you cite it.

## Requirements

- Python 3.8+
- `tkinter` (standard library; on Arch Linux: `sudo pacman -S tk`)
- Stealth Client (Windows `Stealth.exe` or Linux `UOStealth` with `py_astealth`)

## Supported Skills (58 / 58)

- **Magic & Mysticism:** Magery, Chivalry, Necromancy, Bushido, Ninjitsu, Spellweaving, Mysticism, Resisting Spells, Meditation, Evaluating Intelligence, Spirit Speak, Focus
- **Combat & Healing:** Archery, Fencing, Mace Fighting, Parrying, Swordsmanship, Tactics, Throwing, Wrestling, Healing, Veterinary
- **Rogue & Utility:** Hiding, Stealth, Detecting Hidden, Lockpicking, Remove Trap, Snooping, Stealing, Poisoning, Tracking, Camping, Herding, Begging
- **Lore & Gathering:** Anatomy, Animal Lore, Animal Taming, Arms Lore, Forensic Evaluation, Item Identification, Taste Identification, Fishing, Lumberjacking, Mining
- **Bard:** Musicianship, Peacemaking, Discordance, Provocation
- **Crafting:** Alchemy, Blacksmithy, Bowcraft/Fletching, Carpentry, Cartography, Cooking, Imbuing, Inscription, Tailoring, Tinkering

Spellcasting and crafting trainers automatically switch spells/recipes by skill bracket and show the brackets in the **Instructions** pane.

## How To

1. Connect to your shard and character in Stealth.
2. On Linux (`UOStealth`), ensure `Script Engine=Python` is set in `Stealth.ini` and load `scripts/uuot.py`.
3. Hit `Start New Script` (play button).
4. Select a skill in the Trainer window and click **Start**.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Changelog

### 1.0.0

- Add parchment `tkinter`/`ttk` GUI with skill flags, progress bar, and live `Gain / hr`
- Add `BaseSkillTrainer`, `TargetedMobileTrainer`, `TargetedItemTrainer`, `SpellCasterTrainer`, `CombatTrainer`, `GatheringTrainer`, and `CraftingTrainer`
- Support all 58 Ultima Online skills
