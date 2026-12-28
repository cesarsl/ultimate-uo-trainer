# Unobtrusive live testing with Stealth

Drive both a **GM** character and a **training** character in parallel over
Stealth's local `py_astealth` TCP API — with **no workspace switching**, **no
`xdotool`**, and **no mouse or focus theft**.

## Prerequisites

1. Local ServUO server running (`127.0.0.1:2593`).
2. `UOStealth` running with **both** profiles already connected in separate tabs
   (for example `GM` and `Char`). ClassicUO windows do not need to be focused
   or on the active workspace.
3. Python can import `stealth` and `py_astealth` from the Stealth directory:

```bash
export PYTHONPATH="/path/to/Stealth:$PWD"
```

> **Never call `stealth.ChangeProfile(...)` on the default port while both tabs
> are connected.** It switches/disconnects the active tab and can trigger a
> duplicate-login rejection. Always open a dedicated `StealthSession` per
> profile instead.

## 1. Verify both profiles simultaneously

```python
import asyncio
from py_astealth.async_client import AsyncStealthApiClient
from py_astealth.stealth_session import StealthSession

async def main():
    for profile in ("GM", "Char"):
        session = StealthSession(profile=profile, script_name=f"check_{profile}")
        await session.negotiate_port()
        client = AsyncStealthApiClient(session=session)
        await client.connect()
        me = await client.Self()
        print(
            profile,
            "connected=", await client.Connected(),
            "char=", await client.CharName(),
            "self=", hex(me),
            "pos=", (
                await client.GetX(me),
                await client.GetY(me),
                await client.GetZ(me),
            ),
            "world=", await client.WorldNum(),
        )
        client.close()

asyncio.run(main())
```

The plain sync `import stealth` module connects to whichever profile Stealth
exposes as the default (verify with `stealth.ProfileName()` and
`stealth.CharName()` before running trainers).

## 2. Helper to run GM commands safely

`AsyncStealthApiClient` does **not** have `WaitForTarget`. Queue the target
with `WaitTargetObject` or `WaitTargetXYZ` *before* calling `UOSay`, and read
the GM journal when a command fails:

```python
import asyncio
from py_astealth.async_client import AsyncStealthApiClient
from py_astealth.stealth_session import StealthSession

async def _run_gm(commands):
    session = StealthSession(profile="GM", script_name="gm_helper")
    await session.negotiate_port()
    client = AsyncStealthApiClient(session=session)
    await client.connect()
    try:
        for cmd, kind, target in commands:
            if kind == "obj":
                await client.WaitTargetObject(target)
            elif kind == "xyz":
                await client.WaitTargetXYZ(*target)
            before = await client.HighJournal()
            await client.UOSay(cmd)
            await asyncio.sleep(0.4)
            after = await client.HighJournal()
            for idx in range(before + 1, after + 1):
                print("GM:", await client.Journal(idx))
    finally:
        client.close()

def gm_exec(*commands):
    """Run (command, 'obj'|'xyz'|None, target) tuples on the GM profile."""
    asyncio.run(_run_gm(commands))
```

### Verified ServUO command notes

- **Into a player's backpack:** `[addtopack <Type> [amount]` targeting the
  player serial (not the backpack serial).
- **Non-stackable items (e.g. potions):** omit `[amount]`
  (`[addtopack LesserPoisonPotion`, `[addtopack DeadlyPoisonPotion`).
- **Ground props that worked:** `[add Anvil`, `[add SmallForgeAddon`,
  `[add SmallSoulForge` (also satisfies Blacksmithy forge checks),
  `[add PackHorse`, `[add Provisioner`, `[add Sheep`.
- **Filling spellbooks:** `[set content 18446744073709551615` for Magery books;
  `[set content 65535` for Necromancy/Mysticism books (target the book serial).
- **Stats & boxes:** `[set rawint 40`, `[set mana 40`, `[set hits 60`,
  `[set tithingpoints 100`, `[set locked true`, `[set locklevel 20`,
  `[set maxlocklevel 100`, `[set trappower 10`, `[set traptype MagicTrap`.
- **Skills:** `[setskill <SkillName> <value>` targeting the player (e.g.
  `[setskill Hiding 35`, `[setskill Bushido 30`). `[set skill ...` is invalid.

## 3. Run trainer classes directly against `Char`

Always replace `trainer._stop_event` with a real `threading.Event()` when
calling `perform_skill()` directly with `_make_mock_window()` — a `MagicMock`
event makes `wait()` return truthy and breaks gump/action waits.

```python
import threading
import time
from tests.trainer_support import _make_mock_window
from packages.client import journal
import stealth

def run_live(cls, *, custom_target=0, settle=1.5, wait_after=0.0):
    window, elements = _make_mock_window()
    trainer = cls(window)
    trainer._stop_event = threading.Event()
    if custom_target:
        trainer._custom_target_id = custom_target
    if hasattr(trainer, "_use_bank"):
        trainer._use_bank = False
        trainer._resource_container_id = 0
    start = journal.high_index()
    trainer.perform_skill()
    time.sleep(settle)
    lines = journal.lines_since(start)
    trainer._review_attempt()
    status = (
        elements["status_bar"].Update.call_args.args[0]
        if elements["status_bar"].Update.called
        else "(ok)"
    )
    print(f"{cls.__name__}: stop={trainer._stop_reason!r} status={status!r}")
    print("  journal:", lines)
    while stealth.GetGumpsCount():
        stealth.CloseSimpleGump(0)
        time.sleep(0.15)
    if wait_after:
        time.sleep(wait_after)
    return trainer
```

## 4. Known `py_astealth` gotchas

- `GetTooltipRec()` returns `ClilocRec` attribute objects (not dicts) and
  `GetBuffBarInfo()` is typed as `BuffBarInfo` structs. Use
  `packages.client.inventory.record_field(record, name, default)` so both live
  structs and dict-based unit test mocks work.
- `GetExtInfo()` and `GetGumpInfo()` return dicts in the current `py_astealth`
  version. `GetCell()` returns a `MapCell` struct (`.Tile`, `.Z`).
- Journal lines often include repeated prefixes (e.g. `System: System ...`,
  `MacGyver: MacGyver ...`); match substrings rather than exact strings.
- Respect UO's skill delay (`~10–11s`) between skills that share the global
  cooldown (for example `Begging` -> `Animal Taming`), otherwise the server
  replies `"You must wait a few moments to use another skill."`.
- Avoid `inventory.find_type()` when searching nested bags; `find_type` is
  top-level only unless searching by hue. Use
  `inventory.find_ids(Backpack(), graphics, include_first=True)` when items may
  live inside a pouch.

## 5. Safety and wrap-up

- Record the trainer character's starting position, `rawint`, `hits`, `mana`,
  and backpack weight before testing; restore stats in a `try ... finally`.
- Note any spawned ground props or mobs so they can be removed afterwards.
- After fixing any live bug, add a regression test matching the real
  `py_astealth` return shape and re-run:

```bash
ruff check
python3 -m scripts.audit_training_plans
python3 -m unittest discover -s tests
```
