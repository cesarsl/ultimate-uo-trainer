# Ultimate UO Trainer

[![Tests](https://github.com/cesarsl/ultimate-uo-trainer/actions/workflows/tests.yml/badge.svg)](https://github.com/cesarsl/ultimate-uo-trainer/actions/workflows/tests.yml)

Train all **58 Ultima Online skills** from a single Python desktop app for
Stealth Client. Choose a skill to see what you need, then follow your progress
with live skill values, session gain and gain per hour.

![Bowcraft/Fletching running at 81.8 skill with Crossbow highlighted and a session gain of 28.0](assets/img/bowcraft.png)

## Quick start

You'll need Python 3.8+, Tkinter (`sudo pacman -S tk` on Arch Linux) and
Stealth Client (`Stealth.exe` on Windows or `UOStealth` with `py_astealth` on Linux).

1. Clone or download the full repository. Keep `scripts/`, `gui/`, `packages/`, `logger/` and `assets/` together.
2. Set `Script Engine=Python` in `Stealth.ini` and connect to your character in Stealth.
3. In Stealth's **Scripts** tab, select [`scripts/uuot.py`](scripts/uuot.py) and click **Start New Script**.
4. Choose a skill and follow the **Setup** panel. If **Pick Target** appears, use it to select an item or mobile in-game.
5. Click **Start**. Use **Stop** to end the session before changing skills or containers.

Stealth remembers the script path if you set `LastScriptFullPath` under your
profile in `Profiles.ini`. The trainer remembers your last skill. Changing
skills clears your picked target. For Poisoning, pick the item to poison.
For Provocation, pick the first creature. The trainer selects a different
nearby mobile as the second target.

If you switch characters or shards, an active trainer stops at its next
identity check. When you next select a skill, use a picker or click **Start**,
the window refreshes your stats and clears the previous target. If **Start**
detects the switch, review your containers or pick a new target before clicking
**Start** again.

Crafting checks your character before each transfer and again before verifying
it. If you switch during a move, the server may already have accepted it.
Check both containers before restarting.

## Crafting

The trainer highlights the active recipe and switches as your real skill rises.
For example, Bowcraft/Fletching switches from Bow to Crossbow at 70.0.

| Control | What to select |
| --- | --- |
| **Pick Resources** | A container outside your backpack with materials and spare tools. |
| **Pick Output** | A container outside your backpack for finished items. **A trash barrel discards them.** |
| **Use Bank** | Your open bank box, for either role. Open it again before starting a new session. |

Container choices are shared across crafting skills and saved per character and
shard in `.uuot_state.json`. If a choice is unavailable, open the container and
click **Start** again, pick a replacement, or right-click the picker to clear it.
You can also focus the picker and press **Delete**.

- **Woodworking:** For Carpentry and Bowcraft/Fletching, equip an axe or keep one in your backpack to convert logs from the source into boards. Existing log stacks of the same type are protected.
- **Weight & capacity:** Refills target 60% of carrying capacity. At 80% weight or 100 backpack items (before UO's 125-item cap), or sooner if the next craft won't fit, the trainer deposits tracked products. If one craft still won't fit at 60%, it can refill for just that craft up to 75%. Logs can temporarily reach 80% before conversion to lighter boards.
- **Output tracking:** The trainer compares backpack contents before and after each craft. When recipes change, it checks for late products from the previous recipe through the first craft of the new one. Leave the backpack alone during a run so it can identify products made in that session.
- **At skill cap:** The trainer deposits all remaining products tracked during the run into the selected output container, regardless of weight. Stopping manually skips this final deposit.

## Spellcasting

The highlighted row shows which spell the trainer will cast. Magery starts
with Bless, switches to Greater Heal at 45.0 and meditates when mana runs low.

![Magery setup showing spellbook and reagent requirements and the five spell brackets from Bless to Polymorph](assets/img/magery.png)

## Supported skills

**Live-tested in-game (3/58):** Blacksmithy, Bowcraft/Fletching, Carpentry.
The other 55 skills are implemented and covered by unit tests, awaiting live testing.

- **Magic & Mysticism:** Magery, Chivalry, Necromancy, Bushido, Ninjitsu, Spellweaving, Mysticism, Resisting Spells, Meditation, Evaluating Intelligence, Spirit Speak, Focus
- **Combat & Healing:** Archery, Fencing, Mace Fighting, Parrying, Swordsmanship, Tactics, Throwing, Wrestling, Healing, Veterinary
- **Rogue & Utility:** Hiding, Stealth, Detecting Hidden, Lockpicking, Remove Trap, Snooping, Stealing, Poisoning, Tracking, Camping, Herding, Begging
- **Lore & Gathering:** Anatomy, Animal Lore, Animal Taming, Arms Lore, Forensic Evaluation, Item Identification, Taste Identification, Fishing, Lumberjacking, Mining
- **Bard:** Musicianship, Peacemaking, Discordance, Provocation
- **Crafting:** Alchemy, **Blacksmithy** (tested), **Bowcraft/Fletching** (tested), **Carpentry** (tested), Cartography, Cooking, Imbuing, Inscription, Tailoring, Tinkering

## Troubleshooting

If Stealth disconnects, the trainer ends the session. Reconnect, check your
character and containers, then click **Start** to begin a new session.

Check `logs/trainer.jsonl` for the latest session. If you see
`inventory.unconfirmed`, Stealth accepted a move but the trainer couldn't
verify it. Check both containers before restarting.

## Contributing

This is a side project I work on for fun. Contributions are welcome!
If you use my work, please cite this repository.

Run the same checks as CI from the repository root:

```bash
ruff check --ignore E402 gui packages logger scripts/uuot.py tests
python3 -m unittest discover -s tests -v
```

<details>
<summary>Developer reference: architecture, diagnostics and ServUO data</summary>

### Application layout

Stealth runs `scripts/uuot.py`. The launcher starts `gui/controller.py`, which
coordinates the window and the active trainer. `packages/registry.py` maps skill
names to trainers and loads skill metadata. `gui/selection.py` handles in-game
targeting and container choices, while `gui/controls.py` manages shared button
states. `gui/settings.py` persists preferences in `.uuot_state.json`.

`gui/model.py` owns the Tk window, event bindings and resizing. Edit
`gui/widgets.py` for panel layout, `gui/styles.py` for the palette and ttk theme,
and `gui/training_plan.py` for bracket display. Trainer threads use
`window.Element(key).Update(...)` to send changes through `gui/updates.py`;
only the Tk event loop updates widgets. Run `python3 -m unittest tests.test_gui`
to check these interactions without opening a window.

### Client operations and diagnostics

`packages/client/inventory.py` handles item searches, equipped tools, stack
snapshots and transfers. `packages/client/targeting.py` handles mobile searches.
`packages/client/character.py` supplies skill, health, mana and weight readings.
`packages/client/gumps.py` handles dialog waits, button clicks and localized text.
Use these helpers so each search and read of Stealth's last results stay together
when a background helper is running.

Launching `scripts/uuot.py` writes readable console messages and one JSON object
per line to `logs/trainer.jsonl`. Files rotate at 2 MiB, with three backups.
If the log directory isn't writable, the trainer uses the console alone.
Set `UUOT_LOG_LEVEL` in Stealth's environment before launch: `INFO` (default),
`DEBUG` (includes stack scans), `WARNING`, `ERROR` or `CRITICAL`.

Filter by `session` to follow one run. For a crafting shortage, check
`craft.shortage`, `craft.stock`, `craft.capacity` and `inventory.move`.
`fields.accepted` reports the result of Stealth's `MoveItem` call.
Crafting waits up to 1.5 seconds for the expected backpack quantity change
or, for tools, the new parent container. `inventory.verified` records that
observation. A deposit verifies removal from the backpack, including when using
a trash barrel. If a new item of the same type arrives during a deposit and
the count stays flat, `backpack_serial` verifies that the selected item left
and a new serial appeared. If you see `inventory.unconfirmed`, training has stopped without
resending the move. Check both containers before restarting.
`craft.logs_converted` records a verified decrease in logs and increase in boards.
For example, to follow Carpentry in a terminal with `jq` installed:

```bash
tail -F logs/trainer.jsonl | jq --unbuffered 'select(.skill == "Carpentry")'
```

### Working on spellcasting trainers

`packages/spellcasting/plans.py` defines the spell brackets, cooldowns and
health checks for all eight spellcasting skills. Each bracket lists the
exclusive skill limit, spell name and whether to target yourself. Mana costs
come from the ServUO catalog. `trainer.py` handles casting and meditation.

After editing the bracket lists, regenerate the trainer catalog and run
`python3 -m unittest tests.test_spellcasting`.

### Working on crafting trainers

`packages/crafting/plans.py` defines skill plans and tool lists. The ServUO
exporter reads the literal plan entries from this file. `packages/servuo_data.py`
loads the generated catalog into immutable `CraftRecipe` objects.

For debugging, start in `packages/crafting/trainer.py` for the crafting loop,
`gumps.py` for dialog messages, `resources.py` for refills and log conversion,
or `outputs.py` for product tracking. `materials.py` holds graphic IDs and
weight limits.

Run `python3 -m unittest tests.test_carpentry` for the mocked Carpentry tests
or `python3 -m unittest discover -s tests` for the full suite.

### ServUO trainer data and Cliloc extraction

The app loads `assets/metadata/servuo_trainer_catalog.json` at runtime for
ServUO skill names and IDs, spell mana costs, and crafting recipes. It contains
all 58 skill definitions, 37 selected spell definitions, nine crafting plans
with 49 selected recipes, 1,045 trainer-referenced item types, and 2,439
referenced Cliloc IDs. Craft plans take their skill ranges, gump buttons,
output graphics, material graphics, and tool graphics from ServUO. The app
keeps its spell training thresholds and targeting choices, which ServUO does
not define. The **Brackets / Spells** panel displays the loaded trainer plan.

The full `assets/metadata/servuo_crafting.json` contains 1,114 recipes across
11 craft systems. A small number of source recipes have dynamic outputs without
a static art ID and remain unresolved; every recipe selected for a trainer
plan has resolved output and material graphics. Both files are pinned to
ServUO commit `d76bf4443cf76d081ddaf8f57c87ff33749256af`. Localized text comes
from the game client. This revision has no Imbuing definition file, so the
Imbuing trainer retains its app-specific resource list.

To regenerate both exports from a local ServUO checkout:

```bash
python3 scripts/servuo_crafting_export.py /path/to/ServUO \
  --output assets/metadata/servuo_crafting.json --force
python3 scripts/servuo_trainer_export.py /path/to/ServUO \
  --output assets/metadata/servuo_trainer_catalog.json --force
```

To resolve those IDs through a connected Stealth client, run the extractor
from Stealth's Python environment. It won't prompt for an item or scan serials:

```bash
python3 scripts/cliloc_extractor.py \
  --cliloc-ids-json assets/metadata/servuo_trainer_catalog.json \
  --source 'shard / client build / locale' --output cliloc-capture.json
```

For an uncompressed local client `Cliloc.enu`, resolve the same IDs offline:

```bash
python3 scripts/cliloc_extractor.py --cliloc-file /path/to/Cliloc.enu \
  --cliloc-ids-json assets/metadata/servuo_trainer_catalog.json \
  --source 'client build / English' --output cliloc-capture.json
```

Both paths write a separate JSON file and leave the bundled metadata untouched.
The [pinned ServUO craft definitions](https://github.com/ServUO/ServUO/tree-d76bf4443cf76d081ddaf8f57c87ff33749256af/Scripts/Services/Craft)
are a source reference; shards can change recipes and localization.

</details>

## Changelog

### Unreleased

- Highlight the active spell or recipe in the compact training window.
- Remember crafting containers by character and shard, and recheck them on start.
- Verify inventory transfers and convert logs to boards for woodworking.
- Proactively refill ingots, lower refill target weight to 60%, and deposit remaining crafted items at skill cap.

### 1.0.0

- Add parchment `tkinter`/`ttk` GUI with skill flags, progress bar, and live `Gain / hr`
- Add `BaseSkillTrainer`, `TargetedMobileTrainer`, `TargetedItemTrainer`, `SpellCasterTrainer`, `CombatTrainer`, `GatheringTrainer`, and `CraftingTrainer`
- Support all 58 Ultima Online skills
