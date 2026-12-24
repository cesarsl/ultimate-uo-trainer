"""Per-session crafting outcomes and observed inventory changes."""

from collections import Counter

from stealth import Backpack

from packages.client import inventory


class CraftStats:
    """Count accepted craft requests separately from the units they produce."""

    def __init__(self):
        self.recipe = None
        self.attempts = 0
        self.successes = 0
        self.failures = 0
        self.blocked = 0
        self.blocked_streak = 0
        self.consumed = Counter()
        self.deposited = Counter()
        self.recycled = Counter()
        self.recovered = Counter()
        self._awaiting_output = set()
        self._materials = {}

    @staticmethod
    def material_counts(graphics):
        """Read only this recipe's possible inputs, including substitutes."""
        backpack = Backpack()
        return {
            g: count for g in graphics if (count := inventory.count_units(backpack, g))
        }

    def begin(self, name, materials):
        """Record a request once the recipe or Make Last button is accepted."""
        self.recipe = name
        self.attempts += 1
        self._materials = materials

    def measure_consumption(self, *, final=False):
        """Count each decrease once, allowing a late update before the next tick."""
        if not self._materials:
            return
        current = self.material_counts(self._materials)
        for graphic, before in self._materials.items():
            used = before - current.get(graphic, 0)
            if used > 0:
                self.consumed[hex(graphic)] += used
        self._materials = {} if final else current

    def record_result(self, result, output_types):
        """Leave a missing result unconfirmed until the product is observed."""
        types = tuple(output_types)
        self._awaiting_output.discard(types)
        self.blocked_streak = self.blocked_streak + 1 if result == "blocked" else 0
        if result == "blocked":
            self.blocked += 1
            self._materials = {}
        elif result == "failed":
            self.failures += 1
        elif result == "success":
            self.successes += 1
        elif types:
            self._awaiting_output.add(types)

    def awaiting_output(self, output_types):
        """Ignore delayed feedback if inventory already confirmed this request."""
        return tuple(output_types) in self._awaiting_output

    def observe_product(self, graphic):
        """One new stack or several units can confirm at most one request."""
        match = next((t for t in self._awaiting_output if graphic in t), None)
        if match:
            self.successes += 1
            self._awaiting_output.remove(match)

    def summary(self, elapsed):
        """Report all clicks, but calculate success only from known outcomes."""
        confirmed = self.successes + self.failures
        success = f"{self.successes / confirmed:.1%}" if confirmed else "—"
        pace = f"{self.attempts * 3600 / elapsed:,.0f}" if elapsed >= 60 else "—"
        return {
            "attempts": f"{self.attempts:,}",
            "pace": pace,
            "success": f"{success} ({confirmed:,} confirmed)",
            "units": f"{sum(self.consumed.values()):,}",
        }

    def fields(self):
        """Return a snapshot safe to include in both progress and final records."""
        return {
            "recipe": self.recipe,
            "craft_attempts": self.attempts,
            "craft_successes": self.successes,
            "craft_failures": self.failures,
            "craft_blocked": self.blocked,
            "craft_unconfirmed": (
                self.attempts - self.successes - self.failures - self.blocked
            ),
            "materials_consumed": dict(self.consumed),
            "products_recycled": dict(self.recycled),
            "materials_recovered": dict(self.recovered),
            "products_deposited": dict(self.deposited),
        }


class CraftWatchdog:
    """Check completed ticks for blocked actions and lost crafting progress."""

    BLOCK_LIMIT = 5
    IDLE_SECONDS = 300
    FAILURE_LIMIT = 30

    def __init__(self):
        self._activity = None
        self._progress = None
        self._last_active = 0
        self._failure_baseline = 0

    def check(self, now, stats, last_gain, stalled, tracked, *, pause_idle=False):
        """Return a stop reason, allowing ordinary failures while skills rise."""
        if stats.blocked_streak >= self.BLOCK_LIMIT:
            return f"{stats.blocked_streak} blocked crafts in a row"

        progress = (last_gain, stats.successes)
        if progress != self._progress:
            self._progress = progress
            self._failure_baseline = stats.failures
        failures = stats.failures - self._failure_baseline
        if stalled and failures >= self.FAILURE_LIMIT:
            return f"{failures} failures without a success or skill gain"

        # Make Last without a recipe has no known inputs or outputs to observe.
        evidence = sum(stats.consumed.values()) if tracked else stats.attempts
        activity = (progress, stats.failures, evidence)
        if activity != self._activity or pause_idle:
            self._activity = activity
            self._last_active = now
        elif now - self._last_active >= self.IDLE_SECONDS:
            return f"no crafting activity for {self.IDLE_SECONDS // 60} minutes"
        return None
