"""Signals in and out of eight bytes, written from the DBC by hand.

Every CAN project ends up with this code, and every CAN project gets it wrong at least once: a
scale forgotten, a signed value read as unsigned, a sixteen-bit number assembled the wrong way
round. It is worth writing by hand precisely because it is worth testing — `cantools`, which reads
the same `dbc/battery.dbc`, is the oracle, and `tests/test_signals.py` holds the two against each
other over every message and a few thousand generated values.

Two bit orders live here. Intel (little endian) counts up from the start bit; Motorola (big endian)
counts down from it, wrapping to the top of the next byte, which is the sawtooth that makes people
reach for a diagram. `BMS_Alarms` and `CONSUMER_Status` are Motorola on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass

DBC_PATH = "dbc/battery.dbc"


@dataclass(frozen=True)
class Signal:
    name: str
    start: int
    length: int
    big_endian: bool
    signed: bool
    scale: float
    offset: float
    unit: str = ""


@dataclass(frozen=True)
class Message:
    name: str
    frame_id: int
    length: int
    cycle_ms: int
    signals: tuple[Signal, ...]

    def signal(self, name: str) -> Signal:
        for signal in self.signals:
            if signal.name == name:
                return signal
        raise KeyError(name)  # pragma: no cover - a typo in a test, not a behaviour


LIMITS = Message(
    "BMS_Limits",
    0x351,
    8,
    100,
    (
        Signal("ChargeVoltageLimit", 0, 16, False, False, 0.1, 0, "V"),
        Signal("ChargeCurrentLimit", 16, 16, False, True, 0.1, 0, "A"),
        Signal("DischargeCurrentLimit", 32, 16, False, True, 0.1, 0, "A"),
        Signal("DischargeVoltageLimit", 48, 16, False, False, 0.1, 0, "V"),
    ),
)

SOC = Message(
    "BMS_Soc",
    0x355,
    8,
    1000,
    (
        Signal("StateOfCharge", 0, 16, False, False, 1, 0, "%"),
        Signal("StateOfHealth", 16, 16, False, False, 1, 0, "%"),
    ),
)

MEASUREMENTS = Message(
    "BMS_Measurements",
    0x356,
    8,
    100,
    (
        Signal("PackVoltage", 0, 16, False, False, 0.01, 0, "V"),
        Signal("PackCurrent", 16, 16, False, True, 0.1, 0, "A"),
        Signal("PackTemperature", 32, 16, False, True, 0.1, 0, "degC"),
    ),
)

ALARMS = Message(
    "BMS_Alarms",
    0x359,
    8,
    1000,
    (
        Signal("AlarmFlags", 7, 16, True, False, 1, 0),
        Signal("WarningFlags", 23, 16, True, False, 1, 0),
        Signal("ContactorClosed", 39, 1, True, False, 1, 0),
    ),
)

CELL_DETAIL = Message(
    "BMS_CellDetail",
    0x373,
    8,
    1000,
    (
        Signal("MinCellVoltage", 0, 16, False, False, 0.001, 0, "V"),
        Signal("MaxCellVoltage", 16, 16, False, False, 0.001, 0, "V"),
        Signal("MinCellTemperature", 32, 16, False, False, 1, -273, "degC"),
        Signal("MaxCellTemperature", 48, 16, False, False, 1, -273, "degC"),
    ),
)

CONSUMER_STATUS = Message(
    "CONSUMER_Status",
    0x305,
    8,
    100,
    (
        Signal("RequestedCurrent", 7, 16, True, True, 0.1, 0, "A"),
        Signal("ActualCurrent", 23, 16, True, True, 0.1, 0, "A"),
        Signal("LimitsHeardAgeMs", 39, 16, True, False, 1, 0, "ms"),
    ),
)

MESSAGES: tuple[Message, ...] = (LIMITS, SOC, MEASUREMENTS, ALARMS, CELL_DETAIL, CONSUMER_STATUS)
BY_ID = {message.frame_id: message for message in MESSAGES}


# ---- where a signal's bits live ------------------------------------------------------------------


def _positions(signal: Signal) -> list[int]:
    """The absolute bit positions this signal occupies, least significant bit of the value first.

    An absolute position n means bit (n % 8) of byte (n // 8), counting bit 0 as the least
    significant — which is how the wire sees it, whichever way the DBC chose to count.
    """
    if not signal.big_endian:
        return [signal.start + index for index in range(signal.length)]
    # Motorola: the start bit is the most significant, and the numbering walks 7..0 inside each
    # byte before dropping to the next one. Convert to that sawtooth and walk it forwards.
    byte, bit = divmod(signal.start, 8)
    sequential = byte * 8 + (7 - bit)
    out = []
    for index in range(signal.length):
        seq = sequential + index
        out.append((seq // 8) * 8 + (7 - seq % 8))
    return list(reversed(out))  # the last bit written is the least significant


def _raw_of(signal: Signal, physical: float) -> int:
    raw = round((physical - signal.offset) / signal.scale)
    if signal.signed:
        span = 1 << (signal.length - 1)
        raw = max(-span, min(span - 1, raw))
        return raw & ((1 << signal.length) - 1)
    return max(0, min((1 << signal.length) - 1, raw))


def _physical_of(signal: Signal, raw: int) -> float:
    if signal.signed and raw >= (1 << (signal.length - 1)):
        raw -= 1 << signal.length
    return raw * signal.scale + signal.offset


def encode(message: Message, values: dict[str, float]) -> bytes:
    """Lay the named signals into the frame's bytes. Anything not named stays zero."""
    data = bytearray(message.length)
    for name, physical in values.items():
        signal = message.signal(name)
        raw = _raw_of(signal, physical)
        for index, position in enumerate(_positions(signal)):
            if raw >> index & 1:
                data[position // 8] |= 1 << (position % 8)
    return bytes(data)


def decode(message: Message, data: bytes) -> dict[str, float]:
    """Read every signal of the frame back out, in the units the DBC gives them."""
    if len(data) != message.length:
        raise ValueError(f"{message.name} is {message.length} bytes, got {len(data)}")
    out: dict[str, float] = {}
    for signal in message.signals:
        raw = 0
        for index, position in enumerate(_positions(signal)):
            if data[position // 8] >> (position % 8) & 1:
                raw |= 1 << index
        out[signal.name] = _physical_of(signal, raw)
    return out
