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
The queue uses your saved containers, stat limits and walk radius, but not a
picked target. It ends early if a skill stops for any reason other than reaching
its target or cap.

![Skill Queue window with Hiding to 80, Stealth to 100, Bowcraft/Fletching to 70 and Magery to cap](assets/img/queue.png)

### Session history

Click **History** to see the gain, rate, duration and stop reason of your last 50 sessions.

![Session History window listing recent Stealth, Hiding, Lumberjacking, Mining, Fishing and Tailoring sessions](assets/img/history.png)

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
- **Fishing can bring up sea serpents** at high skill. The trainer does not fight or flee.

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

- **Stealth disconnects:** the trainer ends the session. Reconnect, check your
  character and containers, then click **Start** to begin a new session.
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

### Unreleased

- Train several skills in a row with the skill queue, and review past sessions in the history window.
- Pass over targets that can never give gains.
- Highlight the active spell or recipe in the compact training window.
- Remember crafting containers by character and shard, and recheck them on start.
- Verify inventory transfers and convert logs to boards for woodworking.
- Proactively refill ingots, lower refill target weight to 60%, and deposit remaining crafted items at skill cap.

### 1.0.0

- Add parchment `tkinter`/`ttk` GUI with skill flags, progress bar, and live `Gain / hr`
- Add `BaseSkillTrainer`, `TargetedMobileTrainer`, `TargetedItemTrainer`, `SpellCasterTrainer`, `CombatTrainer`, `WalkingGatherer`, and `CraftingTrainer`
- Support all 58 Ultima Online skills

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
