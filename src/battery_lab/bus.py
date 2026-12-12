"""The wire between the two: three of them, and the ways a wire misbehaves.

The same tests run over all three links, because a control law that works in memory and fails on a
socket was never tested — it was simulated. From cheapest to most real:

* `memory` — frames in a Python list. Instant, deterministic, and where the behaviour tests live.
* `virtual` — python-can's own virtual bus: the real library, its real framing, no kernel.
* `vcan` — SocketCAN on Linux. Real frames through the real network stack, which is what a
  `candump` on a bench would show. Needs `sudo ip link add dev vcan0 type vcan`; CI does that, and
  the tests skip rather than fail where the interface does not exist.

On top of any of them sits `Faults`, because the interesting half of CAN is what happens when the
bus is not healthy: frames lost, a node gone quiet, a transmitter counting its way to bus-off.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, field
from typing import Protocol

BITRATE = 500_000
FRAME_BITS = 111  # a standard 8-byte frame with stuffing, near enough
FRAME_TIME_S = FRAME_BITS / BITRATE

# A CAN controller counts its transmit errors; at 256 it takes itself off the bus and stops
# talking until it has seen the bus quiet for a while. ISO 11898-1 calls these the error states.
BUS_OFF_AT = 256
ERROR_WARNING_AT = 96


@dataclass
class Frame:
    frame_id: int
    data: bytes
    at: float = 0.0

    def __len__(self) -> int:  # pragma: no cover - convenience in reports
        return len(self.data)


class Link(Protocol):
    """What every transport has to offer. Four verbs, no more."""

    name: str

    def send(self, frame: Frame) -> None: ...

    def drain(self, now: float) -> list[Frame]: ...

    def close(self) -> None: ...


class MemoryBus:
    """Frames in a list. Arbitration is modelled: the lower identifier goes first."""

    name = "memory"

    def __init__(self) -> None:
        self.queued: list[Frame] = []
        self.sent: list[Frame] = []

    def send(self, frame: Frame) -> None:
        self.queued.append(frame)
        self.sent.append(frame)

    def drain(self, now: float) -> list[Frame]:
        """Everything queued since the last turn, in the order the bus would have carried it.

        Two nodes that start at once do not collide on CAN: the one with the lower identifier wins
        the arbitration and the other waits for the next frame slot.
        """
        out = sorted(self.queued, key=lambda frame: (frame.at, frame.frame_id))
        for index, frame in enumerate(out):
            frame.at = max(frame.at, now) + index * FRAME_TIME_S
        self.queued = []
        return out

    def close(self) -> None:
        self.queued = []


class PythonCanBus:
    """python-can's own bus: the library everybody actually uses, on its virtual or vcan backend."""

    def __init__(self, interface: str = "virtual", channel: str = "battery-lab") -> None:
        import can  # imported here so the memory link needs no dependency

        self.name = "vcan" if interface == "socketcan" else "virtual"
        self._writer = can.interface.Bus(channel=channel, interface=interface, receive_own_messages=False)
        self._reader = can.interface.Bus(channel=channel, interface=interface, receive_own_messages=False)
        self.sent: list[Frame] = []

    def send(self, frame: Frame) -> None:
        import can

        self._writer.send(can.Message(arbitration_id=frame.frame_id, data=frame.data, is_extended_id=False))
        self.sent.append(frame)

    def drain(self, now: float) -> list[Frame]:
        out: list[Frame] = []
        while True:
            message = self._reader.recv(timeout=0.0)
            if message is None:
                break
            out.append(Frame(message.arbitration_id, bytes(message.data), now))
        return out

    def close(self) -> None:
        self._writer.shutdown()
        self._reader.shutdown()


@dataclass
class Faults:
    """What is wrong with the bus today, and the error counter that follows from it."""

    drop_share: float = 0.0  # 0.1 loses one frame in ten
    silence_from: float | None = None  # after this clock, nothing of ours arrives at all
    silence_until: float | None = None
    seed: int = 1
    transmit_errors: int = 0
    bus_off: bool = False
    bus_off_at: float | None = None
    recovers_after_s: float = 1.0
    dropped: int = 0
    _random: random.Random = field(default_factory=lambda: random.Random(1))

    def reseed(self) -> None:
        self._random = random.Random(self.seed)

    def quiet(self, now: float) -> bool:
        if self.silence_from is None:
            return False
        if now < self.silence_from:
            return False
        return self.silence_until is None or now <= self.silence_until

    def should_drop(self, now: float) -> bool:
        if self.bus_off:
            return True
        if self.quiet(now):
            return True
        return self.drop_share > 0 and self._random.random() < self.drop_share

    def note_error(self, now: float) -> None:
        """Eight more on the transmit error counter, which is what a failed send costs on CAN."""
        self.transmit_errors += 8
        if self.transmit_errors >= BUS_OFF_AT and not self.bus_off:
            self.bus_off = True
            self.bus_off_at = now

    def tick(self, now: float) -> None:
        if self.bus_off and self.bus_off_at is not None and now - self.bus_off_at >= self.recovers_after_s:
            self.bus_off = False
            self.transmit_errors = 0
            self.bus_off_at = None

    @property
    def error_warning(self) -> bool:
        return self.transmit_errors >= ERROR_WARNING_AT


class Wire:
    """A link plus whatever is wrong with it. Everything above this line speaks to this class."""

    def __init__(self, link: Link, faults: Faults | None = None) -> None:
        self.link = link
        self.faults = faults or Faults()
        self.faults.reseed()
        self.carried = 0

    @property
    def name(self) -> str:
        return self.link.name

    def send(self, frame_id: int, data: bytes, now: float) -> bool:
        self.faults.tick(now)
        if self.faults.should_drop(now):
            self.faults.dropped += 1
            if self.faults.quiet(now) or self.faults.bus_off:
                self.faults.note_error(now)
            return False
        self.link.send(Frame(frame_id, data, now))
        self.carried += 1
        return True

    def drain(self, now: float) -> list[Frame]:
        return self.link.drain(now)

    def close(self) -> None:
        self.link.close()


def open_link(kind: str | None = None) -> Link:
    """The link this run is using: memory by default, or whatever LINK says."""
    kind = (kind or os.getenv("LINK") or "memory").lower()
    if kind == "memory":
        return MemoryBus()
    if kind == "virtual":
        return PythonCanBus("virtual")
    if kind == "vcan":
        return PythonCanBus("socketcan", os.getenv("VCAN", "vcan0"))
    raise ValueError(f"no such link: {kind}")  # pragma: no cover - a typo in the environment
