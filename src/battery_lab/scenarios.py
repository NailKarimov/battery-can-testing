"""Eight runs, each one a thing that happens to a battery in a house or a vehicle.

They are not test cases in the usual sense: nothing in here asserts. Each builds a rig, arranges
the weather and the faults, and says how long to run it. The suite then measures the result and
holds it to a budget, and the visual page draws the same runs, so the page cannot show a run that
did not happen.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .bms import Settings
from .bus import Faults
from .consumer import Consumer, ConsumerSettings, Reckless
from .run import Rig, Trace, build, run


@dataclass
class Scenario:
    id: str
    en: str
    ru: str
    seconds: float
    make: Callable[[str | None], Rig]
    tells: str  # what this run is here to show


def _warming(rig: Rig, from_c: float, to_c: float, over_s: float) -> Callable[[Rig], None]:
    """A pack left in the sun: the ambient climbs from one temperature to another."""

    def tick(r: Rig) -> None:
        share = min(1.0, r.clock / over_s)
        r.pack.ambient_c = from_c + (to_c - from_c) * share

    return tick


def top_up(link: str | None = None) -> Rig:
    return build(soc=0.90, wants_a=100.0, link=link)


def imbalanced(link: str | None = None) -> Rig:
    return build(soc=0.88, wants_a=100.0, spread=0.06, link=link)


def cold_morning(link: str | None = None) -> Rig:
    return build(soc=0.70, ambient_c=-6.0, wants_a=100.0, link=link)


def hot_afternoon(link: str | None = None) -> Rig:
    return build(soc=0.55, ambient_c=41.0, wants_a=100.0, link=link)


def lossy_bus(link: str | None = None) -> Rig:
    return build(soc=0.91, wants_a=100.0, faults=Faults(drop_share=0.15, seed=11), link=link)


def quiet_bus(link: str | None = None) -> Rig:
    return build(soc=0.93, wants_a=100.0, faults=Faults(silence_from=90.0, silence_until=240.0), link=link)


def quiet_bus_reckless(link: str | None = None) -> Rig:
    return build(
        soc=0.93,
        wants_a=100.0,
        consumer=Reckless(ConsumerSettings(), wants_a=100.0),
        faults=Faults(silence_from=90.0, silence_until=240.0),
        link=link,
    )


def greedy_consumer(link: str | None = None) -> Rig:
    """A charger that ignores the limit entirely: the case the contactor exists for."""
    consumer = Consumer(ConsumerSettings(own_max_charge_a=220.0, ramp_a_per_s=90.0), wants_a=220.0)
    consumer.allowed = lambda clock: 220.0  # type: ignore[method-assign]
    return build(soc=0.60, wants_a=220.0, consumer=consumer, settings=Settings(), link=link)


def empty_pack(link: str | None = None) -> Rig:
    return build(soc=0.12, wants_a=-130.0, link=link)


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "top-up",
        "A top-up from 90 %",
        "Дозарядка с 90 %",
        600,
        top_up,
        "the ordinary case: the taper does all the work and nothing ever trips",
    ),
    Scenario(
        "imbalanced",
        "A pack out of balance",
        "Разбалансированный пакет",
        900,
        imbalanced,
        "one cell is far ahead of the rest and stops the charge while the pack reads 93 %",
    ),
    Scenario(
        "cold-morning",
        "Six below zero, then a thaw",
        "Минус шесть, потом оттепель",
        1800,
        cold_morning,
        "lithium iron phosphate must not be charged below freezing, so nothing is offered at all",
    ),
    Scenario(
        "hot-afternoon",
        "A hot afternoon",
        "Жаркий день",
        900,
        hot_afternoon,
        "derating with temperature: the charge current falls as the pack warms",
    ),
    Scenario(
        "lossy-bus",
        "One frame in seven is lost",
        "Каждый седьмой кадр теряется",
        600,
        lossy_bus,
        "a bus that drops frames costs amp-seconds, and the suite says how many",
    ),
    Scenario(
        "quiet-bus",
        "The bus goes quiet for two minutes",
        "Шина молчит две минуты",
        420,
        quiet_bus,
        "a careful consumer falls to zero within half a second of the last limit it heard",
    ),
    Scenario(
        "quiet-bus-reckless",
        "The same silence, with a careless charger",
        "То же молчание, но зарядка беспечная",
        420,
        quiet_bus_reckless,
        "the same bus fault with a charger that keeps the last limit for ever: cells over the ceiling",
    ),
    Scenario(
        "greedy",
        "A charger that ignores the limits",
        "Зарядка, которая игнорирует лимиты",
        420,
        greedy_consumer,
        "the contactor is the only thing left, and it is what opens",
    ),
    Scenario(
        "empty",
        "Down to the floor",
        "Разряд до нижней границы",
        900,
        empty_pack,
        "the discharge limit tapers to nothing before any cell reaches its floor",
    ),
)

BY_ID = {scenario.id: scenario for scenario in SCENARIOS}


def play(scenario: Scenario, *, link: str | None = None, sample_s: float = 2.0) -> Trace:
    """Run one scenario end to end and hand back the trace, named."""
    rig = scenario.make(link)
    every = None
    if scenario.id == "cold-morning":
        every = _warming(rig, -6.0, 9.0, 600.0)
    try:
        trace = run(rig, scenario.seconds, every=every, sample_s=sample_s)
    finally:
        rig.wire.close()  # a real link holds a socket; a trace does not need one
    trace.name = scenario.id
    return trace
