"""Dump the open Imbuing gump's text and button return values.

Open an Imbuing menu page in Stealth, then run this script. Repeat for the
main menu, a property/intensity page and the success confirmation page. It
only reads gumps and does not press buttons or target items.
"""

from __future__ import annotations

from stealth import (
    ClientPrint,
    GetGumpButtonsDescription,
    GetGumpFullLines,
    GetGumpID,
    GetGumpsCount,
    GetGumpSerial,
)


def say(message: str) -> None:
    """Write a line to Stealth's script output and journal."""
    print(message, flush=True)
    ClientPrint(message)


def main() -> None:
    """Print full text and button summaries for every currently open gump."""
    try:
        count = int(GetGumpsCount())
        if not count:
            say("No gumps are open. Open an Imbuing page and run this again.")
            return

        for index in range(count):
            say(
                f"--- gump index={index} id=0x{int(GetGumpID(index)):X} "
                f"serial=0x{int(GetGumpSerial(index)):X} ---"
            )
            for line in GetGumpFullLines(index) or ():
                say(str(line))
            say("--- buttons (return values) ---")
            for line in GetGumpButtonsDescription(index) or ():
                say(str(line))
    except ConnectionError:
        print("Stopped: client disconnected.", flush=True)


if __name__ == "__main__":
    main()
