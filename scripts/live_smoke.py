"""Read-only live smoke check against running Stealth profile(s)."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _mock_window():
    elements = {}

    def element(key):
        if key not in elements:
            elements[key] = MagicMock()
        return elements[key]

    window = MagicMock()
    window.Element.side_effect = element
    return window


async def _check_profiles(profiles: tuple[str, ...]) -> int:
    from py_astealth.async_client import AsyncStealthApiClient
    from py_astealth.stealth_session import StealthSession

    failures = 0
    for profile in profiles:
        session = StealthSession(profile=profile, script_name=f"smoke_{profile}")
        await session.negotiate_port()
        client = AsyncStealthApiClient(session=session)
        await client.connect()
        try:
            connected = await client.Connected()
            name = await client.CharName()
            serial = await client.Self()
            pos = (
                await client.GetX(serial),
                await client.GetY(serial),
                await client.GetZ(serial),
            )
            world = await client.WorldNum()
            status = "OK" if connected and serial else "DISCONNECTED"
            print(
                f"[session {profile:6s}] {status:12s} char={name!r} "
                f"serial=0x{serial:X} pos={pos} world={world}"
            )
            if status != "OK":
                failures += 1
        finally:
            client.close()
    return failures


def _check_char_read_only() -> int:
    import stealth

    from packages import combat
    from packages.client import character, inventory, movement
    from packages.items import Item
    from packages.spellcasting import (
        Bushido,
        Chivalry,
        Magery,
        Mysticism,
        Necromancy,
        Ninjitsu,
        ResistingSpells,
        Spellweaving,
    )

    failures = 0
    print(
        f"[default       ] profile={stealth.ProfileName()!r} "
        f"char={stealth.CharName()!r} pos={movement.position()} "
        f"world={stealth.WorldNum()}"
    )
    if not stealth.Connected() or not stealth.Self():
        print("[ERROR         ] Default Stealth profile is not connected.")
        return 1

    ext = stealth.GetExtInfo()
    print(
        f"[GetExtInfo    ] type={type(ext).__name__} "
        f"race={character.extended_value('Race')}"
    )
    cell = stealth.GetCell(*movement.position()[:2], stealth.WorldNum())
    print(f"[GetCell       ] type={type(cell).__name__} tile={cell.Tile} z={cell.Z}")
    statics = stealth.ReadStaticsXY(*movement.position()[:2], stealth.WorldNum()) or ()
    static_type = type(statics[0]).__name__ if statics else "empty"
    print(f"[ReadStaticsXY ] count={len(statics)} elem_type={static_type}")
    buffs = stealth.GetBuffBarInfo() or ()
    buff_type = type(buffs[0]).__name__ if buffs else "empty"
    print(
        f"[GetBuffBarInfo] count={len(buffs)} elem_type={buff_type} "
        f"meditating={character.meditating()}"
    )

    held = inventory.held()
    if held:
        item_id = held[0]
        raw = stealth.GetTooltipRec(item_id) or ()
        raw_type = type(raw[0]).__name__ if raw else "empty"
        ids = inventory.tooltip_ids(item_id)
        weight = inventory.weight(item_id)
        props = Item(item_id).all_props
        print(
            f"[tooltip       ] serial=0x{item_id:X} elem_type={raw_type} "
            f"clilocs={len(ids)} weight={weight} props={len(props)}"
        )
        if raw and not ids:
            print(
                "[ERROR         ] GetTooltipRec returned records "
                "but tooltip_ids was empty."
            )
            failures += 1
    else:
        print("[tooltip       ] hands empty; skipping held-item tooltip check")

    for skill in ("Swordsmanship", "Fencing", "Wrestling", "Parrying"):
        print(
            f"[combat        ] {skill:14s} "
            f"problem={combat._equipment_problem(skill)!r}"
        )

    window = _mock_window()
    for cls in (
        Bushido,
        Chivalry,
        Magery,
        Mysticism,
        Necromancy,
        Ninjitsu,
        ResistingSpells,
        Spellweaving,
    ):
        trainer = cls(window)
        spell = trainer._select_spell()
        print(
            f"[spell plan    ] {cls.__name__:16s} eff={trainer._effective:5.1f} "
            f"next={spell.name if spell else None!r}"
        )
    return failures


def main(argv: list[str] | None = None) -> int:
    """Run read-only live checks against running Stealth profiles."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profiles",
        nargs="+",
        default=("GM", "Char"),
        help="Stealth profile names to verify over StealthSession.",
    )
    parser.add_argument(
        "--skip-sessions",
        action="store_true",
        help="Skip multi-profile StealthSession checks.",
    )
    args = parser.parse_args(argv)

    failures = 0
    if not args.skip_sessions:
        failures += asyncio.run(_check_profiles(tuple(args.profiles)))
    failures += _check_char_read_only()
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
