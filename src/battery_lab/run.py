"""One run: a pack, a BMS, a consumer and a wire, stepped together and measured.

The suite does not ask whether a flag was set. It runs a whole charge or a whole fault and asks
three questions afterwards, all of them in units an engineer would defend:

* **amp-seconds over the limit** — how much current flowed that the BMS had already forbidden.
  Measured twice: against what the BMS had published (which includes the time the bus took) and
  against what the consumer had actually heard (which is the consumer's own obedience). The gap
  between the two numbers is the price of the wire.
* **millivolts of overshoot** — how far past its own "full" line the fullest cell was pushed.
* **contactor operations** — how often the only part that can physically stop the current had to.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .bms import Bms, Limits, Reading, Settings
from .bus import Faults, Wire, open_link
from .consumer import Consumer, ConsumerSettings
from .pack import Pack
from .wire import ALARMS, CELL_DETAIL, CONSUMER_STATUS, LIMITS, MEASUREMENTS, SOC, decode, encode

TICK_S = 0.02


@dataclass
class Totals:
    """What a run cost, in the units of the thing that can be damaged."""

    seconds: float = 0.0
    energy_in_wh: float = 0.0
    energy_out_wh: float = 0.0
    over_published_as: float = 0.0
    over_heard_as: float = 0.0
    peak_cell_v: float = 0.0
    lowest_cell_v: float = 9.0
    peak_temp_c: float = -99.0
    overshoot_mv: float = 0.0
    contactor_ops: int = 0
    faults: list[str] = field(default_factory=list)
    frames_sent: int = 0
    frames_dropped: int = 0
    seconds_without_limits: float = 0.0


@dataclass
class Tick:
    at: float
    cell_max_v: float
    cell_min_v: float
    temp_c: float
    current_a: float
    published_a: float
    heard_a: float
    soc: float
    contactor: bool
    flags: int
    why: str


@dataclass
class Trace:
    name: str
    ticks: list[Tick]
    totals: Totals
    link: str


@dataclass
class Rig:
    """Everything a run needs, built once so a test can reach into any part of it."""

    pack: Pack
    bms: Bms
    consumer: Consumer
    wire: Wire
    clock: float = 0.0
    totals: Totals = field(default_factory=Totals)
    last_reading_at: float = 0.0
    sensors_quiet_from: float | None = None

    def reading(self) -> Reading:
        """What the BMS's sensors report. They can go quiet, which is a fault of its own."""
        age = 0.0
        if self.sensors_quiet_from is not None and self.clock >= self.sensors_quiet_from:
            age = self.clock - self.sensors_quiet_from
        pack = self.pack
        return Reading(
            clock=self.clock,
            pack_v=pack.voltage(),
            current_a=pack.current_a,
            cell_max_v=pack.max_cell_v(),
            cell_min_v=pack.min_cell_v(),
            max_temp_c=pack.max_temperature_c(),
            min_temp_c=min(cell.temperature_c for cell in pack.cells),
            soc=pack.soc(),
            age_s=age,
        )

    # ---- the five lines that are the whole system --------------------------------------------

    def step(self, seconds: float = TICK_S) -> Tick:
        reading = self.reading()
        limits = self.bms.decide(reading)
        self._publish(limits, reading)
        self._listen()
        current = self.consumer.step(self.clock, seconds)
        self.pack.contactor.set(self.bms.contactor_closed)
        self.pack.offer(current)
        self.pack.advance(seconds)
        self.clock += seconds
        return self._measure(limits, reading, current, seconds)

    def _publish(self, limits: Limits, reading: Reading) -> None:
        """The BMS talks on a cycle, not every tick — a real one sends at 10 Hz and no faster."""
        if self.clock - getattr(self, "_last_sent", -1e9) < self.bms.s.publish_every_s:
            return
        self._last_sent = self.clock
        sent = self.wire.send(
            LIMITS.frame_id,
            encode(
                LIMITS,
                {
                    "ChargeVoltageLimit": limits.charge_voltage_v,
                    "ChargeCurrentLimit": limits.charge_current_a,
                    "DischargeCurrentLimit": limits.discharge_current_a,
                    "DischargeVoltageLimit": 2.8 * 16,
                },
            ),
            self.clock,
        )
        self.totals.frames_sent += 1 if sent else 0
        self.totals.frames_dropped += 0 if sent else 1
        self.wire.send(
            MEASUREMENTS.frame_id,
            encode(
                MEASUREMENTS,
                {
                    "PackVoltage": reading.pack_v,
                    "PackCurrent": reading.current_a,
                    "PackTemperature": reading.max_temp_c,
                },
            ),
            self.clock,
        )
        self.wire.send(SOC.frame_id, encode(SOC, {"StateOfCharge": limits.soc_pct, "StateOfHealth": 100}), self.clock)
        self.wire.send(
            ALARMS.frame_id,
            encode(
                ALARMS,
                {
                    "AlarmFlags": limits.flags,
                    "WarningFlags": 0,
                    "ContactorClosed": 1 if self.bms.contactor_closed else 0,
                },
            ),
            self.clock,
        )
        self.wire.send(
            CELL_DETAIL.frame_id,
            encode(
                CELL_DETAIL,
                {
                    "MinCellVoltage": reading.cell_min_v,
                    "MaxCellVoltage": reading.cell_max_v,
                    "MinCellTemperature": reading.min_temp_c,
                    "MaxCellTemperature": reading.max_temp_c,
                },
            ),
            self.clock,
        )

    def _listen(self) -> None:
        """The consumer hears whatever arrived, and tells the bus what it is doing."""
        for frame in self.wire.drain(self.clock):
            if frame.frame_id != LIMITS.frame_id:
                continue
            values = decode(LIMITS, frame.data)
            self.consumer.hear(
                Limits(
                    charge_voltage_v=values["ChargeVoltageLimit"],
                    charge_current_a=values["ChargeCurrentLimit"],
                    discharge_current_a=values["DischargeCurrentLimit"],
                    soc_pct=0.0,
                    flags=0,
                ),
                self.clock,
            )
        age_ms = min(65535, int((self.clock - self.consumer.heard_at) * 1000)) if self.consumer.heard else 65535
        self.wire.send(
            CONSUMER_STATUS.frame_id,
            encode(
                CONSUMER_STATUS,
                {
                    "RequestedCurrent": self.consumer.wants_a,
                    "ActualCurrent": self.consumer.drawing_a,
                    "LimitsHeardAgeMs": age_ms,
                },
            ),
            self.clock,
        )

    def _measure(self, limits: Limits, reading: Reading, current: float, seconds: float) -> Tick:
        totals = self.totals
        drawn = abs(self.pack.current_a)
        published = limits.charge_current_a if current >= 0 else limits.discharge_current_a
        heard = self.consumer.allowed(self.clock)
        if drawn > published + 1e-9:
            totals.over_published_as += (drawn - published) * seconds
        if drawn > abs(heard) + 1e-9:
            totals.over_heard_as += (drawn - abs(heard)) * seconds
        totals.peak_cell_v = max(totals.peak_cell_v, reading.cell_max_v)
        totals.lowest_cell_v = min(totals.lowest_cell_v, reading.cell_min_v)
        totals.peak_temp_c = max(totals.peak_temp_c, reading.max_temp_c)
        totals.overshoot_mv = max(0.0, (totals.peak_cell_v - self.bms.s.cell_full_v) * 1000.0)
        totals.seconds = self.clock
        totals.energy_in_wh = self.pack.energy_in_wh
        totals.energy_out_wh = self.pack.energy_out_wh
        totals.contactor_ops = self.pack.contactor.operations
        totals.frames_dropped = self.wire.faults.dropped
        if self.consumer.allowed(self.clock) <= 0 and self.consumer.wants_a != 0:
            totals.seconds_without_limits += seconds
        if self.bms.fault and self.bms.fault not in totals.faults:
            totals.faults.append(self.bms.fault)
        return Tick(
            at=self.clock,
            cell_max_v=reading.cell_max_v,
            cell_min_v=reading.cell_min_v,
            temp_c=reading.max_temp_c,
            current_a=self.pack.current_a,
            published_a=published,
            heard_a=heard,
            soc=reading.soc,
            contactor=self.bms.contactor_closed,
            flags=limits.flags,
            why=limits.why or self.bms.fault,
        )


def build(
    *,
    soc: float = 0.5,
    ambient_c: float = 25.0,
    wants_a: float = 100.0,
    spread: float = 0.015,
    settings: Settings | None = None,
    consumer: Consumer | None = None,
    faults: Faults | None = None,
    link: str | None = None,
) -> Rig:
    pack = Pack.build(soc=soc, ambient_c=ambient_c, spread=spread)
    return Rig(
        pack=pack,
        bms=Bms(settings),
        consumer=consumer or Consumer(ConsumerSettings(), wants_a=wants_a),
        wire=Wire(open_link(link), faults),
    )


def run(rig: Rig, seconds: float, *, every: Callable[[Rig], None] | None = None, sample_s: float = 1.0) -> Trace:
    """Step a rig for a while and keep a sample of what happened, for the charts and the page."""
    ticks: list[Tick] = []
    next_sample = 0.0
    end = rig.clock + seconds
    while rig.clock < end:
        tick = rig.step()
        if every is not None:
            every(rig)
        if tick.at >= next_sample:
            ticks.append(tick)
            next_sample = tick.at + sample_s
    return Trace(name="run", ticks=ticks, totals=rig.totals, link=rig.wire.name)
