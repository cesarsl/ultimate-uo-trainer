"""ServUO treasure map material checks for advanced Cartography crafts."""

from stealth import GetTooltipRec

TREASURE_MAP_GRAPHIC = 0x14EC
TATTERED_COMPLETED_MAPS = {1: 10, 3: 5, 4: 3, 5: 1}
TATTERED_BASE_MAPS = 19
_OTHER_MAP_LABELS = {1044449, 1015230, 1015231, 1015232, 1015233}


def _field(record, name):
    if isinstance(record, dict):
        return record.get(name)
    return getattr(record, name, None)


def level_four_map_state(serial: int) -> str:
    """Identify fresh and decoded level 4 maps from their name property."""
    try:
        records = GetTooltipRec(serial) or ()
        if not records:
            return "unknown"
        label = int(_field(records[0], "Cliloc_ID"))
        if any(int(_field(row, "Cliloc_ID")) == 1041507 for row in records):
            return "other"
        if label in (1041514, 1158984):
            return "fresh"
        if label in (1041520, 1158979):
            return "decoded"
        return "other"
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return "unknown"


def treasure_map_info(serial: int, character_name: str):
    """Return map level/owner, None for known non-treasure maps, or False if unknown."""
    try:
        records = GetTooltipRec(serial) or ()
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return False

    level = None
    completed_by = ""
    known_other_map = False
    for index, record in enumerate(records):
        try:
            cliloc_id = int(_field(record, "Cliloc_ID"))
        except (TypeError, ValueError):
            continue
        if index == 0 and 1158975 <= cliloc_id <= 1158979:
            level = cliloc_id - 1158975
        elif index == 0 and 1158980 <= cliloc_id <= 1158984:
            level = cliloc_id - 1158980
        elif 1041510 <= cliloc_id <= 1041515:
            level = cliloc_id - 1041510
        elif 1041516 <= cliloc_id <= 1041521:
            level = cliloc_id - 1041516
        elif cliloc_id in (1063452, 1063453):
            level = 6
        elif cliloc_id in (1116773, 1116790):
            level = 7
        elif cliloc_id == 1041507:
            params = _field(record, "Params") or ()
            if params:
                completed_by = str(params[0]).strip()
        elif cliloc_id in _OTHER_MAP_LABELS:
            known_other_map = True

    if level is None:
        return None if known_other_map else False
    return level, bool(
        completed_by
        and character_name
        and completed_by.casefold() == character_name.strip().casefold()
    )
