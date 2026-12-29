"""Lumberjacking trainer: walk between trees, chop logs and cut boards."""

from stealth import Backpack, GetColor, GetStaticTilesArray, GetType, UseObject

from packages.client import character, inventory, wood
from packages.crafting import materials
from packages.gathering.walker import WalkingGatherer

# Chopping outcomes in priority order, with cliloc IDs and English fallbacks.
_OUTCOMES = (
    ("full", ((500497, "can't place any wood into your backpack"),)),
    ("broke", ((500499, "you broke your axe"),)),
    ("empty", ((500493, "not enough wood"),)),
    ("too_far", ((500446, "that is too far away"),)),
    ("cannot", ((500489, "can't use an axe on that"),)),
    ("unequipped", ((500487, "axe must be equipped"),)),
    (
        "success",
        (
            (500498, "you put some"),
            *(
                (cliloc, "put them into your backpack")
                for cliloc in range(1072540, 1072547)
            ),
        ),
    ),
    ("fail", ((500495, "fail to produce any useable wood"),)),
)
# Log hues and the Carpentry or Lumberjacking skill needed to cut them.
_CUT_SKILL = {
    0x0000: 0.0,  # Plain
    0x07DA: 65.0,  # Oak
    0x04A7: 80.0,  # Ash
    0x04A8: 95.0,  # Yew
    0x04A9: 100.0,  # Heartwood
    0x04AA: 100.0,  # Bloodwood
    0x047F: 100.0,  # Frostwood
}
# Extra drops that trees give from 100 Lumberjacking.
_BONUS_TYPES = (
    0x318F,  # Bark fragment
    0x3191,  # Luminescent fungi
    0x2F5F,  # Switch
    0x3190,  # Parasitic plant
    0x3199,  # Brilliant amber
    0x5738,  # Crystal shards (Ter Mur)
)


class Lumberjacking(WalkingGatherer):
    """Walk between trees near the start, chop them and unload the wood."""

    _TOOL_TYPES = materials.LOG_CUTTER_TYPES
    _REQUIRES_EQUIPPED_TOOL = True
    _SPOT_NAME = "tree"
    _HARVEST_STATUS = "chopping"
    _BANK_SIZE = (4, 3)
    _OUTCOMES = _OUTCOMES
    _GATHERED_TYPES = materials.LOG_TYPES + materials.BOARD_TYPES + _BONUS_TYPES
    # ServUO lumberjacking IDs normalized to static-art tile IDs.
    _TREE_TILE_TYPES = (
        0x0CCA, 0x0CCB, 0x0CCC, 0x0CCD, 0x0CCE, 0x0CCF, 0x0CD0, 0x0CD1,
        0x0CD2, 0x0CD3, 0x0CD4, 0x0CD5, 0x0CD6, 0x0CD7, 0x0CD8, 0x0CD9,
        0x0CDA, 0x0CDB, 0x0CDC, 0x0CDD, 0x0CDE, 0x0CDF, 0x0CE0, 0x0CE1,
        0x0CE2, 0x0CE3, 0x0CE4, 0x0CE5, 0x0CE6, 0x0CE7, 0x0CE8, 0x0CF8,
        0x0CF9, 0x0CFA, 0x0CFB, 0x0CFC, 0x0CFD, 0x0CFE, 0x0CFF, 0x0D00,
        0x0D01, 0x0D02, 0x0D03, 0x0D41, 0x0D42, 0x0D43, 0x0D44, 0x0D45,
        0x0D46, 0x0D47, 0x0D48, 0x0D49, 0x0D4A, 0x0D4B, 0x0D4C, 0x0D4D,
        0x0D4E, 0x0D4F, 0x0D50, 0x0D51, 0x0D52, 0x0D53, 0x0D57, 0x0D58,
        0x0D59, 0x0D5A, 0x0D5B, 0x0D5C, 0x0D5D, 0x0D5E, 0x0D5F, 0x0D60,
        0x0D61, 0x0D62, 0x0D63, 0x0D64, 0x0D65, 0x0D66, 0x0D67, 0x0D68,
        0x0D69, 0x0D6E, 0x0D6F, 0x0D70, 0x0D71, 0x0D72, 0x0D73, 0x0D74,
        0x0D75, 0x0D76, 0x0D77, 0x0D78, 0x0D79, 0x0D7A, 0x0D7B, 0x0D7C,
        0x0D7D, 0x0D7E, 0x0D7F, 0x0D84, 0x0D85, 0x0D86, 0x0D87, 0x0D88,
        0x0D89, 0x0D8A, 0x0D8B, 0x0D8C, 0x0D8D, 0x0D8E, 0x0D8F, 0x0D90,
        0x0D95, 0x0D96, 0x0D97, 0x0D99, 0x0D9A, 0x0D9B, 0x0D9D, 0x0D9E,
        0x0D9F, 0x0DA1, 0x0DA2, 0x0DA3, 0x0DA5, 0x0DA6, 0x0DA7, 0x0DA9,
        0x0DAA, 0x0DAB, 0x12B5, 0x12B6, 0x12B7, 0x12B8, 0x12B9, 0x12BA,
        0x12BB, 0x12BC, 0x12BD, 0x12BE, 0x12BF, 0x12C0, 0x12C1, 0x12C2,
        0x12C3, 0x12C4, 0x12C5, 0x12C6, 0x12C7,
    )

    def __init__(self, window) -> None:
        super().__init__(window, skill_name="Lumberjacking")

    def _find_spots(self):
        return (
            GetStaticTilesArray(*self._search_area(), list(self._TREE_TILE_TYPES))
            or ()
        )

    def _process(self) -> bool:
        return bool(self._tool_id and self._cut_logs())

    def _cut_logs(self) -> bool:
        """Cut stacks holding gathered logs that the character is able to cut."""
        skill = max(
            character.effective_skill("Carpentry"),
            character.effective_skill("Lumberjacking"),
        )
        totals = self._gathered_quantities()
        hues = {}
        cut = False

        def wanted(serial):
            """Accept only cuttable hues with more logs than at the start."""
            hue = hues[serial] = int(GetColor(serial))
            key = int(GetType(serial)), hue
            return (
                hue in _CUT_SKILL
                and skill >= _CUT_SKILL[hue]
                and totals.get(key, 0) > self._baseline.get(key, 0)
            )

        def converted(serial, graphic, amount):
            """Keep starting logs in the backpack once they become boards."""
            nonlocal cut
            cut = True
            key = graphic, hues[serial]
            kept = min(amount, self._baseline.get(key, 0))
            if kept:
                self._baseline[key] -= kept
                board = materials.BOARD_TYPES[0], hues[serial]
                self._baseline[board] = self._baseline.get(board, 0) + kept

        self._show("cutting logs")
        wood.convert_logs(
            materials.LOG_TYPES,
            self._tool_id,
            skill=self._skill,
            stop_event=self._stop_event,
            can_act=self._can_walk,
            count=self._count_wood,
            use_object=UseObject,
            wait_for_target=self._wait_for_target,
            wanted=wanted,
            on_converted=converted,
            event="gather.logs_converted",
        )
        return cut

    def _count_wood(self, graphics) -> int:
        return sum(stack.quantity for stack in inventory.stacks(Backpack(), graphics))
