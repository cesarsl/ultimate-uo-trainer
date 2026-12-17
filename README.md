# Ultimate UO Trainer for Stealth Client

This is a side project that I do for fun. Feel free to collaborate or use my work, provided you cite it.

![Ultimate UO Trainer](assets/img/screenshot.png)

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

1. Connect to your shard and character in Stealth (`Stealth.exe` on Windows or `UOStealth` on Linux).
2. Ensure `Script Engine=Python` is set in `Stealth.ini`.
3. Point Stealth to `scripts/uuot.py`: either select it in the Scripts tab, symlink/copy it into Stealth's `Scripts/` directory, or set `LastScriptFullPath=/path/to/ultimate-uo-trainer/scripts/uuot.py` under your profile in Stealth's `Profiles.ini`.
4. Hit `Start New Script` (play button).
5. Select a skill in the Trainer window and click **Start**.

For crafting, choose a **Resource Container** (or use the bank-box shortcut) as
the source for materials and tools, and choose an **Output Container** (or its
bank-box shortcut) as the destination for products. Selecting a trash barrel
discards tracked products. Automatic deposits are limited to recognized
products tracked during the current run. Refills target 75% of carrying capacity.
If one craft's materials won't fit, the trainer tries to deposit tracked products
early. If the backpack reaches 80% weight and
the trainer has no tracked products to deposit, it stops so you can clear space
manually. Avoid moving items into or out of the backpack during a crafting run,
since the trainer tracks production by comparing inventory before and after
each craft.

## Application layout

Stealth runs `scripts/uuot.py`. The launcher starts `gui/controller.py`, which
coordinates the window and the active trainer. `packages/registry.py` maps skill
names to trainers and loads skill metadata. `gui/selection.py` handles in-game
targeting and container choices, while `gui/controls.py` manages shared button
states. `gui/settings.py` saves the last skill and crafting container choices in
`.uuot_state.json`. Targets are session-only.

Resource and output containers are shared across crafting skills for the same
character on the same shard. **Use Bank** remembers the bank shortcut, so open
your bank before starting. If a saved choice is unavailable, open the container
and press **Start** again, pick another container, or **right-click** the picker
(or focus it and press **Delete**) to forget that choice.

`gui/model.py` owns the Tk window, event bindings and resizing. Edit
`gui/widgets.py` for panel layout, `gui/styles.py` for the palette and ttk theme,
and `gui/training_plan.py` for bracket display. Trainer threads use
`window.Element(key).Update(...)` to send changes through `gui/updates.py`;
only the Tk event loop updates widgets. Run `python3 -m unittest tests.test_gui`
to check these interactions without opening a window.

## Client operations and diagnostics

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
a trash barrel. If you see `inventory.unconfirmed`, training has stopped without
resending the move. Check both containers before restarting.
Carpentry and Bowcraft/Fletching can refill from logs. Keep an axe equipped or
in your backpack for automatic conversion. Logs of a type already in your
backpack are left uncut to protect existing stacks.
`craft.logs_converted` records a verified decrease in logs and increase in boards.
For example, to follow Carpentry in a terminal with `jq` installed:

```bash
tail -F logs/trainer.jsonl | jq --unbuffered 'select(.skill == "Carpentry")'
```

## Working on spellcasting trainers

`packages/spellcasting/plans.py` defines the spell brackets, cooldowns and
health checks for all eight spellcasting skills. Each bracket lists the
exclusive skill limit, spell name and whether to target yourself. Mana costs
come from the ServUO catalog. `trainer.py` handles casting and meditation.

After editing the bracket lists, regenerate the trainer catalog and run
`python3 -m unittest tests.test_spellcasting`.

## Working on crafting trainers

`packages/crafting/plans.py` defines skill plans and tool lists. The ServUO
exporter reads the literal plan entries from this file. `packages/servuo_data.py`
loads the generated catalog into immutable `CraftRecipe` objects.

For debugging, start in `packages/crafting/trainer.py` for the crafting loop,
`gumps.py` for dialog messages, `resources.py` for refills and log conversion,
or `outputs.py` for product tracking. `materials.py` holds graphic IDs and
weight limits.

Run `python3 -m unittest tests.test_carpentry` for the mocked Carpentry tests
or `python3 -m unittest discover -s tests` for the full suite.

## ServUO Trainer Data and Cliloc Extraction

The app loads `assets/metadata/servuo_trainer_catalog.json` at runtime for
ServUO skill names and IDs, spell mana costs, and crafting recipes. It contains
all 58 skill definitions, 37 selected spell definitions, nine crafting plans
with 50 selected recipes, 1,045 trainer-referenced item types, and 2,439
referenced Cliloc IDs. Craft plans take their skill ranges, gump buttons,
output graphics, material graphics, and tool graphics from ServUO. The app
keeps its spell training thresholds and targeting choices, which ServUO does
not define. The older bracket notes were removed from `skills.json`; the
Instructions pane now displays the loaded trainer plan.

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

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## Changelog

### 1.0.0

- Add parchment `tkinter`/`ttk` GUI with skill flags, progress bar, and live `Gain / hr`
- Add `BaseSkillTrainer`, `TargetedMobileTrainer`, `TargetedItemTrainer`, `SpellCasterTrainer`, `CombatTrainer`, `GatheringTrainer`, and `CraftingTrainer`
- Support all 58 Ultima Online skills
