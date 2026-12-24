"""Cut backpack logs into boards with an axe."""

from __future__ import annotations

from stealth import Backpack, CancelTarget, GetQuantity, GetType, TargetToObject

from logger import log_event, logger
from packages.client import inventory
from packages.crafting.materials import BOARD_TYPES


def convert_logs(
    log_types,
    axe_id: int,
    *,
    skill: str,
    stop_event,
    can_act,
    count,
    use_object,
    wait_for_target,
    wanted=None,
    on_converted=None,
    event: str = "craft.logs_converted",
) -> bool:
    """Convert backpack log stacks and verify each board result.

    ``count`` totals the backpack units of the given graphics. ``wanted`` can
    exclude a stack by serial. Return False at the first unconfirmed cut.
    """
    for log_type in log_types:
        for log_id in inventory.find_ids(Backpack(), (log_type,)):
            if stop_event.is_set():
                return False
            if int(GetType(log_id)) != log_type:
                continue
            log_amount = max(0, int(GetQuantity(log_id)))
            if not log_amount or (wanted is not None and not wanted(log_id)):
                continue

            logs_before = count((log_type,))
            boards_before = count(BOARD_TYPES)
            if not can_act():
                return False
            CancelTarget()
            use_object(axe_id)
            ready = wait_for_target(2000)
            if not can_act():
                return False
            if not ready:
                CancelTarget()
                logger.warning(
                    "%s: axe did not offer a log-conversion target", skill
                )
                return False
            TargetToObject(log_id)
            if stop_event.wait(0.3):
                return False

            logs_after = count((log_type,))
            boards_after = count(BOARD_TYPES)
            if (
                logs_before - logs_after < log_amount
                or boards_after - boards_before < log_amount
            ):
                logger.warning(
                    "%s: could not verify conversion of %d logs", skill, log_amount
                )
                return False
            log_event(
                event,
                "%s: converted %d logs to boards",
                skill,
                log_amount,
                logs=log_amount,
                boards_gained=boards_after - boards_before,
            )
            if on_converted is not None:
                on_converted(log_id, log_type, log_amount)
    return True
