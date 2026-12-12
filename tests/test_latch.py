"""The latch, over time: what it takes to close a contactor again after it has opened.

Everything else in this suite asks what the BMS publishes for one reading. These ask what it does
across a sequence of them, because that is where a protection scheme is actually dangerous: not in
refusing current, which is easy, but in deciding that the trouble is over.

Every test here was written because a planted bug survived the rest of the suite. The runs in
`test_promises.py` all happen to bring a faulted cell down past the recovery line and keep it there,
so none of them could tell a BMS that waits properly from one that closes on the first calm-looking
reading. These can.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from battery_lab.bms import Bms, Reading, Settings

pytestmark = pytest.mark.once  # the law does not depend on the wire its numbers travel down

S = Settings()


def reading(clock: float, **over: float) -> Reading:
    """A perfectly ordinary reading, with whatever is wrong with it passed in."""
    fields: dict[str, float] = {
        "clock": clock,
        "pack_v": 3.30 * 16,
        "current_a": 10.0,
        "cell_max_v": 3.30,
        "cell_min_v": 3.28,
        "max_temp_c": 25.0,
        "min_temp_c": 24.0,
        "soc": 0.60,
        "age_s": 0.0,
    }
    fields.update(over)
    return Reading(**fields)


def feed(bms: Bms, start: float, seconds: float, step: float = 0.1, **over: float) -> Iterator[float]:
    """Hand the BMS the same reading for a while, yielding the clock at each step."""
    clock = start
    while clock < start + seconds:
        bms.decide(reading(clock, **over))
        yield clock
        clock = round(clock + step, 6)


def test_a_cell_above_the_recovery_line_keeps_the_contactor_open() -> None:
    """A fault clears only once the cell has come back down, not merely below the hard ceiling.

    The gap this closes: a cell at 3.600 V is under the 3.650 V that opened the contactor, so a
    naive recovery check reads it as "the trouble is over" and closes back onto a charger that has
    not changed its mind. The cell is still 50 mV above the line where charging stops.
    """
    bms = Bms()
    bms.decide(reading(0.0, cell_max_v=S.cell_max_v + 0.01))
    assert not bms.contactor_closed
    assert bms.fault == "a cell is over its ceiling"

    # A long time at a voltage that is below the ceiling but above the recovery line.
    held = S.cell_max_v - 0.05
    assert held > S.recover_cell_v
    for _ in feed(bms, 1.0, S.recover_hold_s * 4, cell_max_v=held, current_a=0.0):
        pass
    assert not bms.contactor_closed, "the contactor closed with the cell still above the recovery line"

    # Down to the recovery line, held for long enough: now it may close.
    for _ in feed(bms, 60.0, S.recover_hold_s + 0.5, cell_max_v=S.recover_cell_v - 0.01, current_a=0.0):
        pass
    assert bms.contactor_closed


def test_the_quiet_period_starts_again_every_time_the_trouble_comes_back() -> None:
    """Four seconds of calm, one bad reading, four seconds of calm is not nine seconds of calm.

    The gap this closes: a recovery timer that is never reset lets a pack accumulate credit for
    calm it had before the last fault, and closes the contactor after two bursts of calm that were
    each too short on their own.
    """
    bms = Bms()
    bms.decide(reading(0.0, cell_max_v=S.cell_max_v + 0.01))
    assert not bms.contactor_closed

    calm = {"cell_max_v": S.recover_cell_v - 0.05, "current_a": 0.0}
    for _ in feed(bms, 1.0, S.recover_hold_s - 1.0, **calm):
        pass
    assert not bms.contactor_closed

    # One reading that is not calm, in the middle of the wait.
    bms.decide(reading(10.0, cell_max_v=S.cell_max_v - 0.02, current_a=0.0))
    assert not bms.contactor_closed

    # Another spell of calm, as long as the first: together they are longer than the hold, and
    # separately neither is. The contactor must still be open.
    for _ in feed(bms, 11.0, S.recover_hold_s - 1.0, **calm):
        pass
    assert not bms.contactor_closed, "two short spells of calm added up to a recovery"

    for _ in feed(bms, 30.0, S.recover_hold_s + 0.5, **calm):
        pass
    assert bms.contactor_closed


def test_three_trips_in_quick_succession_reach_the_lockout() -> None:
    """Trips are forgiven only after the pack has been healthy for a while, not immediately.

    The gap this closes (finding BC-1 again, from the other side): if one healthy reading forgives
    a trip, the trip count never reaches three and the lockout is unreachable — which is exactly the
    behaviour that measured 93 contactor operations before the lockout existed.
    """
    bms = Bms()
    clock = 0.0
    calm = {"cell_max_v": S.recover_cell_v - 0.05, "current_a": 0.0}
    for trip in range(S.retries_before_lockout):
        bms.decide(reading(clock, cell_max_v=S.cell_max_v + 0.01))
        assert bms.trips == trip + 1
        clock += 1.0
        for _ in feed(bms, clock, S.recover_hold_s + 0.5, **calm):
            pass
        clock += S.recover_hold_s + 1.0
        if trip < S.retries_before_lockout - 1:
            assert bms.contactor_closed, "the pack should have recovered before the third trip"

    assert bms.locked_until is not None, "three trips in a row did not reach the lockout"
    assert not bms.contactor_closed

    # And the lockout is long: calm for a minute is not enough to get back in.
    for _ in feed(bms, clock, 60.0, **calm):
        pass
    assert not bms.contactor_closed


def test_a_pack_that_behaves_for_a_minute_has_its_trips_forgiven() -> None:
    """The other half of the same rule: a lockout is for repeated trouble, not for a bad week."""
    bms = Bms()
    calm = {"cell_max_v": S.recover_cell_v - 0.05, "current_a": 0.0}
    clock = 0.0
    for _ in range(S.retries_before_lockout - 1):
        bms.decide(reading(clock, cell_max_v=S.cell_max_v + 0.01))
        clock += 1.0
        for _ in feed(bms, clock, S.recover_hold_s + 0.5, **calm):
            pass
        clock += S.recover_hold_s + 1.0
    assert bms.trips == S.retries_before_lockout - 1

    for _ in feed(bms, clock, S.settled_s + 1.0, step=0.5, **calm):
        pass
    assert bms.trips == 0, "a minute of good behaviour did not clear the trip count"

    clock += S.settled_s + 2.0
    bms.decide(reading(clock, cell_max_v=S.cell_max_v + 0.01))
    assert bms.locked_until is None, "a single trip after a settled minute should not lock the pack out"
    assert bms.trips == 1
