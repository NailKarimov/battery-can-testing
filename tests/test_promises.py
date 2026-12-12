"""Nine runs, measured to the end, against budgets written as plain numbers.

This is the suite the project exists for. It does not assert that a flag was set or a method was
called: it plays a whole charge, a whole fault or a whole discharge, and then asks what it cost in
the units that matter to a battery — amp-seconds of current that had already been forbidden,
millivolts past the line the BMS drew, and operations of the one contactor the system has.

The budgets are round numbers with headroom, and the measured values go into the report, so anyone
can see how much of each budget is actually used.
"""

from __future__ import annotations

import pytest
from support.evidence import amp_seconds, millivolts, note, step

from battery_lab.bms import Settings

pytestmark = pytest.mark.once

# What a run is allowed to cost. Amp-seconds are measured against the limit the BMS had published,
# so they include the time the bus took to carry it — that is the point of measuring them. The
# overshoot budget is one millivolt rather than zero because the taper lands *on* the line it is
# aiming at: what is left is the arithmetic, not the battery.
BUDGETS = {
    "top-up": {"over_published_as": 30, "overshoot_mv": 1, "ops": 0},
    "imbalanced": {"over_published_as": 30, "overshoot_mv": 1, "ops": 0},
    "cold-morning": {"over_published_as": 60, "overshoot_mv": 1, "ops": 0},
    "hot-afternoon": {"over_published_as": 30, "overshoot_mv": 1, "ops": 0},
    "lossy-bus": {"over_published_as": 60, "overshoot_mv": 1, "ops": 0},
    "quiet-bus": {"over_published_as": 30, "overshoot_mv": 1, "ops": 0},
    "empty": {"over_published_as": 30, "overshoot_mv": 1, "ops": 0},
}


@pytest.mark.parametrize("name", list(BUDGETS))
def test_a_whole_run_stays_inside_its_budget(played, name: str) -> None:  # type: ignore[no-untyped-def]
    """Over a whole run, no cell is pushed past the line and the contactor is never needed."""
    budget = BUDGETS[name]
    with step(f"play the run: {name}"):
        trace = played(name)
        totals = trace.totals
        amp_seconds("over the published limit", totals.over_published_as)
        amp_seconds("over what the charger heard", totals.over_heard_as)
        millivolts("past the full line", totals.overshoot_mv)
        note("contactor operations", str(totals.contactor_ops))
        note("into the pack", f"{totals.energy_in_wh:.0f} Wh")
        note("out of the pack", f"{totals.energy_out_wh:.0f} Wh")

    with step("the current that flowed was current the BMS still allowed"):
        assert totals.over_published_as <= budget["over_published_as"]
    with step("no cell went past the voltage the BMS calls full"):
        assert totals.overshoot_mv <= budget["overshoot_mv"]
    with step("the contactor did not have to save anybody"):
        assert totals.contactor_ops <= budget["ops"]
    with step("and no cell came near either hard limit"):
        note("highest cell", f"{totals.peak_cell_v:.3f} V")
        note("lowest cell", f"{totals.lowest_cell_v:.3f} V")
        assert totals.peak_cell_v < Settings().cell_max_v
        assert totals.lowest_cell_v > Settings().cell_min_v


def test_a_careless_charger_is_what_the_contactor_is_for(played) -> None:  # type: ignore[no-untyped-def]
    """A charger that keeps a limit it has not heard again drives a cell to its ceiling."""
    with step("the bus goes quiet for two minutes while a careful charger is charging"):
        careful = played("quiet-bus").totals
        amp_seconds("careful: over the published limit", careful.over_published_as)
        millivolts("careful: past the full line", careful.overshoot_mv)

    with step("the same two minutes of silence, with a charger that keeps the last limit for ever"):
        reckless = played("quiet-bus-reckless").totals
        amp_seconds("careless: over the published limit", reckless.over_published_as)
        millivolts("careless: past the full line", reckless.overshoot_mv)
        note("careless: contactor operations", str(reckless.contactor_ops))

    with step("the careless one pushes orders of magnitude more current than it was allowed"):
        assert reckless.over_published_as > 100 * max(1.0, careful.over_published_as)
    with step("it pushes a cell past the full line, and the contactor has to open"):
        assert reckless.overshoot_mv >= 50
        assert reckless.contactor_ops >= 1
        assert "a cell is over its ceiling" in reckless.faults
    with step("the careful one does none of that, on the same bus, in the same fault"):
        assert careful.overshoot_mv == 0
        assert careful.contactor_ops == 0


def test_a_charger_that_ignores_the_limits_cannot_wear_the_contactor_out(played) -> None:  # type: ignore[no-untyped-def]
    """A charger that obeys nothing is stopped, and stopping it does not cost ninety operations."""
    with step("a charger asks for 220 A and ignores every limit it is sent"):
        totals = played("greedy").totals
        note("contactor operations", str(totals.contactor_ops))
        amp_seconds("over the published limit", totals.over_published_as)
        note("into the pack", f"{totals.energy_in_wh:.0f} Wh")

    with step("the contactor opens, and the pack is protected"):
        assert "more current than the pack is rated for" in totals.faults
        assert totals.peak_cell_v < Settings().cell_max_v
    with step("the BMS stops trying to re-close after a few attempts, as finding BC-1 required"):
        assert totals.contactor_ops <= 8
    with step("and almost nothing reaches the pack while that is going on"):
        assert totals.energy_in_wh < 50


def test_a_pack_below_freezing_is_offered_nothing_until_it_thaws(played) -> None:  # type: ignore[no-untyped-def]
    """Lithium iron phosphate is not charged below zero, and the limit says zero until it is warm."""
    with step("six below, warming through the morning"):
        trace = played("cold-morning", sample_s=10.0)
        totals = trace.totals

    cold = [tick for tick in trace.ticks if tick.temp_c < 0]
    warm = [tick for tick in trace.ticks if tick.temp_c > 2]
    with step("while any cell is below freezing, the charge limit is exactly zero"):
        note("samples below freezing", str(len(cold)))
        assert cold
        assert max(tick.published_a for tick in cold) == 0.0
        assert max(abs(tick.current_a) for tick in cold) == 0.0
    with step("once the pack is above freezing it charges normally"):
        assert warm
        assert max(tick.published_a for tick in warm) > 50
        note("into the pack by the end", f"{totals.energy_in_wh:.0f} Wh")
        assert totals.energy_in_wh > 300
