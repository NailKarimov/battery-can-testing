"""The battery: sixteen LiFePO4 cells, a contactor, and the arithmetic that makes them behave.

Nothing here is under test. This is the world the BMS has to protect, and it exists so that the
tests can ask the only question that matters about a battery: did any cell ever go outside the
window the datasheet allows? A model that flatters the BMS would make every test above it
meaningless, so the awkward parts of a real pack are in: the cells are not identical, the one that
is fullest reaches the ceiling first, cold cells have more internal resistance, and the voltage a
meter reads is not the voltage of the chemistry — it is that plus the current times the resistance,
which is why a pack can look full under charge and settle back a hundred millivolts later.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CELLS = 16
NOMINAL_AH = 50.0

# Open-circuit voltage of one LiFePO4 cell against state of charge. The flat middle is what makes
# these cells pleasant to live with and horrible to measure: between 20 % and 90 % the voltage says
# almost nothing about how full the cell is.
OCV_CURVE: list[tuple[float, float]] = [
    (0.00, 2.500),
    (0.05, 3.000),
    (0.10, 3.150),
    (0.20, 3.230),
    (0.50, 3.280),
    (0.80, 3.310),
    (0.90, 3.330),
    (0.95, 3.380),
    (0.98, 3.480),
    (1.00, 3.650),
]


def ocv(soc: float) -> float:
    """The resting voltage of a cell at this state of charge, in volts."""
    soc = max(0.0, min(1.0, soc))
    for index in range(1, len(OCV_CURVE)):
        left, right = OCV_CURVE[index - 1], OCV_CURVE[index]
        if soc <= right[0]:
            span = right[0] - left[0]
            share = 0.0 if span == 0 else (soc - left[0]) / span
            return left[1] + share * (right[1] - left[1])
    return OCV_CURVE[-1][1]  # pragma: no cover - the loop covers soc <= 1


@dataclass
class Cell:
    """One cell: its charge, its temperature, and the two ways it differs from its neighbours."""

    capacity_ah: float = NOMINAL_AH
    soc: float = 0.5
    temperature_c: float = 25.0
    resistance_mohm: float = 0.6  # at 25 °C; cold cells are stiffer

    def resistance(self) -> float:
        """Internal resistance in ohms, higher when cold. Below freezing a cell is twice as stiff."""
        factor = 1.0 + 0.04 * max(0.0, 25.0 - self.temperature_c)
        return (self.resistance_mohm / 1000.0) * min(3.0, factor)

    def voltage(self, current_a: float) -> float:
        """What a meter on the terminals reads: the chemistry plus the push of the current."""
        return ocv(self.soc) + current_a * self.resistance()

    def advance(self, current_a: float, seconds: float, ambient_c: float) -> None:
        """Move charge in or out, and let the cell warm from its own losses and cool to the room."""
        self.soc = max(0.0, min(1.0, self.soc + (current_a * seconds / 3600.0) / self.capacity_ah))
        heat = current_a * current_a * self.resistance()  # watts into the cell
        mass_j_per_k = 1600.0  # a 50 Ah prismatic cell, roughly
        cooling = (self.temperature_c - ambient_c) * 2.5  # a cell in a ventilated cabinet
        self.temperature_c += (heat - cooling) * seconds / mass_j_per_k


@dataclass
class Contactor:
    """The thing that physically connects the battery. It is not a transistor.

    Every operation wears it: the contacts weld a little more each time they break current. A BMS
    that opens and closes it every few seconds has not protected the battery, it has destroyed the
    cheapest part of the system, so the tests count operations the way the other projects count
    watt-hours.
    """

    closed: bool = True
    operations: int = 0
    closed_for_s: float = 0.0
    open_for_s: float = 0.0

    def set(self, closed: bool) -> None:
        if closed == self.closed:
            return
        self.closed = closed
        self.operations += 1
        self.closed_for_s = 0.0
        self.open_for_s = 0.0

    def advance(self, seconds: float) -> None:
        if self.closed:
            self.closed_for_s += seconds
        else:
            self.open_for_s += seconds


@dataclass
class Pack:
    """Sixteen cells in series, a contactor, and the current that is actually flowing."""

    cells: list[Cell] = field(default_factory=list)
    contactor: Contactor = field(default_factory=Contactor)
    ambient_c: float = 25.0
    clock: float = 0.0
    current_a: float = 0.0  # positive charges the pack, negative discharges it
    charged_ah: float = 0.0
    discharged_ah: float = 0.0
    energy_in_wh: float = 0.0
    energy_out_wh: float = 0.0

    @classmethod
    def build(cls, *, soc: float = 0.5, ambient_c: float = 25.0, spread: float = 0.015) -> Pack:
        """A pack with the small differences every real pack has.

        One cell is a little smaller and a little fuller than the rest: that cell will reach the
        ceiling first, which is the whole reason a charger has to taper rather than stop.
        """
        cells = []
        for index in range(CELLS):
            lean = spread * (index / (CELLS - 1) - 0.5) * 2  # -spread … +spread across the string
            cells.append(
                Cell(
                    capacity_ah=NOMINAL_AH * (1.0 - abs(lean) * 0.5),
                    soc=max(0.0, min(1.0, soc + lean)),
                    temperature_c=ambient_c,
                )
            )
        return cls(cells=cells, ambient_c=ambient_c)

    # ---- what the BMS is allowed to look at ---------------------------------------------------

    def voltage(self) -> float:
        return sum(cell.voltage(self.current_a) for cell in self.cells)

    def cell_voltages(self) -> list[float]:
        return [cell.voltage(self.current_a) for cell in self.cells]

    def max_cell_v(self) -> float:
        return max(self.cell_voltages())

    def min_cell_v(self) -> float:
        return min(self.cell_voltages())

    def max_temperature_c(self) -> float:
        return max(cell.temperature_c for cell in self.cells)

    def soc(self) -> float:
        """What a coulomb counter would say: the average of the cells, not the fullest one."""
        return sum(cell.soc for cell in self.cells) / len(self.cells)

    # ---- time ----------------------------------------------------------------------------------

    def offer(self, current_a: float) -> None:
        """What the outside world is pushing into (or pulling out of) the pack right now."""
        self.current_a = current_a if self.contactor.closed else 0.0

    def advance(self, seconds: float) -> None:
        current = self.current_a if self.contactor.closed else 0.0
        volts = self.voltage()
        for cell in self.cells:
            cell.advance(current, seconds, self.ambient_c)
        amp_hours = abs(current) * seconds / 3600.0
        if current > 0:
            self.charged_ah += amp_hours
            self.energy_in_wh += volts * current * seconds / 3600.0
        else:
            self.discharged_ah += amp_hours
            self.energy_out_wh += volts * -current * seconds / 3600.0
        self.contactor.advance(seconds)
        self.clock += seconds
