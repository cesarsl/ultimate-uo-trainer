"""ServUO treasure map identification for advanced Cartography decoding."""

from stealth import GetTooltipRec

TREASURE_MAP_GRAPHIC = 0x14EC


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
    except ConnectionError:
        raise
    except (AttributeError, KeyError, OSError, RuntimeError, TypeError, ValueError):
        return "unknown"
