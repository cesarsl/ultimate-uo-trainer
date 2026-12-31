# Skill guides

What each group of skills needs and how the trainer behaves while it runs.
For installation and first steps, see the [README](../README.md).

- [Lumberjacking](#lumberjacking)
- [Mining](#mining)
- [Fishing](#fishing)
- [Crafting](#crafting)
- [Imbuing](#imbuing)
- [Spellcasting](#spellcasting)
- [Attempts that cannot gain](#attempts-that-cannot-gain)

## Lumberjacking

Start near the trees you want to work. The character walks by itself to the
nearest tree within **Walk radius** tiles (default 20, range 2-50) of where
training started, and waits when every tree there is depleted.

ServUO only chops with the axe in hand, so the trainer equips one from the
backpack, first moving whatever your hands hold into the backpack. If it cannot,
it warns, stops chopping and retries every minute, or continues as soon as you
equip an axe yourself.

The [safety stop](../README.md#safety-stop-while-gathering) ends the session when
your health gets too low.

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
explanation. At high skill a cast can bring up a sea serpent. The trainer then
stops, alerts you and tries to run away, unless **Stop below health (%)** is 0. It
does not fight, and a serpent can follow along the shore, so stay close. Nets, maps
and bottles are on the serpent; chests land at your feet and are left there.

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

To empty a bank box, open it and run [`scripts/empty_bank.py`](../scripts/empty_bank.py)
from Stealth's **Scripts** tab. Target the trash container when prompted, review
the preview, then target the same container again to confirm. It moves all bank
contents, including items inside bags, so use a trash container only when you
intend to discard everything.

## Imbuing

To stock Imbuing, run [`scripts/prepare_imbuing.py`](../scripts/prepare_imbuing.py)
from Stealth's **Scripts** tab while logged in as a GM, and target your resource
container. Each run adds 100 plain Daggers, 2,000 Enchanted Essences and 2,000
Citrines to it, and puts an empty Bag and one Dagger in your backpack. The
Essences and Citrines support the legacy below-23.4 routine.

For the 23.4–80 dagger tier, run
[`scripts/restock_imbuing.py`](../scripts/restock_imbuing.py) separately from the
trainer. It adds 2,000 each of Magical Residue, Citrine, Amber, Slith Tongue,
Reflective Wolf Eye and Chaga Mushroom to the targeted resource container.
Check the GM journal
for command errors.

For the 80–110 tier, run
[`scripts/prepare_jingasas.py`](../scripts/prepare_jingasas.py) as a GM and target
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
[`scripts/move_imbued_daggers.py`](../scripts/move_imbued_daggers.py) and target a
container.

To inspect the live Imbuing menu before changing its automation, open a gump
page and run [`scripts/inspect_imbuing_gump.py`](../scripts/inspect_imbuing_gump.py).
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
See the [spell plan table](training-audit.md#spell-plans) for cooldowns,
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
