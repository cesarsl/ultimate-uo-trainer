# Developer reference

Architecture, diagnostics and ServUO data. To run the CI checks, see
[Contributing](../README.md#contributing).

## Application layout

Stealth runs `scripts/uuot.py`. The launcher starts `gui/controller.py`, which
coordinates the window and the active trainer. `packages/registry.py` maps skill
names to trainers and loads skill metadata. `gui/selection.py` handles in-game
targeting and container choices, while `gui/controls.py` manages shared button
states. The controller passes the user's choices to a trainer or queue as one
`RunOptions` (`packages/base/options.py`); each trainer's `configure()` takes the
options it uses. `packages/queue.py` runs both: a single skill is a queue of one
step (`SingleSkill`). Every run has one worker thread in the controller, and only
that thread unlocks the window at the end. `gui/settings.py` persists preferences
in `.uuot_state.json`.

`gui/model.py` owns the Tk window, event bindings and resizing. Edit
`gui/widgets.py` for panel layout, `gui/styles.py` for the palette and ttk theme,
and `gui/training_plan.py` for bracket display. Nothing in `packages/` knows about
the window: trainers, queues and the reconnector send the events in
`packages/events.py` to an `emit` callable, and `gui/run_events.py` formats each
one for its widgets. Those updates go through `gui/updates.py`, and only the Tk
event loop changes widgets. Run `python3 -m unittest tests.test_gui`
to check these interactions without opening a window.

`gui/sell.py` is the Sell window. It lists items on its own thread, but
`packages/selling.py` sells them as a run of the main window, on the same worker
as skills and queues. A resumed sale first counts any batch the drop interrupted,
from the items and gold in the backpack before it was sent, and remembers how many
units the backpack held before it borrowed from the container.

Stealth's `AutoSell` matches type and hue, never a serial, so one item worth
keeping blocks its whole group. Each batch stays under 100 stacks because ServUO
silently drops larger sales. `ClearShopList()` does not remove sell rules; only a
zero quantity does, so every batch ends with one. A sale counts only when the
items leave the backpack and gold arrives.

`gui/tidy.py` is the Tidy window. It lists the backpack on its own thread, but
`packages/tidying.py` moves the items as a run of the main window, like a sale. A
resumed run moves only the items without a result yet. Categories come from item
graphics, then tooltip lines, then the tile's wearable flag.

A merged stack loses its serial, so a move also counts when the destination's
quantity rises. ServUO trash containers share ordinary chest
and barrel graphics; their tooltip reports a weight limit of 0, so `destination()`
refuses those. Only soft bags are opened automatically, because boxes can be
trapped.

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
Each `session.end` record is also saved to its own file in `logs/sessions`,
whatever the log level, and the history window reads only those files. Every
launch imports sessions that are in the logs but not in that folder.
The record includes the character's name and its ID, which is the shard name and
serial. The history window filters by ID, so renaming a character keeps its history.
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
A lost connection records `session.disconnected` and ends that session. With
**Resume after a disconnect** on, `packages/resume.py` then waits for the same
character and checks what the skill needs, and the runner in `packages/queue.py`
starts a fresh trainer. The log records `resume.ready` or `resume.refused` with
the reason. Any item move without a confirmed result in the dropped session
prevents resuming.
Each `session.end` includes a `stop_reason` such as `manual`, `window_closed`,
`skill_cap`, `character_changed`, `disconnected`, `low_hp`, `danger` or `crafting`. Read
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

## Working on spellcasting trainers

`packages/spellcasting/plans.py` defines spell brackets, minimums, cooldowns
and health checks for all eight spellcasting skills. Each bracket lists the
exclusive skill limit, spell name and whether to target yourself. Mana and
tithing costs come from the ServUO catalog. `trainer.py` handles casting,
targeting and meditation. `requirements.py` checks equipment, combat and server
feedback.

After editing the bracket lists, regenerate the trainer catalog and run
`python3 -m unittest tests.test_spellcasting tests.test_training_audit`.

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

## ServUO trainer data and Cliloc extraction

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
brackets with ServUO's skill gain ranges. The [training audit](training-audit.md)
lists the verified ranges and actions that need equipment, targeting or combat.
For unobtrusive live testing using simultaneous `GM` and `Char` Stealth
sessions without switching workspaces, see [live testing](live-testing.md).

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
`assets/metadata/cliloc.json` holds only the game text the project uses: the IDs
and property names listed in `cliloc.py`, common item properties and the names of
the trained recipes. `packages/items.py` skips tooltip lines that are not in it.
After adding an ID or a recipe, add its text there too.
The [pinned ServUO craft definitions](https://github.com/ServUO/ServUO/tree/d76bf4443cf76d081ddaf8f57c87ff33749256af/Scripts/Services/Craft)
are a source reference; shards can change recipes and localization.
