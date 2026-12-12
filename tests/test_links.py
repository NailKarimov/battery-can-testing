"""Three wires, one result.

The behaviour suites run over the memory link because a pack does not care how its numbers
travelled. That is a claim, and this file is where it is paid for: the same charge is played
through all three links inside one run, and the decisions and the energy are compared.

The `vcan` link needs a SocketCAN interface. Where there is none the test says so and skips, which
is honest; CI creates one, so the claim is checked for real on every push.
"""

from __future__ import annotations

import pytest
from support.can_tools import vcan_is_up
from support.evidence import note, step

from battery_lab.bus import PythonCanBus, Wire
from battery_lab.run import build, run

pytestmark = pytest.mark.once

SECONDS = 120.0


def play_over(link: str) -> tuple[list[float], float, float]:
    """The same top-up over one link: every published limit, the energy in, and the final cell."""
    rig = build(soc=0.90, wants_a=100.0, link=link)
    try:
        trace = run(rig, SECONDS, sample_s=1.0)
        return (
            [round(tick.published_a, 6) for tick in trace.ticks],
            round(rig.pack.energy_in_wh, 6),
            round(rig.pack.max_cell_v(), 6),
        )
    finally:
        rig.wire.close()


def test_the_memory_link_and_python_can_agree_decision_for_decision() -> None:
    """Replayed over python-can's own bus, the same charge produces the same numbers."""
    with step("play two minutes of a top-up over the memory link"):
        memory = play_over("memory")
        note("published limits sampled", str(len(memory[0])))
        note("into the pack", f"{memory[1]:.1f} Wh")
    with step("and the same two minutes over python-can"):
        virtual = play_over("virtual")
        note("into the pack", f"{virtual[1]:.1f} Wh")
    with step("every sampled limit is identical, and so is the energy"):
        assert virtual[0] == memory[0]
        assert virtual[1] == memory[1]
        assert virtual[2] == memory[2]


def test_a_real_socketcan_interface_carries_the_same_charge() -> None:
    """Over a kernel vcan interface, the frames are real and the result is unchanged."""
    if not vcan_is_up():
        pytest.skip("no vcan interface here: sudo ip link add dev vcan0 type vcan && sudo ip link set up vcan0")
    with step("play the same two minutes over SocketCAN"):
        memory = play_over("memory")
        real = play_over("vcan")
        note("into the pack, memory", f"{memory[1]:.1f} Wh")
        note("into the pack, vcan", f"{real[1]:.1f} Wh")
    assert real[0] == memory[0]
    assert real[1] == memory[1]


def test_python_can_really_carries_the_bytes_we_think_it_does() -> None:
    """What goes into python-can comes back out of python-can, byte for byte and identifier intact."""
    bus = PythonCanBus("virtual", channel="battery-lab-test")
    wire = Wire(bus)
    try:
        with step("send a limits frame and read it back off the bus"):
            payload = bytes([0x38, 0x02, 0xE8, 0x03, 0x18, 0xFC, 0xC0, 0x01])
            wire.send(0x351, payload, 0.0)
            got = wire.drain(0.0)
            note("sent", payload.hex(" "))
            note("received", got[0].data.hex(" ") if got else "nothing")
        assert len(got) == 1
        assert got[0].frame_id == 0x351
        assert got[0].data == payload
    finally:
        wire.close()
