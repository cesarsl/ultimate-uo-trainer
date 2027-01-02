# Ultimate UO Trainer

[![Tests](https://github.com/cesarsl/ultimate-uo-trainer/actions/workflows/tests.yml/badge.svg)](https://github.com/cesarsl/ultimate-uo-trainer/actions/workflows/tests.yml)

Train all **58 Ultima Online skills** from a single Python desktop app for
Stealth Client. Choose a skill to see what you need, click **Start** and follow
your progress live.

![Alchemy training at 56.1 skill, with the Agility recipe highlighted, a session gain of 6.1 and 34 minutes left to cap](assets/img/training.png)

- **Follows your skill:** the training plan switches spells and recipes as you improve.
- **Shows your pace:** see session gain, estimated gain per hour and time to cap.
- **Handles supplies:** crafting skills refill materials and store finished items.
- **Gathers by itself:** Lumberjacking, Mining and Fishing walk, work and unload.
- **Sells what you make:** pick plain items and sell them to a nearby vendor.
- **Tidies your backpack:** sort loose items into bags or a chest by category.
- **Runs unattended:** queue several skills and set limits for STR, DEX and INT.

## Quick start

You'll need Python 3.8+, Tkinter (`sudo pacman -S tk` on Arch Linux) and
Stealth Client (`Stealth.exe` on Windows or `UOStealth` with `py_astealth` on Linux).

1. Clone or download the full repository. Keep `scripts/`, `gui/`, `packages/`, `logger/` and `assets/` together.
2. Set `Script Engine=Python` in `Stealth.ini` and connect to your character in Stealth.
3. In Stealth's **Scripts** tab, select [`scripts/uuot.py`](scripts/uuot.py) and click **Start New Script**.
4. Choose a skill and follow the **Setup** panel. If **Pick Target** appears, use it to select an item or mobile in-game.
5. Click **Start**. Use **Stop** to end the session before changing skills or containers.

The trainer remembers your last skill. Stealth also remembers the script path
if you set `LastScriptFullPath` under your profile in `Profiles.ini`.

## Using the trainer

### Skill queue

Click **Queue** to train several skills in a row. Give each one a target, or leave
it blank to train to the skill cap. Skills already at their target are skipped.
The queue uses your saved containers, stat limits, walk radius and health limit,
but not a picked target. Your last queue is saved per character when you run it.

By default, the queue ends if a skill stops before reaching its target or cap.
Tick **Skip a failed skill and continue** to move on instead. It still ends if you
click **Stop**, disconnect without [resuming](#resume-after-a-disconnect),
switch characters, die, or stop on low health or danger.

The status bar shows the current step while the queue runs, then how many skills
were completed, already at target, failed or not finished.

![Skill Queue window with Hiding to 80, Stealth to 100, Bowcraft/Fletching to 70 and Magery to cap, and the option to skip a failed skill](assets/img/queue.png)

### Resume after a disconnect

Tick **Resume after a disconnect** in the **Setup** panel to continue a skill,
queue, sale or Tidy run once Stealth is back online. The choice is off by default
and saved per character. The trainer does not log in for you, so turn on
auto-reconnect in Stealth.

After a drop, the trainer waits up to 10 minutes, checks your character, containers
and picked target, then starts the skill again. It stops instead if:

- a different character logs in, or a container or picked target is missing;
- your container is in the bank, because the bank must be opened again;
- the vendor you were selling to is more than 8 tiles away;
- an item move was not confirmed, so that nothing is moved twice;
- it has already resumed 10 times in this run.

Items crafted before the drop but not yet stored stay in your backpack. Each
restart appears as its own session in the history.

### Safety stop while gathering

Fishing, Mining and Lumberjacking stop, alert you and try to run from the attacker
when your health drops below **Stop below health (%)**, or as soon as a sea serpent
surfaces. The limit is 50% by default and saved per character. Set it to 0 to turn
off both.

The trainer does not fight or heal. It runs for up to 30 seconds from hostile
creatures and players in view. If it sees none or finds no way out, the character
stays where it is. The status bar says what happened. It does not resume after this.

### Alerts

The trainer plays the system alert sound when a session, queue, sale or Tidy run ends
on its own, or when a skill has not gained for 10 minutes. If you are in another
window, its title also shows what happened until you return, and on Windows its taskbar
button flashes. Clicking **Stop** does not trigger an alert.

### Session history

Click **History** to see the gain, rate, duration and stop reason of every finished session,
with a chart of your total gain. Filter by skill or character, and click **Export CSV** to
save the sessions shown. Sessions from before 1.3.0 have no character recorded.
They are kept permanently in `logs/sessions`. Sessions still in your older logs are added at launch.

![Session History window with skill and character filters, a chart of total gain and example sessions](assets/img/history.png)

### Selling items

Stand within 8 tiles of a vendor, stop training and click **Sell**. The window
lists your backpack and your **Pick Output** container, grouped by item and hue.
Tick the rows to sell, choose the vendor and click **Sell**. **Stop** ends the
sale before the next step and returns unsold items to the container. If Stealth
disconnects for good partway, check your backpack for items from the container.

![Sell Items window with daggers and leather gloves ticked, and rows kept for blessed, magic and in-use items](assets/img/sell.png)

- **A ticked row sells in full**, including items inside bags in your backpack.
- **Only plain items can be ticked.** If any item in a row is blessed, insured,
  magic, renamed or a tool in use, the whole row is kept.
- **Stealth's own sell rules also run.** The trainer can't see AutoSell rules
  you set elsewhere, so clear them first. Selling an item here also removes your
  rule for that item and hue.
- **Gold has weight.** If your backpack gets too heavy, bank the gold and sell the rest.

### Tidying the backpack

Stop training and click **Tidy**. The window sorts your backpack into tools,
books, reagents and potions, materials, food, clothes and weapons, and
everything else. For each category, choose a bag in your backpack or use
**Pick in game…** to click a chest within 2 tiles. Untick anything that should
stay, then click **Tidy**. Your choices are saved for each character.

![Tidy Backpack window with tools going to a bag, materials to a chest, and a blessed spellbook staying put](assets/img/tidy.png)

- **Every category starts as Leave**, so nothing moves until you choose where.
- **Some things never move:** worn items, gold, containers, and blessed, insured
  or quest items.
- **Bags don't free weight or item slots.** Only a chest or your bank box does.
  To list the bank box, open it in the game, then click **Refresh**.
- **It can resume after a disconnect** if you turned on
  [that option](#resume-after-a-disconnect), but not into your bank box.
- **Trainers can't use items in a chest** unless you pick that chest for training.
- **Containers that look like trash are refused.** Every move is checked, and the
  run stops if an item doesn't arrive or return to your backpack.

### Targets

Changing skills clears your picked target. To clear it yourself, right-click
**Pick Target**, or focus it and press **Delete**.

- **Poisoning:** pick the food or infectious weapon to poison.
- **Lockpicking and Remove Trap:** you can pick a box.
- **Provocation:** pick the first creature. The trainer selects a different nearby
  mobile as the second target.

### Skill and stat locks

When a session starts, the trainer sets the trained skill to Up if it is Down or
Locked, and leaves it that way. If that fails, training does not start. The
skill panel shows the current **State**; a change you make during a session is
shown, not overridden.

For unattended sessions, set optional STR, DEX and INT limits in **Character
stats** before starting. The trainer moves each configured stat up
or down to its target, then locks it while training continues.

### Switching characters

If you switch characters or shards, an active trainer stops at its next
identity check. When you next select a skill, use a picker or click **Start**,
the window refreshes your stats and clears the previous target. If **Start**
detects the switch, review your containers or pick a new target before clicking
**Start** again.

Crafting checks your character before each transfer and again before verifying
it. If you switch during a move, the server may already have accepted it.
Check both containers before restarting.

## Before you leave it running

- **Unraveling in Imbuing destroys daggers.** See [which ones it uses](docs/skill-guides.md#imbuing).
- **A trash barrel chosen as Pick Output discards** everything deposited there.
- **Some spells are dangerous.** Several deal area damage, and Noble Sacrifice can
  leave you at 1 HP. Check **Setup** first.
- **Fishing can bring up sea serpents** at high skill. The trainer tries to [run
  away](#safety-stop-while-gathering), but serpents can follow along the shore and
  attack from a distance.

## Supported skills

All 58 skills have gained in a live ServUO session. ServUO only lets Gargoyles
gain Throwing, and never lets them gain Archery.

| Group | Skills |
| --- | --- |
| **Magic** | Bushido, Chivalry, Evaluating Intelligence, Focus, Magery, Meditation, Mysticism, Necromancy, Ninjitsu, Resisting Spells, Spellweaving, Spirit Speak |
| **Combat & healing** | Archery, Fencing, Healing, Mace Fighting, Parrying, Swordsmanship, Tactics, Throwing, Veterinary, Wrestling |
| **Rogue & utility** | Begging, Camping, Detecting Hidden, Herding, Hiding, Lockpicking, Poisoning, Remove Trap, Snooping, Stealing, Stealth, Tracking |
| **Lore & gathering** | Anatomy, Animal Lore, Animal Taming, Arms Lore, Fishing, Forensic Evaluation, Item Identification, Lumberjacking, Mining, Taste Identification |
| **Bard** | Discordance, Musicianship, Peacemaking, Provocation |
| **Crafting** | Alchemy, Blacksmithy, Bowcraft/Fletching, Carpentry, Cartography, Cooking, Imbuing, Inscription, Tailoring, Tinkering |

## Guides

| Guide | What it covers |
| --- | --- |
| [Skill guides](docs/skill-guides.md) | Setup and behaviour for gathering, crafting, Imbuing and spellcasting |
| [Training audit](docs/training-audit.md) | Verified skill ranges, spell plans, cooldowns and equipment |
| [Developer reference](docs/development.md) | Architecture, logs, diagnostics and ServUO data |
| [Live testing](docs/live-testing.md) | Testing trainers against a running shard |

## Troubleshooting

- **Stealth disconnects:** the trainer ends the session unless you chose to
  [resume](#resume-after-a-disconnect). Otherwise reconnect, check your character
  and containers, then click **Start** to begin a new session.
- **The trainer waits or skips a target:** read the status line. See
  [attempts that cannot gain](docs/skill-guides.md#attempts-that-cannot-gain).
- **Training stopped after moving an item:** check `logs/trainer.jsonl` for the
  latest session. `inventory.unconfirmed` means Stealth accepted a move but the
  trainer couldn't verify it. Check both containers before restarting.

## Contributing

This is a side project I work on for fun. Contributions are welcome!
If you use my work, please cite this repository.

Run the same checks as CI from the repository root:

```bash
ruff check
python3 -m scripts.audit_training_plans
python3 -m unittest discover -s tests -v
```

## Changelog

### 1.4.0

- Sort loose backpack items into bags or a chest by category with the new **Tidy** window.

### 1.3.0

- Keep every finished session in the history window permanently, including those still in your existing logs.
- Filter the history by skill and character, see your total gain over time, and export it as CSV.
- Optionally resume a skill or queue after a disconnect, once your character, containers and target check out.
- Stop gathering, alert you and try to run away on low health or when a sea serpent surfaces.

### 1.2.0

- Save the skill queue per character, optionally skip failed skills, and show queue progress with a final summary.
- Play a sound and mark the window when a session or queue ends on its own, or when a skill stops gaining.

### 1.1.0

- Sell plain items from your backpack and output container to a nearby vendor, keeping blessed, insured, magic, renamed and in-use items safe.
- Resolve saved containers and refresh the active skill panel during multi-skill queues, and record completed steps if a final deposit fails.
- Re-check Imbuing unravel bags right before confirming, and continue Lumberjacking without an output container when cutting logs frees backpack space.
- Harden Parrying shield detection, spell fizzle cooldowns, session history loading, crafting recovery and Fishing water scans.

### 1.0.0

- Support all 58 Ultima Online skills, with training plans that follow your skill.
- Train several skills in a row with the skill queue, and review past sessions in the history window.
- Show session gain, estimated gain per hour and time to cap, and highlight the active spell or recipe.
- Walk, work and unload while Lumberjacking, Mining and Fishing.
- Refill crafting materials, convert logs to boards, verify inventory transfers and store finished items, including at skill cap.
- Remember crafting containers by character and shard, and recheck them on start.
- Set STR, DEX and INT limits, pass over targets that can never give gains, and stop on a disconnect or character switch.
- License under GPL-2.0-or-later.

## License and credits

Copyright (C) 2019-2026 César Souza Liedke

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 2 of the License, or (at your option) any later
version. It comes with **no warranty**. See [LICENSE](LICENSE) for the full text.

- **[ServUO](https://github.com/ServUO/ServUO)** (GPL v2): the crafting and
  trainer catalogs in `assets/metadata/` are generated from its source. The line
  of sight check in `packages/client/sight.py` and the tree and water tile lists
  follow its code.
- **Ultima Online** game text in `assets/metadata/cliloc.json` and game artwork
  belong to Electronic Arts.
- **UOGuide** is the source of the skill flag images.

The game text, artwork and flag images belong to their respective owners and are
not covered by this project's license. This project is not affiliated with or
endorsed by Electronic Arts, ServUO, UOGuide or Stealth Client.
