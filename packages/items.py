"""Parse Ultima Online item tooltips into structured properties."""

import re

import stealth

from assets.metadata.cliloc import (
    BOOLEANS,
    CLILOC,
    HANDLING,
    NAMES,
    SKILLS_REQ,
    SLAYERS,
)
from packages.client.inventory import record_field

_TAG_RE = re.compile(r"<.*?>")
_DURATION_RE = re.compile(r"^[0-9]+(?:[.,][0-9]+)?s$")
_RESERVED_ATTRS = frozenset({"obj_id", "type_id", "properties", "all_props"})


class Item:
    """Parsed Ultima Online item tooltip representation."""

    def __init__(self, obj_id):
        self.obj_id = int(obj_id, 16) if isinstance(obj_id, str) else int(obj_id)
        self.type_id = hex(stealth.GetType(self.obj_id))
        self._tooltips = stealth.GetTooltipRec(self.obj_id) or []
        self.properties = {}

        for tip in self._tooltips:
            cliloc_id = str(record_field(tip, "Cliloc_ID"))
            cliloc_entry = CLILOC.get(cliloc_id)
            if not cliloc_entry:
                continue
            cliloc_name = cliloc_entry.get("name", "")
            cliloc_params = record_field(tip, "Params") or []
            prop_key = _TAG_RE.sub("", cliloc_name.replace(" ", "_").casefold())
            prop_params = [self._param_parser(param) for param in cliloc_params]

            if cliloc_id == "1053099" and len(prop_params) >= 2:
                self.material = prop_params[0]
                self.type = prop_params[1]
            elif cliloc_id in ("1053100", "1050040"):
                self.exceptional = True
                self.name = " ".join(
                    [prop_key] + [str(p) for p in prop_params]
                ).title()
                if len(prop_params) == 2:
                    self.type = prop_params[0]
            elif cliloc_id in ("1072788", "1072789") and prop_params:
                self.weight = prop_params[0]
            elif cliloc_id == "1062613" and prop_params:
                self.engraving = prop_params[0]
            elif cliloc_id == "1061168" and len(prop_params) >= 2:
                self._set_prop(
                    prop_key, {"min": prop_params[0], "max": prop_params[1]}
                )
            elif int(cliloc_id) in BOOLEANS:
                self._set_prop(prop_key, True)
            elif int(cliloc_id) in NAMES:
                self.name = prop_key.replace("_", " ").title()
            elif int(cliloc_id) in SLAYERS:
                self.slayer = prop_key.split("_")[0]
            elif int(cliloc_id) in SKILLS_REQ:
                _, _, required = cliloc_name.partition(": ")
                self.skill_required = required or cliloc_name
            elif int(cliloc_id) in HANDLING:
                self.handling = cliloc_name.replace("_", " ")
            elif cliloc_id == "1060639" and len(prop_params) >= 2:
                self.durability = {
                    "current": prop_params[0],
                    "total": prop_params[1],
                }
            elif prop_key != "" and len(prop_params) == 1:
                self._set_prop(prop_key, prop_params[0])

        self._collect_props()

    def _set_prop(self, key: str, value) -> None:
        if (
            key.isidentifier()
            and not key.startswith("_")
            and key not in _RESERVED_ATTRS
        ):
            setattr(self, key, value)

    def _param_parser(self, param):
        if isinstance(param, str) and param.startswith("#"):
            entry = CLILOC.get(param[1:])
            return entry.get("name", param) if entry else param
        if isinstance(param, str) and param.isdigit():
            return int(param)
        if isinstance(param, str) and _DURATION_RE.match(param):
            return float(param[:-1].replace(",", "."))
        return str(param)

    def _collect_props(self):
        props = {}
        attributes = [
            attr
            for attr in dir(self)
            if not attr.startswith("_")
            and getattr(self, attr) is not None
            and attr != "all_props"
            and attr != "properties"
        ]
        for attr in attributes:
            props.update({attr: getattr(self, attr)})
        self.properties = props

    @property
    def all_props(self):
        """Return a dictionary of all parsed item properties."""
        return self.properties
