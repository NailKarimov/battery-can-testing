# Mutation check

**37/37 planted bugs caught.** Control runs without a planted bug: passed.

| Id | File | Planted bug | Result | Tests that failed |
| --- | --- | --- | --- | --- |
| BM01 | `src/battery_lab/bms.py` | Charging stops at the hard ceiling instead of a margin below it, so the overshoot lands on the cell | caught | 2 |
| BM02 | `src/battery_lab/bms.py` | A frozen pack is charged anyway, which is how lithium plates onto an anode | caught | 5 |
| BM03 | `src/battery_lab/bms.py` | The warmest cell decides whether it is too cold, so the coldest one is charged while frozen | caught | 2 |
| BM04 | `src/battery_lab/bms.py` | Tapering never starts, so full current runs until the cell is full and then stops dead | caught | 12 |
| BM05 | `src/battery_lab/bms.py` | The taper is measured to the wrong ceiling, so it never reaches zero where it should | caught | 12 |
| BM06 | `src/battery_lab/bms.py` | The taper runs the wrong way: the fuller the cell, the more current is offered | caught | 10 |
| BM07 | `src/battery_lab/bms.py` | Charge current is never derated for heat: it is full current right up to the thermal fault | caught | 1 |
| BM08 | `src/battery_lab/bms.py` | The discharge taper aims at the hard floor again, undoing finding BC-2 | caught | 2 |
| BM09 | `src/battery_lab/bms.py` | Discharge tapering starts 300 mV too late, so the pack is pulled hard until it is nearly flat | caught | 1 |
| BM10 | `src/battery_lab/bms.py` | A cell below the empty line publishes a negative discharge limit, which means whatever the reader guesses | caught | 1 |
| BM11 | `src/battery_lab/bms.py` | The published charge voltage is the hard ceiling times sixteen, so a CV charger sits on the limit | caught | 2 |
| BM12 | `src/battery_lab/bms.py` | A measurement from any time at all is treated as current, so a dead sensor reads as a healthy pack | caught | 3 |
| BM13 | `src/battery_lab/bms.py` | Only charging counts as over-current, so a short circuit on the load side is not a fault | caught | 1 |
| BM14 | `src/battery_lab/bms.py` | A fault never latches the first time, so the contactor stays closed through it | caught | 17 |
| BM15 | `src/battery_lab/bms.py` | The lockout is gone: the BMS re-closes into the same fault for ever, which is finding BC-1 | caught | 3 |
| BM16 | `src/battery_lab/bms.py` | A high-cell fault clears while the cell is still high, so the contactor chatters at the ceiling | caught | 2 |
| BM17 | `src/battery_lab/bms.py` | Recovery needs no quiet period at all, so one calm reading re-closes the contactor | caught | 4 |
| BM18 | `src/battery_lab/bms.py` | The quiet period is not restarted when things go wrong again, so old calm counts for new trouble | caught | 1 |
| BM19 | `src/battery_lab/bms.py` | One healthy reading forgives every trip, so the lockout can never be reached | caught | 2 |
| BM20 | `src/battery_lab/bms.py` | The lockout is announced and then ignored | caught | 3 |
| BM21 | `src/battery_lab/consumer.py` | A limit heard once is trusted for ever: exactly the reckless charger, now shipped as the normal one | caught | 5 |
| BM22 | `src/battery_lab/consumer.py` | The two limits are swapped, so a full pack is charged at the discharge limit | caught | 18 |
| BM23 | `src/battery_lab/consumer.py` | The charger takes what it wants and ignores the limit entirely | caught | 18 |
| BM24 | `src/battery_lab/consumer.py` | Coming down is as slow as going up, so every published cut takes four times as long to land | caught | 3 |
| BM25 | `src/battery_lab/consumer.py` | The ramp rates are the wrong way round: brisk going up, leisurely coming down | caught | 3 |
| BM26 | `src/battery_lab/wire.py` | Every signal is laid out little-endian, so the big-endian alarm word reads as nonsense | caught | 5 |
| BM27 | `src/battery_lab/wire.py` | A big-endian signal is written with its bits in the wrong order | caught | 5 |
| BM28 | `src/battery_lab/wire.py` | A negative current decodes as about 6,553 amps, because the sign is never undone | caught | 7 |
| BM29 | `src/battery_lab/wire.py` | A value past the end of a signed signal wraps round, so too much charge reads as discharge | caught | 1 |
| BM30 | `src/battery_lab/wire.py` | The offset is dropped, so temperatures in kelvin are reported as kelvin | caught | 3 |
| BM31 | `src/battery_lab/wire.py` | A short frame is decoded anyway, from whatever bytes happen to be there | caught | 1 |
| BM32 | `src/battery_lab/bus.py` | The transmit error counter never climbs, so a node that cannot transmit never goes bus-off | caught | 2 |
| BM33 | `src/battery_lab/bus.py` | Bus-off comes ten times too late, long after the standard says to stop talking | caught | 2 |
| BM34 | `src/battery_lab/bus.py` | Arbitration is backwards: the least urgent identifier wins the bus | caught | 1 |
| BM35 | `src/battery_lab/uds.py` | A diagnostic session never times out, so a tester unplugged mid-job leaves the ECU unlocked | caught | 2 |
| BM36 | `src/battery_lab/uds.py` | Keys can be guessed without limit, at bus speed | caught | 1 |
| BM37 | `src/battery_lab/uds.py` | Out-of-order segments are stitched together as if they had arrived in order | caught | 1 |
