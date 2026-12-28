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

When a session starts, the trainer sets the trained skill to Up if it is Down or
Locked, and leaves it that way. If that fails, training does not start. The
skill panel shows the current **State**; a change you make during a session is
shown, not overridden.

For unattended sessions, set optional STR, DEX and INT limits in **Character
stats** before starting. The trainer moves each configured stat up
or down to its target, then locks it while training continues.

Stealth remembers the script path if you set `LastScriptFullPath` under your
profile in `Profiles.ini`. The trainer remembers your last skill. Changing
skills clears your picked target; right-click **Pick Target** (or focus it and
press **Delete**) to clear it manually. For Poisoning, pick the food or
infectious weapon to poison. Lockpicking and Remove Trap also accept a picked
box. For Provocation, pick the first creature. The trainer selects a different
nearby mobile as the second target.

If you switch characters or shards, an active trainer stops at its next
identity check. When you next select a skill, use a picker or click **Start**,
the window refreshes your stats and clears the previous target. If **Start**
detects the switch, review your containers or pick a new target before clicking
**Start** again.

Crafting checks your character before each transfer and again before verifying
it. If you switch during a move, the server may already have accepted it.
Check both containers before restarting.

## Lumberjacking

Start near the trees you want to work. The character walks by itself to the
nearest tree within **Walk radius** tiles (default 20, range 2-50) of where
training started, and waits when every tree there is depleted.

ServUO only chops with the axe in hand, so the trainer equips one from the
backpack, first moving whatever your hands hold into the backpack. If it cannot,
it warns, stops chopping and retries every minute, or continues as soon as you
equip an axe yourself.

At 80% weight, 100 backpack items or a full-pack message, it cuts logs into
boards, walks to the **Pick Output** container and deposits only the wood and
bonus drops (bark, fungi, switches, plants, amber) gained this session. The container must stand near the start (not a bank box or a bag
you carry). Coloured logs need 65 (oak), 80 (ash), 95 (yew) or 100 (heartwood,
bloodwood, frostwood) Carpentry or Lumberjacking to be cut; otherwise they are
deposited as logs. A manual Stop never walks, and deposits only if the
container is already within 2 tiles. When a tool breaks and you carry no other,
the trainer takes a spare from the output container.

## Mining

Walking, waiting, **Pick Output** and Stop work as in Lumberjacking. Start on
foot near rock or inside a cave, with a pickaxe or shovel; mining is impossible
while mounted. Each 8x8 area runs dry and is retried 20 minutes after the first
ore taken from it, at least 2 minutes after it empties.

When the backpack fills up, ore is smelted at the closest reachable forge within
the walk radius, then the ingots, remaining ore and bonus drops gained this
session are deposited. Each failed attempt burns half the pile. Iron is smelted
from 30 Mining (a 10% chance, rising 2% per point) because the attempts can raise
the skill. Coloured ore waits for a 50% chance: 65 dull copper, 70 shadow iron,
75 copper, 80 bronze, 85 gold, 90 agapite, 95 verite and 99 valorite. Below that, or without a forge, it is deposited as ore. With a forge
you can leave **Pick Output** empty until the ingots themselves fill the pack.

## Fishing

Walking, waiting, **Pick Output** and Stop work as in Lumberjacking. Start on
foot near water with a fishing pole; the trainer casts from up to 4 tiles away.
On the first cast it reads the map for a few seconds to find the water ServUO
lets you see past walls, railings and slopes, and where to stand for it.
Each cast takes about 8 seconds, and the trainer stays at one 8x8 area until it is
empty. ServUO refills it 10 to 20 minutes after the first catch, so the trainer
tries again from 10 minutes. With fewer than about four areas in reach it has to
wait in between; a larger walk radius helps.

ServUO only raises Fishing in the right water, so the trainer picks it by skill:

- **Below 75:** shallow water, such as shores and rivers.
- **From 75:** deep water, only in Felucca, Trammel and Tokuno. Little of it can
  be reached from land, so start on a dock or a coast that drops off quickly.

Keep a dagger, cleaver, skinning knife or butcher knife in the backpack to save
weight. When the backpack fills up, the trainer carves the fish caught in this
session into raw steaks (a 10-stone fish becomes 0.4 stone) and only walks to the
container once carving no longer makes enough room. Big fish trophies, rare fish
and magic fish stay whole. Without a blade, all fish are unloaded whole.

When no water in reach and in view can raise the skill, it unloads and stops with an
explanation. At high skill a cast can bring up a sea serpent. The trainer logs a
warning but does not fight or flee, so stay close. Nets, maps and bottles are on
the serpent; chests land at your feet and are left there.

## Crafting

The trainer highlights the active recipe and switches as your real skill rises.
For example, Bowcraft/Fletching switches from Bow to Crossbow at 70.0.

| Control | What to select |
| --- | --- |
| **Pick Resources** | A container outside your backpack with materials and spare tools. |
| **Pick Output** | A container outside your backpack for finished items. **A trash barrel discards them.** |
| **Use Bank** | Your open bank box, for either role. Open it again before starting a new session. |

Container choices are shared across crafting skills (**Pick Output** is also
shared by Lumberjacking, Mining and Fishing) and saved per character and shard
in `.uuot_state.json`. If a choice is unavailable, open the container and
click **Start** again, pick a replacement, or right-click the picker to clear it.
You can also focus the picker and press **Delete**.

- **Inscription** needs a spellbook with the planned spells in your backpack, a scribe’s pen, blank scrolls and reagents. Stock blood moss, nightshade, black pearl, mandrake root, sulfurous ash and spiders’ silk through 100. Add garlic and ginseng for Resurrection at 110.7. The trainer uses Meditation when mana is low and waits for full mana before resuming crafting or refilling supplies. It stops if maximum mana is too low or a required supply runs out.
- **Cartography** crafts maps through World Maps (below 99.5), then decodes fresh internal level 4 treasure maps to the character’s skill cap. Select a resource container with fresh maps and an output container for decoded maps.
- **Tailoring** accepts cloth or uncut cloth and leather or hides directly from the resource container. Hides weigh five times as much as leather. Keep rare or dyed supplies separate because the trainer selects by graphic. The trainer automatically cuts newly crafted items when scissors are in your backpack. Recovered cloth and leather stay there for reuse. Without scissors, finished items go to the selected output container as usual. An unverified cut stops training.
- **Woodworking:** For Carpentry and Bowcraft/Fletching, equip an axe or keep one in your backpack to convert logs from the source into boards. Existing log stacks of the same type are protected.
- **Weight & capacity:** With an output container selected, the trainer deposits tracked products before sizing each refill. Refills target 60% of carrying capacity. At 80% weight or 100 backpack items (before UO's 125-item cap), or sooner if the next craft won't fit, the trainer deposits tracked products. If one craft still won't fit at 60%, the trainer takes a batch of materials for as many crafts as fit up to 75%. Logs can temporarily reach 80% before conversion to lighter boards.
- **Single supplies:** Tools, daggers, prepared plates and treasure maps are used from the backpack first, then fetched one at a time from the resource container. If nothing is visible there, the trainer opens the container once and looks again. It doesn't fetch at 80% weight or 100 backpack items.
- **Output tracking:** The trainer compares backpack contents before and after each craft. When recipes change, it checks for late products from the previous recipe through the first craft of the new one. Leave the backpack alone during a run so it can identify products made in that session.
- **At skill cap, manual Stop or automatic crafting stops:** The trainer deposits remaining products tracked during the run into the selected output container, regardless of weight (skipping deposits after an unconfirmed transfer or unavailable container). If no output container is selected, the products stay in the backpack. Imbuing's current item goes to the output container, or to the resource container when no output is selected, at cap or on manual Stop.

To empty a bank box, open it and run [`scripts/empty_bank.py`](scripts/empty_bank.py)
from Stealth's **Scripts** tab. Target the trash container when prompted, review
the preview, then target the same container again to confirm. It moves all bank
contents, including items inside bags, so use a trash container only when you
intend to discard everything.

To stock Imbuing, run [`scripts/prepare_imbuing.py`](scripts/prepare_imbuing.py)
from Stealth's **Scripts** tab while logged in as a GM, and target your resource
container. Each run adds 100 plain Daggers, 2,000 Enchanted Essences and 2,000
Citrines to it, and puts an empty Bag and one Dagger in your backpack. The
Essences and Citrines support the legacy below-23.4 routine.

For the 23.4–80 dagger tier, run
[`scripts/restock_imbuing.py`](scripts/restock_imbuing.py) separately from the
trainer. It adds 2,000 each of Magical Residue, Citrine, Amber, Slith Tongue,
Reflective Wolf Eye and Chaga Mushroom to the targeted resource container.
Check the GM journal
for command errors.

For the 80–110 tier, run
[`scripts/prepare_jingasas.py`](scripts/prepare_jingasas.py) as a GM and target
your resource container. It adds 50 Heavy Plate Jingasas with a +15 physical
bonus, 5,000 Magical Residue, 10,000 Citrines and 2,000 Reflective Wolf Eyes.
For 110–120, set `FULL_RESISTS = 2` in the script first, which also gives each
plate a +15 fire bonus. Check the GM journal for command errors.

| Effective skill | Item | Property |
|---|---|---|
| 23.4–80 | Clean Dagger or Butcher Knife | Hit Dispel |
| 80–110 | Plate Jingasa with +15 physical | Reflect Physical Damage |
| 110–120 | Plate Jingasa with +15 physical and +15 fire | Reflect Physical Damage |

ServUO's gain check depends on the success chance, which falls as an item
carries more property weight. A clean dagger becomes too easy at high skill, so
the plates start with one or two full properties.

For Hit Dispel, the trainer takes a dagger that was never imbued, from the
backpack first and then from the resource container. It reads the attached value
from the dagger tooltip and alternates between 7% and a high value: 8% below
61.6, where a 50% imbue cannot give gains, and 50% from there. After a failure it
retries the same value; after success it switches to the other one. An imbue
costs 1 Magical Residue and 1 Amber at the low values, and 5 Magical Residue,
10 Amber and 10 Slith Tongues at 50%.

For each plate, the trainer adjusts the value until the gump reports a 65–80%
chance, then repeats it. Each skill point adds 2 percentage points to that chance,
so the trainer picks a harder value once it passes 80%. On a plate that already
has the property, the gump shows a lower chance than the server rolls; the
trainer corrects for that. If no prepared plate is available, it trains on daggers
and looks for plates again after each finished dagger. The gump's Times Imbued
count limits every item to 20 successful imbues.

Select the container with
**Pick Resources** or **Use Bank**, stand at a Soulforge, and start Imbuing. The
trainer selects the tier property from the live gump.
Items go to the selected output container, or the resource container when no
output is selected, after 20 imbues, when the tier changes, at skill cap and on
manual Stop. To clear out imbued daggers left in the backpack, run
[`scripts/move_imbued_daggers.py`](scripts/move_imbued_daggers.py) and target a
container.

To inspect the live Imbuing menu before changing its automation, open a gump
page and run [`scripts/inspect_imbuing_gump.py`](scripts/inspect_imbuing_gump.py).
Repeat after navigating to the property and intensity page; the script only
reads gump text and button return values.

A human with 0.0 base Imbuing has 20.0 effective skill from Jack of All Trades;
the trainer uses that effective value.

- **Imbue:** the trainer switches to another fresh tier item after 20 successful
  imbues and stops when none are left.
- **Unravel:** below 45 effective skill, the trainer moves up to 20 safe daggers
  into the empty bag and unravels them together, with one check per dagger. It
  starts once five supplies are available; daggers already in the bag are
  processed even when fewer remain. The trainer repeats until the bag is empty.
  It uses its own spent daggers, plus imbued or exceptional daggers in the
  resource container whose only magic is Damage Increase. Loose backpack
  daggers from earlier sessions count only if imbued with 1%. These daggers
  cannot raise skill from 45 up, so the trainer then leaves them alone, even
  those already in the bag. Used items go to the output or resource container.
  **Unraveled daggers are destroyed.** Ordinary crafted daggers have no magic to
  unravel, but work for imbuing. Daggers with any other property are left alone.

## Spellcasting

The highlighted row follows **effective skill**, including equipment and
ServUO racial bonuses. The trainer uses base skill for gains, estimates and
completion. This applies to crafting too. Remove skill bonuses if they put
you above the last supported bracket before your base skill reaches cap.

Magery opens with Reactive Armor below 10, switches to Bless at 10 and
Greater Heal at 45, then uses higher circles through 120. A human's 20-point
racial floor skips the first bracket. The trainer meditates when mana runs low.
Where the spell or move needs your weapon in hand, it waits for passive mana
regeneration, because active Meditation can move the weapon to your backpack.

**Check Setup before starting.** Several spells deal area damage. Noble
Sacrifice can leave you at 1 HP. Bushido and Ninjitsu require combat in their
later brackets. Spellweaving from 85 requires **Pick Target** on your current
NPC opponent. The trainer never searches for a Word of Death target.
See the [spell plan table](docs/training-audit.md#spell-plans) for cooldowns,
equipment, skill limits and steps that need your participation.

## Attempts that cannot gain

For most non-crafting skills the trainer reads the server's reply after each
attempt. If the reply says a target cannot give gains, it tries another one and
returns to the refused target later. It never replaces a target you picked: the
status line shows the problem and training keeps retrying.

It also waits, and says why, when an attempt would be wasted:

- Weapon skills need a held weapon that uses that skill. Parrying needs a
  shield, or a melee weapon with enough Bushido.
- Stealing needs both hands free and an item of suitable weight in a pack your
  client has already seen.
- Poisoning needs a potion that can gain at your skill. It only picks infectious
  weapons by itself; use **Pick Target** for food.
- Healing waits at full health. Meditation waits at full mana.
- Forensic Evaluation needs a corpse from 30 to 36 skill, then also accepts
  creatures and players.

## Supported skills

**Live-tested in-game (57/58):** every skill except Throwing gained at least once in a
live ServUO session. Throwing is implemented, but ServUO only lets Gargoyles gain
it, so it still needs a test with a Gargoyle character.

- **Magic & Mysticism:** **Magery** (tested), **Chivalry** (tested), **Necromancy** (tested), **Bushido** (tested), **Ninjitsu** (tested), **Spellweaving** (tested), **Mysticism** (tested), **Resisting Spells** (tested), **Meditation** (tested), **Evaluating Intelligence** (tested), **Spirit Speak** (tested), **Focus** (tested)
- **Combat & Healing:** **Archery** (tested), **Fencing** (tested), **Mace Fighting** (tested), **Parrying** (tested), **Swordsmanship** (tested), **Tactics** (tested), Throwing, **Wrestling** (tested), **Healing** (tested), **Veterinary** (tested)
- **Rogue & Utility:** **Hiding** (tested), **Stealth** (tested), **Detecting Hidden** (tested), **Lockpicking** (tested), **Remove Trap** (tested), **Snooping** (tested), **Stealing** (tested), **Poisoning** (tested), **Tracking** (tested), **Camping** (tested), **Herding** (tested), **Begging** (tested)
- **Lore & Gathering:** **Anatomy** (tested), **Animal Lore** (tested), **Animal Taming** (tested), **Arms Lore** (tested), **Forensic Evaluation** (tested), **Item Identification** (tested), **Taste Identification** (tested), **Fishing** (tested), **Lumberjacking** (tested), **Mining** (tested)
- **Bard:** **Musicianship** (tested), **Peacemaking** (tested), **Discordance** (tested), **Provocation** (tested)
- **Crafting:** **Alchemy** (tested), **Blacksmithy** (tested), **Bowcraft/Fletching** (tested), **Carpentry** (tested), **Cartography** (tested), **Cooking** (tested), **Imbuing** (tested), **Inscription** (tested), **Tailoring** (tested), **Tinkering** (tested)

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
ruff check
python3 -m scripts.audit_training_plans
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

The dashboard shows real skill and cap beside the progress bar. A separate
current value appears when modifiers change your effective skill. The
training plan highlights the active bracket and scrolls to it when it changes.
Skills without a plan or crafting statistics hide those panels.

**Estimated gain per hour** shows the current pace after one minute.
It halves the weight of older observations every three minutes and includes
time without gains. Logs retain both the estimate (`recent_gain_per_hour`)
and the session average (`gain_per_hour`). **Estimated time to cap** uses
the same recent pace and rounds up to whole minutes. It stays blank (—)
until a positive estimate is available and during a ten-minute gain stall.
Recipe changes and slower gains near cap can change the estimate.

The **Crafting session** panel shows total attempts and,
after one minute, attempts per hour including time spent refilling and
recovering mana. Success percentage uses confirmed successes and failures
only. Material units used adds all observed input decreases across recipes,
before recycling. The log breaks these totals down by item graphic.

Filter by `session` to follow one run. At the first skill check each minute,
`session.progress` records real skill, gain per hour and time since the last
gain. After ten minutes without a real gain below cap, the status bar shows
a warning and the log records `session.stalled` once. Training continues.
A gain clears the warning and resets the timer.

Crafting stops before the next attempt if any of these conditions apply.

- Five consecutive requests were blocked, for example by a full backpack.
- Five minutes passed without a craft result, material consumption or skill
  gain. This includes time spent waiting for mana or a menu. For Make Last
  without a known recipe, accepted requests also count as activity.
- The ten-minute skill warning is active and at least 30 crafts have failed
  since the last success or skill gain.

Check the status bar or the `craft.stopped` log entry before restarting.
A lost connection records `session.disconnected` and ends training.
Each `session.end` includes a `stop_reason` such as `manual`, `window_closed`,
`skill_cap`, `character_changed`, `disconnected` or `crafting`. Read
`stop_detail` for the specific status message.

Pressing Stop prevents new actions immediately. For a pending craft, the
worker allows up to 1.6 seconds from the click for the result, then checks
feedback and inventory on the same character and shard. It then deposits
confirmed, tracked products to the selected output container. If there is no
output target, or a transfer cannot be verified, the remaining products stay
in the backpack and the status bar reports that. Closing the window skips this
final check and deposit. Reaching cap still finishes the normal recycling and
deposit steps.

For Lumberjacking, Mining and Fishing, progress and `session.end` add
`gather_attempts`, split into `gather_successes`, `gather_failures` (skill
check), `gather_empty` (nothing left), `gather_refused` (the server rejected the
target or discarded the haul) and `gather_unconfirmed` (no result seen).
`gathered_items` holds the units that reached the backpack by graphic, before
cutting, smelting or carving. It leaves out drops placed on the ground, and a
progress record can lag one haul behind the success count.

For crafting, progress and `session.end` include the latest recipe and totals.
Each accepted recipe or Make Last click counts as one attempt. A success
message or a new product can confirm a craft. Explicit failures, blocked
attempts (missing materials or full backpack) and unconfirmed attempts
have separate counts. `materials_consumed` tracks observed decreases in
recipe inputs and `products_deposited` counts verified transfers. Both use
item graphics in hexadecimal and count units. Moving items manually can
skew the totals. Stopping before an inventory update can leave it uncounted.
The trainer checks the crafting menu and new journal lines again after the
cooldown if the first check missed the result. It leaves the journal intact.

Set STR, DEX and INT limits in **Character stats**. Values are
saved per character, and `0` leaves that stat unchanged. When training
starts, configured stats below target are set to rise and those above it are set
to fall. Each is locked at its target while the other stats continue. ServUO only
lowers a stat when another one gains while total stats are at the cap, so use a
skill that raises the stat you want. Remove stat buffs and stat-boosting items
before starting, because targets are compared with the displayed values.
If Stealth cannot apply a requested stat state, the trainer stops before its
next skill action.

For a crafting shortage, check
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

`packages/spellcasting/plans.py` defines spell brackets, minimums, cooldowns
and health checks for all eight spellcasting skills. Each bracket lists the
exclusive skill limit, spell name and whether to target yourself. Mana and
tithing costs come from the ServUO catalog. `trainer.py` handles casting,
targeting and meditation. `requirements.py` checks equipment, combat and server
feedback.

After editing the bracket lists, regenerate the trainer catalog and run
`python3 -m unittest tests.test_spellcasting tests.test_training_audit`.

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
all 58 skill definitions, 36 selected spell definitions, nine crafting plans
with 49 selected recipes, 1,067 trainer-referenced item types, and 2,464
referenced Cliloc IDs. Cartography adds a separate treasure map decoding step.
Craft plans take their skill ranges, gump buttons,
output graphics, material graphics, and tool graphics from ServUO. The app
keeps its spell training thresholds and targeting choices, which ServUO does
not define. The **Training plan** panel displays the loaded trainer plan.

Run `python3 -m scripts.audit_training_plans --all` to compare the active
brackets with ServUO's skill gain ranges. The [training audit](docs/training-audit.md)
lists the verified ranges and actions that need equipment, targeting or combat.
For unobtrusive live testing using simultaneous `GM` and `Char` Stealth
sessions without switching workspaces, see [live testing](docs/live-testing.md).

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
- Add `BaseSkillTrainer`, `TargetedMobileTrainer`, `TargetedItemTrainer`, `SpellCasterTrainer`, `CombatTrainer`, `WalkingGatherer`, and `CraftingTrainer`
- Support all 58 Ultima Online skills
