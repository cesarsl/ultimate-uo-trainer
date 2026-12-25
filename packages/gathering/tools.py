"""Tool selection, equipping and spare-tool fetching for gathering trainers."""

from time import monotonic

from stealth import (
    Backpack,
    Equip,
    IsContainer,
    LhandLayer,
    ObjAtLayer,
    RhandLayer,
    UseObject,
)

from logger import log_event
from packages.client import inventory, movement
from packages.client.inventory import equipped, find_first


class ToolMixin:
    """Manage the gathering tool in hand, backpack and output container."""

    def _find_tool(self) -> int:
        return equipped(self._TOOL_TYPES) or find_first(self._TOOL_TYPES)

    def _ensure_tool(self) -> int:
        tool = self._tool_id
        if tool and not (
            equipped(self._TOOL_TYPES) == tool
            or tool
            in inventory.find_ids(Backpack(), self._TOOL_TYPES, include_first=True)
        ):
            tool = 0
        self._tool_id = tool or self._find_tool()
        return self._tool_id

    def _equip_tool(self) -> bool:
        """Have the tool in hand if this skill needs it, preferring one held."""
        if not self._REQUIRES_EQUIPPED_TOOL:
            return True
        held = equipped(self._TOOL_TYPES)
        if held:
            self._tool_id = held
            self._equip_retry_at = 0.0
            return True
        if monotonic() >= self._equip_retry_at:
            self._show("equipping the axe")
            result = self._wear_tool(self._tool_id)
            # None means it was interrupted, so it may be tried again.
            if result is not False:
                return bool(result)
            self._equip_retry_at = monotonic() + self._EQUIP_RETRY_SECONDS
        self._warn_once(
            "could not equip the axe; equip it by hand", "axe not equipped"
        )
        return False

    def _wear_tool(self, tool: int):
        """Stow what the hands hold, then equip the tool and confirm it."""
        for layer in (RhandLayer(), LhandLayer()):
            item = ObjAtLayer(layer)
            if not item:
                continue
            if not inventory.move_stack(
                item,
                1,
                Backpack(),
                stop_event=self._stop_event,
                can_act=self._can_walk,
            ):
                return False if self._can_walk() else None
            # ServUO refuses another item lift for half a second.
            if self._stop_event.wait(0.5):
                return None
        if not self._can_walk():
            return None
        # ServUO picks the layer from the item, not from this request.
        if not Equip(RhandLayer(), tool):
            return False
        for _ in range(self._EQUIP_POLLS):
            if self._stop_event.wait(0.3) or not self._can_walk():
                return None
            if equipped(self._TOOL_TYPES) == tool:
                log_event(
                    "gather.tool_equipped",
                    "%s: equipped the axe",
                    self._skill,
                    serial=hex(tool),
                )
                # Let the lift delay pass before the tool is used.
                return None if self._stop_event.wait(0.5) else True
        return False

    def _fetch_spare_tool(self) -> bool:
        """Take a tool from the output container, giving up after one failed trip."""
        if not self._output_container_id or self._no_spare:
            return False
        taken = self._take_spare_tool()
        # None means the trip was interrupted, so it may be made again.
        self._no_spare = taken is False
        return bool(taken)

    def _take_spare_tool(self):
        """Walk to the output container and move one tool to the backpack."""
        if not self._can_walk():
            return None
        position = self._locate_container()
        if position is None:
            return False
        x, y, z = position
        self._show("getting a spare tool")
        if movement.distance(x, y) > self._REACH:
            result = movement.walk_to(x, y, z, self._REACH, self._can_walk)
            if result == movement.STOPPED:
                return None
            if result != movement.ARRIVED:
                return False
        if not self._can_walk():
            return None
        container = self._output_container_id
        if movement.distance(x, y) > self._REACH or not IsContainer(container):
            return False
        tool = self._search_for_tool(container)
        if not self._can_walk():
            return None
        if not tool:
            return False
        self._attempted_moves.add(tool)
        if not inventory.move_stack(
            tool,
            1,
            Backpack(),
            stop_event=self._stop_event,
            can_act=self._can_walk,
        ):
            return False if self._can_walk() else None
        self._attempted_moves.discard(tool)
        log_event(
            "gather.tool_taken",
            "%s: took a spare tool from the output container",
            self._skill,
            serial=hex(tool),
        )
        return True

    def _search_for_tool(self, container: int) -> int:
        """Open the container and wait briefly for a tool to show up in it."""
        UseObject(container)
        for _ in range(4):
            if self._stop_event.wait(0.25) or not self._can_walk():
                return 0
            tool = find_first(
                self._TOOL_TYPES, container=container, exclude=self._attempted_moves
            )
            if tool:
                return tool
        return 0
