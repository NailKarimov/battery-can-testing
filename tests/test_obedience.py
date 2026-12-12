"""The charger's three rules. Nothing on a CAN bus enforces them, so they are tested one by one.

A limit is a number in a frame. Whether it is obeyed is entirely a property of the thing that
receives it, which is why half of this project is about the consumer and not the BMS.
"""

from __future__ import annotations

import pytest
from support.evidence import note, step

from battery_lab.bms import Limits
from battery_lab.consumer import Consumer, ConsumerSettings, Reckless

pytestmark = pytest.mark.once


def limits(charge: float = 50.0, discharge: float = 80.0) -> Limits:
    return Limits(charge_voltage_v=56.8, charge_current_a=charge, discharge_current_a=discharge, soc_pct=50, flags=0)


def settle(
    consumer: Consumer,
    clock: float,
    seconds: float = 6.0,
    step_s: float = 0.02,
    keep_hearing: Limits | None = None,
) -> float:
    """Let the power stage finish ramping, so a test measures the destination and not the journey.

    A real BMS repeats its limits ten times a second, so unless a test is about silence, the same
    limits are delivered on that cycle while the ramp runs.
    """
    ticks = int(seconds / step_s)
    for index in range(ticks):
        now = clock + index * step_s
        if keep_hearing is not None and index % 5 == 0:
            consumer.hear(keep_hearing, now)
        consumer.step(now, step_s)
    return consumer.drawing_a


def test_a_charger_never_asks_for_more_than_it_was_allowed() -> None:
    """Whatever it wants, the current it draws settles at the limit it last heard."""
    consumer = Consumer(wants_a=100.0)
    with step("it wants 100 A; the BMS allows 50 A"):
        allowance = limits(charge=50.0)
        consumer.hear(allowance, 0.0)
        drawn = settle(consumer, 0.0, keep_hearing=allowance)
        note("wanted", "100 A")
        note("allowed", "50 A")
        note("drawn", f"{drawn:.1f} A")
    assert drawn == pytest.approx(50.0, abs=0.01)


def test_a_charger_obeys_its_own_rating_as_well_as_the_pack_s() -> None:
    """The ceiling is the lower of the two: a 100 A charger cannot use a 150 A allowance."""
    consumer = Consumer(ConsumerSettings(own_max_charge_a=100.0), wants_a=150.0)
    with step("the BMS allows 150 A; the hardware can do 100 A"):
        allowance = limits(charge=150.0)
        consumer.hear(allowance, 0.0)
        drawn = settle(consumer, 0.0, keep_hearing=allowance)
        note("drawn", f"{drawn:.1f} A")
    assert drawn == pytest.approx(100.0, abs=0.01)


def test_a_limit_that_has_not_been_heard_lately_means_zero() -> None:
    """After the trust window, silence is a limit of nothing — not the last number that was liked."""
    consumer = Consumer(wants_a=100.0)
    with step("50 A is heard every hundred milliseconds, and obeyed"):
        allowance = limits(charge=50.0)
        consumer.hear(allowance, 0.0)
        assert settle(consumer, 0.0, seconds=3.0, keep_hearing=allowance) == pytest.approx(50.0, abs=0.01)
    with step(f"then nothing more is heard for longer than the {consumer.s.trust_limits_for_s} s window"):
        heard_at = consumer.heard_at
        note("allowed 0.3 s after the last frame", f"{consumer.allowed(heard_at + 0.3):.0f} A")
        note("allowed 0.5 s after the last frame", f"{consumer.allowed(heard_at + 0.5):.0f} A")
        assert consumer.allowed(heard_at + 0.3) == 50.0
        assert consumer.allowed(heard_at + 0.5) == 0.0
    with step("and the current is taken off within a second"):
        drawn = settle(consumer, heard_at + 0.5, seconds=1.0)
        note("drawn", f"{drawn:.1f} A")
        assert drawn == pytest.approx(0.0, abs=0.01)


def test_the_careless_charger_does_exactly_the_wrong_thing() -> None:
    """The charger written without a timeout keeps the last limit for ever, and this is how it shows."""
    careless = Reckless(wants_a=100.0)
    with step("it hears 50 A once, and then nothing for a minute"):
        careless.hear(limits(charge=50.0), 0.0)
        note("allowed a minute later", f"{careless.allowed(60.0):.0f} A")
        assert careless.allowed(60.0) == 50.0
    with step("the careful one, in the same silence, allows nothing"):
        careful = Consumer(wants_a=100.0)
        careful.hear(limits(charge=50.0), 0.0)
        assert careful.allowed(60.0) == 0.0


def test_a_charger_comes_down_faster_than_it_goes_up() -> None:
    """Both directions are ramped, but the direction that protects cells is the quicker one."""
    consumer = Consumer(wants_a=100.0)
    allowance = limits(charge=100.0)
    with step("one second of rising, from nothing"):
        consumer.hear(allowance, 0.0)
        consumer.step(0.1, 1.0)
        up = consumer.drawing_a
        note("rose by", f"{up:.0f} A in a second")
    with step("let it reach the full 100 A"):
        settle(consumer, 1.1, seconds=5.0, keep_hearing=allowance)
        assert consumer.drawing_a == pytest.approx(100.0, abs=0.01)
    with step("then the limit goes to zero: one second of falling"):
        stop = limits(charge=0.0)
        consumer.hear(stop, 6.1)
        before = consumer.drawing_a
        consumer.step(6.2, 1.0)
        down = before - consumer.drawing_a
        note("fell by", f"{down:.0f} A in a second")
    assert down > up


def test_zero_means_stop_and_not_unlimited() -> None:
    """A charge limit of zero is the most important number on the bus, and it means zero."""
    consumer = Consumer(wants_a=100.0)
    with step("the BMS publishes a charge limit of 0 A, over and over"):
        allowance = limits(charge=0.0)
        consumer.hear(allowance, 0.0)
        drawn = settle(consumer, 0.0, seconds=3.0, keep_hearing=allowance)
        note("drawn", f"{drawn:.2f} A")
    assert drawn == 0.0


def test_an_inverter_drawing_from_the_pack_obeys_the_other_limit() -> None:
    """A discharging consumer is held by the discharge limit, and the charge limit does not apply."""
    inverter = Consumer(wants_a=-120.0)
    with step("the BMS allows 80 A out and 0 A in"):
        allowance = limits(charge=0.0, discharge=80.0)
        inverter.hear(allowance, 0.0)
        drawn = settle(inverter, 0.0, keep_hearing=allowance)
        note("drawn", f"{drawn:.1f} A")
    assert drawn == pytest.approx(-80.0, abs=0.01)
