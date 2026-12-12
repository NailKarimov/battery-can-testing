"""What the bus does when it is not healthy, which is the half of CAN worth testing.

These run over whatever link the pass is using, because the whole point is that they are about the
wire rather than about the law: the same lost frame has to have the same consequence in memory, on
python-can and on a real socket.
"""

from __future__ import annotations

import pytest
from support.evidence import amp_seconds, note, step

from battery_lab.bus import BUS_OFF_AT, ERROR_WARNING_AT, Faults, Frame, MemoryBus, Wire
from battery_lab.wire import LIMITS, MEASUREMENTS, decode


def test_a_frame_that_is_sent_is_a_frame_that_arrives(make_rig) -> None:  # type: ignore[no-untyped-def]
    """On a healthy bus, the limit the BMS published is the limit the charger decoded."""
    rig = make_rig(soc=0.5)
    with step("one turn of the loop"):
        rig.step()
        rig.step()
        heard = rig.consumer.heard
        note("published", f"{rig.bms.published.charge_current_a:.1f} A")
        note("heard", f"{heard.charge_current_a:.1f} A" if heard else "nothing")
    assert heard is not None
    assert heard.charge_current_a == pytest.approx(rig.bms.published.charge_current_a, abs=0.1)


def test_a_bus_that_drops_frames_costs_amp_seconds_and_says_how_many(played) -> None:  # type: ignore[no-untyped-def]
    """Losing one frame in seven is survivable, and the suite reports what it cost rather than hiding it."""
    with step("fifteen per cent of frames are lost during a charge near the top"):
        lossy = played("lossy-bus").totals
        clean = played("top-up").totals
        note("frames dropped", str(lossy.frames_dropped))
        amp_seconds("over the published limit, lossy", lossy.over_published_as)
        amp_seconds("over the published limit, clean", clean.over_published_as)
    with step("it costs something"):
        assert lossy.over_published_as > clean.over_published_as
    with step("but no cell is pushed past the line, because the charger still hears often enough"):
        assert lossy.overshoot_mv <= 1
        assert lossy.contactor_ops == 0


def test_silence_is_the_one_bus_fault_that_cannot_be_ridden_out(played) -> None:  # type: ignore[no-untyped-def]
    """When the BMS stops being heard, the only safe reading of the bus is a limit of zero."""
    with step("the bus goes quiet for two and a half minutes"):
        totals = played("quiet-bus").totals
        note("seconds with no limit in force", f"{totals.seconds_without_limits:.0f} s")
        amp_seconds("over the published limit", totals.over_published_as)
    assert totals.seconds_without_limits > 100
    assert totals.overshoot_mv <= 1
    assert totals.contactor_ops == 0


def test_a_transmitter_counts_its_errors_and_takes_itself_off_the_bus() -> None:
    """Eight on the error counter per failed send, a warning at 96, and bus-off at 256."""
    faults = Faults(silence_from=0.0)
    wire = Wire(MemoryBus(), faults)
    with step("send into a bus that is not carrying anything"):
        for index in range(32):
            wire.send(LIMITS.frame_id, b"\x00" * 8, index * 0.01)
        note("transmit error counter", str(faults.transmit_errors))
        assert faults.transmit_errors >= ERROR_WARNING_AT
        assert faults.error_warning
    with step("keep going, and the controller takes itself off the bus"):
        for index in range(32, 64):
            wire.send(LIMITS.frame_id, b"\x00" * 8, index * 0.01)
        note("transmit error counter", str(faults.transmit_errors))
        note("bus off", "yes" if faults.bus_off else "no")
        assert faults.transmit_errors >= BUS_OFF_AT
        assert faults.bus_off


def test_a_node_that_went_bus_off_comes_back_by_itself() -> None:
    """Recovery is automatic after the quiet period, and the error counter starts again from zero."""
    faults = Faults(silence_from=0.0, recovers_after_s=1.0)
    wire = Wire(MemoryBus(), faults)
    for index in range(64):
        wire.send(LIMITS.frame_id, b"\x00" * 8, index * 0.01)
    assert faults.bus_off
    with step("after a second of quiet, the node is allowed back"):
        faults.silence_from = None
        wire.send(LIMITS.frame_id, b"\x00" * 8, 2.0)
        note("bus off", "yes" if faults.bus_off else "no")
        note("transmit error counter", str(faults.transmit_errors))
        assert not faults.bus_off
        assert faults.transmit_errors == 0


def test_the_lower_identifier_wins_the_bus() -> None:
    """Two nodes that start at the same moment do not collide: the smaller identifier goes first."""
    bus = MemoryBus()
    with step("the charger and the BMS both send at the same instant"):
        bus.send(Frame(0x351, b"\x01" * 8, 1.0))  # the BMS
        bus.send(Frame(0x305, b"\x02" * 8, 1.0))  # the charger, lower identifier
        order = [f"{frame.frame_id:#05x}" for frame in bus.drain(1.0)]
        note("order on the wire", " then ".join(order))
    assert order == ["0x305", "0x351"]


def test_every_frame_the_bms_sends_decodes_to_what_the_pack_was_doing(make_rig) -> None:  # type: ignore[no-untyped-def]
    """The measurements frame carries the pack's real voltage and current, not a rounded guess."""
    rig = make_rig(soc=0.6, wants_a=80.0)
    for _ in range(200):
        rig.step()
    with step("read the measurements frame off the wire"):
        frames = {frame.frame_id: frame for frame in rig.wire.link.sent}
        values = decode(MEASUREMENTS, frames[MEASUREMENTS.frame_id].data)
        note("pack voltage on the wire", f"{values['PackVoltage']:.2f} V")
        note("pack current on the wire", f"{values['PackCurrent']:.1f} A")
    assert values["PackVoltage"] == pytest.approx(rig.pack.voltage(), abs=0.5)
    assert values["PackCurrent"] == pytest.approx(rig.pack.current_a, abs=2.0)
