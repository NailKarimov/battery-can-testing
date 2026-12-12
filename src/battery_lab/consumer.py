"""The consumer: the second thing under test, and the one that actually moves current.

A battery inverter, a charger, a DC-DC — on this bus they are all the same animal. Each listens for
the limits the BMS publishes and then does as it likes, because nothing physically stops it. Every
field failure in this corner of the industry lives in that sentence.

Three rules make a consumer safe, and each of them is a test in `tests/test_obedience.py`:

1. Never ask for more than the last limit allowed.
2. Treat a limit you have not heard recently as no limit at all — zero, not the last one you liked.
3. Come down faster than you go up, because coming down is the direction that protects cells.
"""

from __future__ import annotations

from dataclasses import dataclass

from .bms import Limits


@dataclass
class ConsumerSettings:
    own_max_charge_a: float = 100.0
    own_max_discharge_a: float = 120.0
    ramp_a_per_s: float = 25.0  # how fast its power stage can move, up or down
    trust_limits_for_s: float = 0.4  # after this, a limit is stale and means zero
    fall_ramp_a_per_s: float = 80.0  # coming down is allowed to be brisker


class Consumer:
    """A charger or an inverter on the other end of the bus. It wants current; the BMS says how much."""

    def __init__(self, settings: ConsumerSettings | None = None, *, wants_a: float = 100.0) -> None:
        self.s = settings or ConsumerSettings()
        self.wants_a = wants_a  # positive to charge the pack, negative to draw from it
        self.drawing_a = 0.0
        self.heard: Limits | None = None
        self.heard_at = -1e9
        self.refused_s = 0.0  # how long it has sat at zero because nothing was heard

    def hear(self, limits: Limits, clock: float) -> None:
        self.heard = limits
        self.heard_at = clock

    def allowed(self, clock: float) -> float:
        """The ceiling in force right now, in the direction this consumer is working."""
        if self.heard is None or clock - self.heard_at > self.s.trust_limits_for_s:
            return 0.0
        if self.wants_a >= 0:
            return min(self.s.own_max_charge_a, self.heard.charge_current_a)
        return min(self.s.own_max_discharge_a, self.heard.discharge_current_a)

    def step(self, clock: float, seconds: float) -> float:
        """Move towards what it wants, inside what it is allowed, and return the current it draws."""
        ceiling = self.allowed(clock)
        target = min(abs(self.wants_a), ceiling)
        if self.wants_a < 0:
            target = -target
        if ceiling <= 0.0:
            self.refused_s += seconds

        falling = abs(target) < abs(self.drawing_a)
        rate = self.s.fall_ramp_a_per_s if falling else self.s.ramp_a_per_s
        step = rate * seconds
        if target > self.drawing_a:
            self.drawing_a = min(target, self.drawing_a + step)
        else:
            self.drawing_a = max(target, self.drawing_a - step)
        return self.drawing_a


class Reckless(Consumer):
    """A consumer that keeps the last limit it heard for ever.

    Not a straw man: it is what a charger does when nobody wrote the timeout, and it passes every
    test that only ever checks a healthy bus. `tests/test_bus_faults.py` is where it is caught.
    """

    def allowed(self, clock: float) -> float:
        if self.heard is None:
            return 0.0
        if self.wants_a >= 0:
            return min(self.s.own_max_charge_a, self.heard.charge_current_a)
        return min(self.s.own_max_discharge_a, self.heard.discharge_current_a)
