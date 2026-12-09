# Ultimate UO Trainer for Stealth Client

This is a side project that I do for fun. Feel free to collaborate or use my work, provided you cite it.

## Requirements

- Python 3.8+
- `tkinter` (standard library; on Arch Linux: `sudo pacman -S tk`)
- Stealth Client (Windows `Stealth.exe` or Linux `UOStealth` with `py_astealth`)

## Supported Skills

- **Anatomy** — targets a nearby NPC or player within 10 tiles
- **Hiding** — hides repeatedly on an 11s cycle
- **Stealth** — hides first if needed, then uses Stealth

## How To

1. Connect to your shard and character in Stealth.
2. On Linux (`UOStealth`), ensure `Script Engine=Python` is set in `Stealth.ini` and load `scripts/uuot.py`.
3. Hit `Start New Script` (play button).
4. Select a skill in the Trainer window and click **Start**.

## Running Tests

```bash
python3 -m unittest discover -s tests
```

## Changelog

### 1.0.0

- Add GUI (`tkinter`/`ttk`)
- Add threading for skills training (`BaseSkillTrainer`)
- Add `Anatomy`, `Hiding`, and `Stealth` skill trainers
