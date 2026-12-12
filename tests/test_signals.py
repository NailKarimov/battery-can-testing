"""Eight bytes in, eight bytes out — held against the library that reads the same DBC.

`battery_lab.wire` lays signals into frames by hand. `cantools` does it from `dbc/battery.dbc`.
Neither is checking itself here: each is the other's oracle, and the two byte orders, the scales,
the offsets and the sign bit are exactly where this kind of code goes wrong.
"""

from __future__ import annotations

from typing import cast

import cantools
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from support.evidence import note, step

from battery_lab import wire

pytestmark = pytest.mark.once

DB = cast("cantools.database.can.Database", cantools.database.load_file("dbc/battery.dbc"))
MESSAGES = {message.name: message for message in wire.MESSAGES}


def raw_range(signal: wire.Signal) -> tuple[int, int]:
    if signal.signed:
        return -(1 << (signal.length - 1)), (1 << (signal.length - 1)) - 1
    return 0, (1 << signal.length) - 1


@pytest.mark.parametrize("name", list(MESSAGES))
def test_every_message_is_laid_out_exactly_as_the_dbc_says(name: str) -> None:
    """Each message encodes to the same bytes as cantools does from the published DBC."""
    message = MESSAGES[name]
    theirs = DB.get_message_by_frame_id(message.frame_id)
    with step(f"{name}: encode the same values both ways"):
        values = {}
        for index, signal in enumerate(message.signals):
            low, high = raw_range(signal)
            raw = low + (index + 1) * 7919 % max(1, high - low)
            values[signal.name] = raw * signal.scale + signal.offset
        mine = wire.encode(message, values)
        note("by hand", mine.hex(" "))
        note("by cantools", theirs.encode(values, scaling=True, strict=False).hex(" "))
        assert mine == theirs.encode(values, scaling=True, strict=False)
    with step("and decoding my own bytes gives the values back"):
        back = wire.decode(message, mine)
        for signal in message.signals:
            assert back[signal.name] == pytest.approx(values[signal.name], abs=signal.scale)


@pytest.mark.parametrize("name", list(MESSAGES))
@settings(max_examples=120, deadline=None)
@given(data=st.data())
def test_the_two_agree_on_values_nobody_would_think_to_try(name: str, data: st.DataObject) -> None:
    """Over generated values, including the extremes of every signal, the two layouts never differ."""
    message = MESSAGES[name]
    theirs = DB.get_message_by_frame_id(message.frame_id)
    values = {}
    for signal in message.signals:
        low, high = raw_range(signal)
        raw = data.draw(st.integers(min_value=low, max_value=high))
        values[signal.name] = raw * signal.scale + signal.offset
    assert wire.encode(message, values) == theirs.encode(values, scaling=True, strict=False)
    mine = wire.decode(message, wire.encode(message, values))
    theirs_back = theirs.decode(theirs.encode(values, scaling=True, strict=False), scaling=True)
    assert isinstance(theirs_back, dict)
    for key, value in mine.items():
        assert value == pytest.approx(float(cast(float, theirs_back[key])), abs=1e-6)


def test_a_signal_written_the_other_way_round_lands_in_different_bytes() -> None:
    """Motorola and Intel put the same number in different places, which is the whole hazard."""
    with step("the alarm flags are big-endian; the charge limit is little-endian"):
        motorola = wire.encode(wire.ALARMS, {"AlarmFlags": 0x1234})
        intel = wire.encode(wire.LIMITS, {"ChargeVoltageLimit": 0x1234 * 0.1})
        note("0x1234 big-endian", motorola.hex(" "))
        note("0x1234 little-endian", intel.hex(" "))
        assert motorola[:2] == b"\x12\x34"
        assert intel[:2] == b"\x34\x12"
    with step("and each reads back as what was written"):
        assert wire.decode(wire.ALARMS, motorola)["AlarmFlags"] == 0x1234
        assert wire.decode(wire.LIMITS, intel)["ChargeVoltageLimit"] == pytest.approx(0x1234 * 0.1)


def test_a_negative_current_survives_the_wire() -> None:
    """A discharge is a negative number in a signed signal, and comes back negative."""
    with step("the pack is giving 123.4 A"):
        data = wire.encode(wire.MEASUREMENTS, {"PackCurrent": -123.4})
        note("on the wire", data.hex(" "))
        back = wire.decode(wire.MEASUREMENTS, data)["PackCurrent"]
        note("read back", f"{back:.1f} A")
        assert back == pytest.approx(-123.4, abs=0.05)


def test_a_temperature_in_kelvin_comes_back_in_degrees() -> None:
    """The cell detail message sends kelvin, as plenty of real packs do; the offset undoes it."""
    with step("minus twelve degrees goes out as 261"):
        data = wire.encode(wire.CELL_DETAIL, {"MinCellTemperature": -12})
        note("raw", str(int.from_bytes(data[4:6], "little")))
        assert int.from_bytes(data[4:6], "little") == 261
        assert wire.decode(wire.CELL_DETAIL, data)["MinCellTemperature"] == pytest.approx(-12)


def test_a_frame_of_the_wrong_length_is_refused_rather_than_guessed_at() -> None:
    """Seven bytes where eight are expected is an error, not six good signals and a shrug."""
    with pytest.raises(ValueError, match="8 bytes"):
        wire.decode(wire.LIMITS, b"\x00" * 7)


def test_a_value_too_big_for_its_signal_is_clipped_not_wrapped() -> None:
    """A limit of 900 A cannot fit, and must not come back as a small negative number."""
    with step("ask for 9000 A in a signal that holds 3276.7"):
        data = wire.encode(wire.LIMITS, {"ChargeCurrentLimit": 9000.0})
        back = wire.decode(wire.LIMITS, data)["ChargeCurrentLimit"]
        note("read back", f"{back:.1f} A")
        assert back > 3000
