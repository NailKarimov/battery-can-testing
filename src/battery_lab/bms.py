"""The BMS: the first of the two things under test.

Its whole job is to keep every cell inside the window the datasheet allows, using two levers that
are nothing alike. The slow one is a pair of numbers it publishes a few times a second — how much
current the pack will accept and how much it will give — which somebody else out on the bus may or
may not honour promptly. The fast one is the contactor, which always works and is always wrong:
opening it protects the cells and stops the house.

The gap between those levers is where this project lives. A limit published at the moment a cell
reaches its ceiling arrives too late by construction: it travels for one bus cycle, and the charger
needs time to wind the current down. So the limit has to start falling well before the ceiling, by
a margin paid for in time and in current — and every millivolt of overshoot after that is the
measurement this suite reports.

One thing this class deliberately does *not* do is smooth its own limits. An early version had a
slew limiter to damp an oscillation between the taper and the charger; measurement found no
oscillation to damp, and the reason is worth knowing — the taper reads the terminal voltage, which
already contains the current times the internal resistance, so less current lowers the voltage it
is reacting to and the loop damps itself. The limiter went; finding BC-3 has the numbers.
"""

from __future__ import annotations

from dataclasses import dataclass

CELL_COUNT = 16


@dataclass(frozen=True)
class Reading:
    """What the BMS's own sensors say. Everything it knows comes through here."""

    clock: float
    pack_v: float
    current_a: float
    cell_max_v: float
    cell_min_v: float
    max_temp_c: float
    min_temp_c: float
    soc: float
    age_s: float = 0.0  # how old this measurement is; a stale one is not a measurement


FLAG_CHARGE_TAPER = 1 << 0
FLAG_CELL_HIGH = 1 << 1
FLAG_CELL_LOW = 1 << 2
FLAG_TEMP_HIGH = 1 << 3
FLAG_TEMP_LOW_CHARGE = 1 << 4
FLAG_OVER_CURRENT = 1 << 5
FLAG_FAULT = 1 << 6
FLAG_SENSORS_STALE = 1 << 7

FLAG_NAMES = {
    FLAG_CHARGE_TAPER: "charge tapering",
    FLAG_CELL_HIGH: "a cell is high",
    FLAG_CELL_LOW: "a cell is low",
    FLAG_TEMP_HIGH: "too warm",
    FLAG_TEMP_LOW_CHARGE: "too cold to charge",
    FLAG_OVER_CURRENT: "over current",
    FLAG_FAULT: "fault: contactor open",
    FLAG_SENSORS_STALE: "sensors stale",
}


@dataclass(frozen=True)
class Limits:
    """What the BMS publishes: two currents, a voltage ceiling, and why.

    These are the numbers the rest of the system has to obey. They are a promise about the battery,
    not a request: a charger that exceeds them damages cells that cost more than the charger.
    """

    charge_voltage_v: float
    charge_current_a: float
    discharge_current_a: float
    soc_pct: float
    flags: int
    why: str = ""

    def says(self, flag: int) -> bool:
        return bool(self.flags & flag)


@dataclass
class Settings:
    """Every number the BMS reasons with, in one place, so a test can move one and watch."""

    cell_max_v: float = 3.650  # hard ceiling: above this the contactor opens
    cell_full_v: float = 3.550  # the charge current is zero here, a margin below the ceiling
    cell_taper_v: float = 3.400  # tapering starts here
    cell_low_v: float = 2.900  # discharge tapering starts here
    cell_empty_v: float = 2.600  # and reaches zero here, a margin above the floor: finding BC-2
    cell_min_v: float = 2.500  # hard floor
    temp_max_c: float = 55.0
    temp_derate_c: float = 45.0
    temp_min_charge_c: float = 0.0  # lithium iron phosphate must not be charged below freezing
    max_charge_a: float = 100.0
    max_discharge_a: float = 150.0
    over_current_a: float = 180.0
    stale_after_s: float = 0.5
    recover_cell_v: float = 3.450  # the cell has to come back down this far after a high fault
    recover_hold_s: float = 5.0  # and stay there this long
    retries_before_lockout: int = 3  # see finding BC-1: a contactor is not a fuse
    lockout_s: float = 300.0  # after that many trips in a row, stay open and let a human look
    settled_s: float = 60.0  # this long without a trip and the count starts again
    contactor_min_closed_s: float = 2.0
    publish_every_s: float = 0.1


class Bms:
    """The battery management system under test."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.s = settings or Settings()
        self.fault = ""  # the latched reason the contactor is open, or empty
        self.contactor_closed = True
        self.published: Limits | None = None
        self.last_publish_s = -1e9
        self._recover_since: float | None = None
        self._closed_since = 0.0
        self.trips = 0  # faults in a row, without a settled period between them
        self.locked_until: float | None = None
        self._healthy_since: float | None = None

    # ---- the law ---------------------------------------------------------------------------------

    def _ceiling(self, reading: Reading) -> tuple[float, int, str]:
        """How much charge current the pack will accept, and why that number and not a bigger one."""
        s = self.s
        flags = 0
        if reading.cell_max_v >= s.cell_full_v:
            return 0.0, flags | FLAG_CELL_HIGH | FLAG_CHARGE_TAPER, "a cell is full"
        if reading.min_temp_c < s.temp_min_charge_c:
            return 0.0, flags | FLAG_TEMP_LOW_CHARGE, "too cold to charge at all"

        allowed = s.max_charge_a
        why = "the pack will take everything on offer"
        if reading.cell_max_v > s.cell_taper_v:
            # Linear from the full current at the taper voltage to nothing at the full voltage.
            span = s.cell_full_v - s.cell_taper_v
            share = (s.cell_full_v - reading.cell_max_v) / span
            allowed = s.max_charge_a * share
            flags |= FLAG_CHARGE_TAPER
            why = "tapering: the fullest cell is near its ceiling"
        if reading.max_temp_c > s.temp_derate_c:
            span = s.temp_max_c - s.temp_derate_c
            share = max(0.0, (s.temp_max_c - reading.max_temp_c) / span)
            warm = s.max_charge_a * share
            if warm < allowed:
                allowed, why = warm, "derating: the pack is warm"
            flags |= FLAG_TEMP_HIGH
        return allowed, flags, why

    def _floor(self, reading: Reading) -> tuple[float, int]:
        """How much current the pack will give. The same shape, mirrored."""
        s = self.s
        flags = 0
        if reading.cell_min_v <= s.cell_low_v:
            # Below the empty line the share goes negative, and a negative limit on a bus means
            # whatever the reader guesses it means. This clamp is the one that is actually reached.
            share = max(0.0, (reading.cell_min_v - s.cell_empty_v) / (s.cell_low_v - s.cell_empty_v))
            flags |= FLAG_CELL_LOW
            return s.max_discharge_a * share, flags
        allowed = s.max_discharge_a
        if reading.max_temp_c > s.temp_derate_c:
            span = s.temp_max_c - s.temp_derate_c
            allowed *= max(0.0, (s.temp_max_c - reading.max_temp_c) / span)
            flags |= FLAG_TEMP_HIGH
        return allowed, flags

    def _hard_faults(self, reading: Reading) -> str:
        """The conditions that are past arguing about. Any one of them opens the contactor."""
        s = self.s
        if reading.age_s > s.stale_after_s:
            return "the sensors have gone quiet"
        if reading.cell_max_v >= s.cell_max_v:
            return "a cell is over its ceiling"
        if reading.cell_min_v <= s.cell_min_v:
            return "a cell is under its floor"
        if reading.max_temp_c >= s.temp_max_c:
            return "the pack is too hot"
        if abs(reading.current_a) >= s.over_current_a:
            return "more current than the pack is rated for"
        return ""

    def decide(self, reading: Reading) -> Limits:
        """One turn of the loop: look at the pack, set the contactor, and publish the limits."""
        s = self.s
        fault = self._hard_faults(reading)
        if fault and not self.fault:
            self.fault = fault
            self.trips += 1
            self._healthy_since = None
            if self.trips >= s.retries_before_lockout:
                self.locked_until = reading.clock + s.lockout_s
        if self.fault:
            self.contactor_closed = False
            self._closed_since = 0.0
            if self._can_recover(reading):
                self.fault = ""
                self.contactor_closed = True
            flags = FLAG_FAULT | (FLAG_SENSORS_STALE if reading.age_s > s.stale_after_s else 0)
            return self._publish(
                Limits(0.0, 0.0, 0.0, reading.soc * 100.0, flags, self.fault or "recovered"), reading.clock
            )

        self._settle(reading)
        charge, charge_flags, why = self._ceiling(reading)
        discharge, discharge_flags = self._floor(reading)
        if abs(reading.current_a) > s.max_discharge_a:
            charge_flags |= FLAG_OVER_CURRENT
        self.contactor_closed = True
        return self._publish(
            Limits(
                charge_voltage_v=s.cell_full_v * CELL_COUNT,
                charge_current_a=charge,
                discharge_current_a=discharge,
                soc_pct=reading.soc * 100.0,
                flags=charge_flags | discharge_flags,
                why=why,
            ),
            reading.clock,
        )

    def _can_recover(self, reading: Reading) -> bool:
        """A latched fault clears only after the pack has been well inside its window for a while.

        And not at all while the BMS is locked out. Closing a contactor into a fault that has not
        gone away is how a healthy battery ends up with a welded contactor: see finding BC-1.
        """
        s = self.s
        if self.locked_until is not None:
            if reading.clock < self.locked_until:
                return False
            self.locked_until = None
            self.trips = 0
        calm = (
            reading.age_s <= s.stale_after_s
            and reading.cell_max_v <= s.recover_cell_v
            and reading.cell_min_v >= s.cell_low_v
            and reading.max_temp_c <= s.temp_derate_c
        )
        if not calm:
            self._recover_since = None
            return False
        if self._recover_since is None:
            self._recover_since = reading.clock
        return reading.clock - self._recover_since >= s.recover_hold_s

    def _settle(self, reading: Reading) -> None:
        """A spell with nothing wrong forgives the trips that came before it."""
        if self._healthy_since is None:
            self._healthy_since = reading.clock
        elif reading.clock - self._healthy_since >= self.s.settled_s:
            self.trips = 0

    def _publish(self, limits: Limits, clock: float) -> Limits:
        self.published = limits
        self.last_publish_s = clock
        return limits

    # ---- what the pack-facing loop needs ------------------------------------------------------

    def flags_of(self, limits: Limits) -> list[str]:
        return [name for bit, name in FLAG_NAMES.items() if limits.flags & bit]
