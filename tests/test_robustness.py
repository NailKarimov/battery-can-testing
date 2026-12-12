"""Properties that have to hold on packs nobody wrote a scenario for.

Hypothesis generates the readings, including ones no battery will ever produce, because the
question here is not "does it behave well on a good day" but "is there any input at all that makes
it publish something dangerous". The diagnostic server gets the same treatment with random bytes:
a tester on a workshop floor sends worse than this.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from battery_lab import uds
from battery_lab.bms import Bms, Limits, Reading, Settings
from battery_lab.consumer import Consumer, ConsumerSettings

pytestmark = pytest.mark.once  # the law does not depend on the wire its numbers travel down

S = Settings()

readings = st.builds(
    Reading,
    clock=st.floats(0, 10_000),
    pack_v=st.floats(0, 70),
    current_a=st.floats(-400, 400),
    cell_max_v=st.floats(1.5, 4.5),
    cell_min_v=st.floats(1.5, 4.5),
    max_temp_c=st.floats(-40, 90),
    min_temp_c=st.floats(-40, 90),
    soc=st.floats(0, 1),
    # Mostly fresh: a stale reading is a hard fault, and a generator that makes four readings in
    # five stale spends its examples proving the same thing over and over while the live paths of
    # the law — which is what these properties are about — go unvisited.
    age_s=st.one_of(st.floats(0, 0.5), st.floats(0, 60)),
)


@given(reading=readings)
@settings(max_examples=400)
def test_a_published_limit_is_never_outside_what_the_pack_is_rated_for(reading: Reading) -> None:
    """Whatever the sensors say, the two limits are between zero and the pack's rating."""
    limits = Bms().decide(reading)
    assert 0.0 <= limits.charge_current_a <= S.max_charge_a
    assert 0.0 <= limits.discharge_current_a <= S.max_discharge_a


# Generated rather than filtered. `assume(cell_max_v >= cell_full_v)` throws away three readings
# in four, and Hypothesis is right to call that out: a run that spends most of its examples on
# inputs it then discards is both slow and thin. Building the full cell into the strategy means
# every example exercises the rule.
full_readings = st.builds(
    Reading,
    clock=st.floats(0, 10_000),
    pack_v=st.floats(50, 60),
    current_a=st.floats(-400, 400),
    cell_max_v=st.floats(S.cell_full_v, 4.5),
    cell_min_v=st.floats(1.5, 4.5),
    max_temp_c=st.floats(-40, 90),
    min_temp_c=st.floats(-40, 90),
    soc=st.floats(0, 1),
    age_s=st.one_of(st.floats(0, 0.5), st.floats(0, 60)),
)


@given(reading=full_readings)
@settings(max_examples=400)
def test_a_cell_at_or_past_the_full_line_is_never_offered_charge(reading: Reading) -> None:
    """There is no reading, however strange the rest of it, that charges a cell which is already full."""
    assert Bms().decide(reading).charge_current_a == 0.0


cold_readings = st.builds(
    Reading,
    clock=st.floats(0, 10_000),
    pack_v=st.floats(30, 60),
    current_a=st.floats(-100, 100),
    cell_max_v=st.floats(2.6, 3.6),
    cell_min_v=st.floats(2.6, 3.6),
    max_temp_c=st.floats(-40, 30),
    min_temp_c=st.floats(-40, -0.01),
    soc=st.floats(0, 1),
    age_s=st.floats(0, S.stale_after_s),
)


@given(reading=cold_readings)
@settings(max_examples=300)
def test_a_pack_below_freezing_is_never_offered_charge(reading: Reading) -> None:
    """Cold is an absolute rule, not a derating: below zero the answer is zero."""
    assert Bms().decide(reading).charge_current_a == 0.0


@given(
    reading=readings,
    fault=st.sampled_from(["cell high", "cell low", "too hot", "over current", "stale"]),
    amount=st.floats(0.001, 20),
)
@settings(max_examples=400)
def test_a_hard_fault_always_opens_the_contactor_and_zeroes_both_limits(
    reading: Reading, fault: str, amount: float
) -> None:
    """Whichever of the five hard faults is injected into a reading, nothing is offered either way.

    The fault is put into the reading rather than waited for: filtering generated readings down to
    the broken ones would spend most of the run proving the same fault over and over.
    """
    broken = {
        "cell high": {"cell_max_v": S.cell_max_v + amount},
        "cell low": {"cell_min_v": S.cell_min_v - amount},
        "too hot": {"max_temp_c": S.temp_max_c + amount},
        "over current": {"current_a": (S.over_current_a + amount) * (1 if amount > 10 else -1)},
        "stale": {"age_s": S.stale_after_s + amount},
    }[fault]
    bms = Bms()
    limits = bms.decide(replace(reading, **broken))
    assert not bms.contactor_closed
    assert limits.charge_current_a == 0.0
    assert limits.discharge_current_a == 0.0


@given(
    allowances=st.lists(st.floats(0, 150), min_size=1, max_size=40),
    gap_s=st.floats(0.01, 1.0),
)
@settings(max_examples=200)
def test_a_charger_never_draws_more_than_the_last_limit_it_heard(allowances: list[float], gap_s: float) -> None:
    """Over any sequence of limits, the current is under the one in force or still ramping down to it.

    A power stage cannot step to zero: when a limit drops, the most that can be asked of the
    charger is that it is already on its way down at its full rate. Everything it draws above the
    new limit on the way is counted, in amp-seconds, by `test_promises.py`.
    """
    consumer = Consumer(ConsumerSettings(), wants_a=200.0)
    clock = 0.0
    for allowed in allowances:
        consumer.hear(Limits(56.8, allowed, 100.0, 50.0, 0), clock)
        for _ in range(5):
            before = consumer.drawing_a
            clock += gap_s / 5
            drawn = consumer.step(clock, gap_s / 5)
            ceiling = min(consumer.s.own_max_charge_a, allowed)
            falling_as_fast_as_it_can = before - consumer.s.fall_ramp_a_per_s * (gap_s / 5)
            assert drawn <= max(ceiling, falling_as_fast_as_it_can) + 1e-9


@given(payload=st.binary(min_size=0, max_size=12), now=st.floats(0, 1000))
@settings(max_examples=500)
def test_the_diagnostic_server_answers_anything_without_falling_over(payload: bytes, now: float) -> None:
    """Any bytes at all get a positive response or a negative one with a code — never an exception."""
    answer = uds.Server().request(payload, now)
    if not answer:
        return
    if answer[0] == uds.NEGATIVE:
        assert len(answer) == 3
        assert answer[2] in uds.NRC_NAMES
    else:
        assert answer[0] & 0x40
