"""The BMS's own law, one rule at a time, with the pack held still so the rule is all there is.

Every test here hands the BMS a reading it would never see twice in a row and checks the number it
publishes. The runs in `test_promises.py` are the real proof; these are the ones that say *why* a
run came out as it did, and they are where a boundary is poked at from both sides.
"""

from __future__ import annotations

import pytest
from support.evidence import note, step

from battery_lab.bms import (
    CELL_COUNT,
    FLAG_CELL_HIGH,
    FLAG_CHARGE_TAPER,
    FLAG_FAULT,
    FLAG_TEMP_HIGH,
    FLAG_TEMP_LOW_CHARGE,
    Bms,
    Reading,
    Settings,
)

pytestmark = pytest.mark.once

S = Settings()


def reading(**kw: float) -> Reading:
    base = {
        "clock": 0.0,
        "pack_v": 52.0,
        "current_a": 0.0,
        "cell_max_v": 3.300,
        "cell_min_v": 3.280,
        "max_temp_c": 25.0,
        "min_temp_c": 25.0,
        "soc": 0.5,
        "age_s": 0.0,
    }
    base.update(kw)
    return Reading(**base)


def test_a_pack_in_the_middle_of_its_window_is_offered_everything() -> None:
    """With every cell well inside its limits, the BMS asks for no reduction at all."""
    with step("a pack at half charge, at room temperature"):
        limits = Bms().decide(reading())
        note("charge limit", f"{limits.charge_current_a:.0f} A")
        note("discharge limit", f"{limits.discharge_current_a:.0f} A")
    assert limits.charge_current_a == S.max_charge_a
    assert limits.discharge_current_a == S.max_discharge_a
    assert limits.flags == 0


@pytest.mark.parametrize(
    ("cell_v", "share"),
    [(3.400, 1.0), (3.4375, 0.75), (3.475, 0.5), (3.5125, 0.25), (3.550, 0.0)],
)
def test_the_charge_limit_falls_in_a_straight_line_to_the_full_voltage(cell_v: float, share: float) -> None:
    """Between the taper voltage and the full voltage the limit is a straight line down to zero."""
    with step(f"the fullest cell reads {cell_v:.4f} V"):
        limits = Bms().decide(reading(cell_max_v=cell_v))
        note("charge limit", f"{limits.charge_current_a:.1f} A")
        note("of the maximum", f"{100 * share:.0f} %")
    assert limits.charge_current_a == pytest.approx(S.max_charge_a * share, abs=0.6)


def test_the_full_voltage_sits_below_the_ceiling_on_purpose() -> None:
    """The limit reaches zero a hundred millivolts before the voltage that opens the contactor."""
    with step("the line the charger is steered to, against the line that trips the fault"):
        note("zero charge at", f"{S.cell_full_v:.3f} V")
        note("contactor opens at", f"{S.cell_max_v:.3f} V")
        margin = (S.cell_max_v - S.cell_full_v) * 1000
        note("margin", f"{margin:.0f} mV")
    assert margin >= 50, "a limit takes a bus cycle to arrive and a charger takes time to obey it"


def test_the_discharge_limit_also_stops_short_of_its_hard_floor() -> None:
    """The same margin exists on the way down, which it did not until finding BC-2."""
    with step("the discharge limit reaches zero above the floor, not at it"):
        note("zero discharge at", f"{S.cell_empty_v:.3f} V")
        note("contactor opens at", f"{S.cell_min_v:.3f} V")
        assert S.cell_empty_v > S.cell_min_v
    with step("a cell at the empty line is offered nothing"):
        limits = Bms().decide(reading(cell_min_v=S.cell_empty_v, cell_max_v=S.cell_empty_v + 0.02))
        note("discharge limit", f"{limits.discharge_current_a:.1f} A")
        assert limits.discharge_current_a == 0.0


def test_a_cell_at_the_full_line_ends_the_charge_but_not_the_discharge() -> None:
    """A full pack may still be emptied: full is a reason to stop charging, not to stop working."""
    with step("the fullest cell is at the full line"):
        limits = Bms().decide(reading(cell_max_v=S.cell_full_v + 0.005))
        note("charge limit", f"{limits.charge_current_a:.0f} A")
        note("discharge limit", f"{limits.discharge_current_a:.0f} A")
    assert limits.charge_current_a == 0.0
    assert limits.discharge_current_a == S.max_discharge_a
    assert limits.says(FLAG_CELL_HIGH)
    assert limits.says(FLAG_CHARGE_TAPER)


@pytest.mark.parametrize("temp_c", [-0.1, -5.0, -20.0])
def test_a_cold_pack_is_not_charged_at_all(temp_c: float) -> None:
    """Below freezing the charge limit is zero, because charging a cold cell plates it with lithium."""
    with step(f"the coldest cell is at {temp_c} °C"):
        limits = Bms().decide(reading(min_temp_c=temp_c, max_temp_c=temp_c + 1))
        note("charge limit", f"{limits.charge_current_a:.0f} A")
        note("discharge limit", f"{limits.discharge_current_a:.0f} A")
    assert limits.charge_current_a == 0.0
    assert limits.says(FLAG_TEMP_LOW_CHARGE)
    with step("but a cold pack may still be discharged, which is why the two limits are separate"):
        assert limits.discharge_current_a > 0


def test_a_warm_pack_is_derated_rather_than_stopped() -> None:
    """Between the derate temperature and the maximum, both limits fall off in proportion."""
    halfway = (S.temp_derate_c + S.temp_max_c) / 2
    with step(f"the warmest cell is at {halfway:.0f} °C, halfway to the limit"):
        limits = Bms().decide(reading(max_temp_c=halfway))
        note("charge limit", f"{limits.charge_current_a:.0f} A")
        note("discharge limit", f"{limits.discharge_current_a:.0f} A")
    assert limits.charge_current_a == pytest.approx(S.max_charge_a / 2, abs=1)
    assert limits.discharge_current_a == pytest.approx(S.max_discharge_a / 2, abs=1)
    assert limits.says(FLAG_TEMP_HIGH)


@pytest.mark.parametrize(
    ("what", "values"),
    [
        ("a cell over its ceiling", {"cell_max_v": 3.651}),
        ("a cell under its floor", {"cell_min_v": 2.499}),
        ("a pack too hot", {"max_temp_c": 55.1}),
        ("more current than it is rated for", {"current_a": 181.0}),
        ("sensors that have gone quiet", {"age_s": 0.6}),
    ],
)
def test_each_hard_fault_opens_the_contactor_and_publishes_zero(what: str, values: dict[str, float]) -> None:
    """Any one of the five hard faults stops everything: both limits go to zero and the contactor opens."""
    bms = Bms()
    with step(f"the reading shows {what}"):
        limits = bms.decide(reading(**values))
        note("fault", bms.fault)
        note("charge limit", f"{limits.charge_current_a:.0f} A")
        note("discharge limit", f"{limits.discharge_current_a:.0f} A")
    assert bms.fault
    assert not bms.contactor_closed
    assert limits.charge_current_a == 0.0
    assert limits.discharge_current_a == 0.0
    assert limits.says(FLAG_FAULT)


def test_a_fault_is_latched_until_the_pack_is_well_inside_its_window_again() -> None:
    """Coming back below the ceiling is not enough: the cell has to settle and stay settled."""
    bms = Bms()
    with step("a cell goes over the ceiling"):
        bms.decide(reading(cell_max_v=3.66))
        assert not bms.contactor_closed
    with step("it comes back to just under the ceiling: still open, because that is not settled"):
        bms.decide(reading(clock=1.0, cell_max_v=3.60))
        assert not bms.contactor_closed
    with step("it settles well below, but not for long enough yet"):
        bms.decide(reading(clock=2.0, cell_max_v=3.40))
        assert not bms.contactor_closed
    with step(f"after {S.recover_hold_s:.0f} s of calm the contactor closes again"):
        bms.decide(reading(clock=2.0 + S.recover_hold_s + 0.1, cell_max_v=3.40))
        note("fault", bms.fault or "cleared")
        assert bms.contactor_closed
        assert not bms.fault


def test_the_bms_stops_re_closing_after_a_few_trips_in_a_row() -> None:
    """Three faults with no settled period between them lock the contactor open: finding BC-1."""
    bms = Bms()
    clock = 0.0
    with step("trip, recover, trip, recover, trip — all within a minute"):
        for _ in range(S.retries_before_lockout):
            bms.decide(reading(clock=clock, cell_max_v=3.70))
            clock += 0.1
            for _ in range(3):
                bms.decide(reading(clock=clock, cell_max_v=3.40))
                clock += S.recover_hold_s / 2
        note("trips in a row", str(bms.trips))
    with step("the contactor stays open now, however calm the pack looks"):
        bms.decide(reading(clock=clock + 30, cell_max_v=3.35))
        note("locked until", f"{bms.locked_until:.0f} s" if bms.locked_until else "not locked")
        assert not bms.contactor_closed
    with step(f"and only after {S.lockout_s:.0f} s does it try again"):
        bms.decide(reading(clock=clock + S.lockout_s + 1, cell_max_v=3.35))
        bms.decide(reading(clock=clock + S.lockout_s + 2 + S.recover_hold_s, cell_max_v=3.35))
        assert bms.contactor_closed


def test_a_quiet_sensor_is_not_a_safe_sensor() -> None:
    """A reading older than half a second is not a reading, and the BMS stops rather than hopes."""
    bms = Bms()
    with step("the last measurement is 0.4 s old: still in date"):
        limits = bms.decide(reading(age_s=0.4))
        assert limits.charge_current_a > 0
    with step("0.6 s old: the contactor opens"):
        limits = bms.decide(reading(clock=1.0, age_s=0.6))
        note("fault", bms.fault)
        assert not bms.contactor_closed
        assert limits.charge_current_a == 0.0


def test_the_published_charge_voltage_is_the_full_line_and_not_the_ceiling() -> None:
    """The fourth number in the frame is a voltage, and a CV charger will sit on it all day.

    This is the number nobody tests, because nothing visibly breaks when it is wrong: the current
    limits still taper, the alarms still fire, every scenario still ends with a charged pack. What
    changes is where a charger parks the pack between charges. Published as the hard ceiling times
    sixteen, a constant-voltage charger holds every cell 100 mV above the line this BMS calls full
    and leaves it there for the night.
    """
    bms = Bms()
    with step("a pack in the middle of its range"):
        limits = bms.decide(reading(cell_max_v=3.30))
        note("charge voltage", f"{limits.charge_voltage_v:.2f} V")
        note("that is per cell", f"{limits.charge_voltage_v / CELL_COUNT:.3f} V")
    with step("the published voltage is the full line, not the hard ceiling"):
        assert limits.charge_voltage_v == pytest.approx(S.cell_full_v * CELL_COUNT)
        assert limits.charge_voltage_v < S.cell_max_v * CELL_COUNT
    with step("and the margin between them, which is what a CV charger would have eaten"):
        note("margin", f"{(S.cell_max_v - S.cell_full_v) * 1000:.0f} mV per cell")
        assert S.cell_max_v * CELL_COUNT - limits.charge_voltage_v == pytest.approx(
            (S.cell_max_v - S.cell_full_v) * CELL_COUNT
        )
    with step("a faulted pack publishes zero volts as well as zero amps"):
        bms.decide(reading(clock=1.0, cell_max_v=S.cell_max_v + 0.01))
        stopped = bms.decide(reading(clock=1.1, cell_max_v=S.cell_max_v + 0.01))
        assert stopped.charge_voltage_v == 0.0


def test_a_cell_between_the_empty_line_and_the_hard_floor_is_offered_nothing_rather_than_less_than_nothing() -> None:
    """In the hundred millivolts below the empty line, the discharge limit is zero and not negative.

    This is a narrow window — 2.500 V to 2.600 V — and the only one in the whole law where an
    unclamped calculation can produce a negative number. A negative limit on a CAN bus does not
    mean "stop": it is a signed signal, so it means whatever the reader decides it means, and one
    reader in the wild will take the absolute value.
    """
    bms = Bms()
    with step("a cell below the empty line but above the hard floor"):
        limits = bms.decide(reading(cell_min_v=2.55, cell_max_v=3.10))
        note("lowest cell", "2.550 V")
        note("discharge limit", f"{limits.discharge_current_a:.1f} A")
        assert bms.contactor_closed
    with step("nothing is offered, and nothing is not a negative number"):
        assert limits.discharge_current_a == 0.0
    with step("the same at the hard floor itself, where the contactor opens instead"):
        bms.decide(reading(clock=1.0, cell_min_v=S.cell_min_v, cell_max_v=3.10))
        assert not bms.contactor_closed
