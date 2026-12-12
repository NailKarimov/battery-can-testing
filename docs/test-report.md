# Test summary report — battery-can-testing

Structure after ISO/IEC/IEEE 29119-3, clause 5.8. Numbers in this document are produced by the run described in
section 2; the live versions are on the [visual page](https://nailkarimov.github.io/battery-can-testing/battery-can.html)
and in the [Allure report](https://nailkarimov.github.io/battery-can-testing/index.html).

## 1. What was tested

`battery_lab` 1.0.0: the management board of a 16-cell LiFePO₄ pack, the pack model it protects, the consumer on
the other end of the CAN bus, the frame layer between them and the diagnostic server inside the BMS. The plan is
[`test-plan.md`](test-plan.md).

## 2. Results

| Pass                          | Collected | Run here | Passed | Failed | Skipped here |
| ------------------------------- | ----------: | ---------: | -------: | -------: | -------------: |
| `LINK=memory` (in-memory bus)   |        98 |       98 |     97 |      0 |            1 |
| `LINK=virtual` (python-can)     |        98 |        7 |      7 |      0 |           91 |
| `LINK=vcan` (SocketCAN)         |        98 |        7 |      — |      — |           91 |
| Browser tests of the page       |        31 |       31 |     31 |      0 |            0 |

Ninety-one tests skip outside the memory pass on purpose: they are about the law, and a cell does not care which
cable its limit came down. The seven that are about the wire run everywhere. The one skip in the memory pass is
the SocketCAN test on a machine with no `vcan0` interface; its skip message names the two commands that create
one. The `vcan` column is empty because this machine has no CAN interface in its kernel; CI brings one up with
`ip link add dev vcan0 type vcan` and runs that pass for real.

Beyond pytest:

| Check                                            | Result                                                                                            |
| -------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| Mutation check (`scripts/mutants.py`)            | 37 planted bugs, 37 caught, control run passing                                                    |
| JavaScript twin (`site/test/twin.test.mjs`)      | 2,040 recorded decisions, 12 charger runs, 360 frames and a 14-step diagnostic session, no difference |
| Page build (`build_pages.py --check`)            | no untranslated text                                                                               |
| `ruff check`, `ruff format --check`, `mypy`      | clean                                                                                               |

### The nine runs

Measured by playing the real scenarios through the real BMS. The budget is the number written in
`tests/test_promises.py`; the measurement is what the run produced.

| Run                                    | Over the published limit | Budget | Past the full line | Contactor ops | Energy        |
| ---------------------------------------- | -------------------------: | -------: | -------------------: | --------------: | --------------- |
| A top-up from 90 %                     |                   9.9 A·s |     30 |               0 mV |             0 | 199 Wh in     |
| A pack out of balance                  |                   8.9 A·s |     30 |               0 mV |             0 | 127 Wh in     |
| Six below zero, then a thaw            |                  25.2 A·s |     60 |               0 mV |             0 | 742 Wh in     |
| A hot afternoon                        |                   6.3 A·s |     30 |               0 mV |             0 | 1,131 Wh in   |
| One frame in seven is lost             |                  11.1 A·s |     60 |               0 mV |             0 | 172 Wh in     |
| The bus goes quiet for two minutes     |                   6.0 A·s |     30 |               0 mV |             0 | 117 Wh in     |
| The same silence, careless charger     |               2,809.2 A·s |      — |             100 mV |             1 | 143 Wh in     |
| A charger that ignores the limits      |                  58.4 A·s |      — |               0 mV |             5 | 3 Wh in       |
| Down to the floor                      |                   9.3 A·s |     30 |               0 mV |             0 | 225 Wh out    |

The last three rows have no budget because they are not promises: they are the two chargers the contactor exists
for, measured so that the difference between obeying and not obeying is a number rather than an opinion. The
careless charger is 470 times worse than the careful one on the same bus, in the same fault, with the same pack.

The amp-seconds in the first six rows are not slack. Between the BMS deciding and the charger obeying there is a
publish cycle (100 ms), a frame on the wire (0.22 ms at 500 kbit/s) and a power stage that moves at 80 A/s. At
40 A that is about 4 A·s per step down, and a run that tapers from 100 A to nothing takes many steps. The tour
view of the page lets a reader move those three numbers and watch the bill change.

### Where the lossy bus shows up

`lossy-bus` loses 15 % of the frames carrying limits and is the only run where the two amp-second measurements
differ: 11.1 A·s over what the BMS published, 4.3 A·s over what the charger had actually heard. The gap, 6.8 A·s,
is the price of the wire — current the charger was obeying faithfully, against a limit the BMS had already moved
on from. Keeping the two numbers apart is what makes a lossy bus measurable instead of arguable.

## 3. Findings

All three were found by measurement, in this project's own code, and fixed. No defects are open.

### BC-1 — a contactor is not a fuse

**What happened.** The first version cleared a latched fault as soon as the pack looked calm for five seconds and
closed the contactor again. Against the greedy charger — one that asks for 220 A and ignores every limit it is
sent — this produced a cycle: close, over-current, open, cool, close. The run measured **93 contactor operations
and 40,252 A·s over the published limit in seven minutes**.

**Why it matters.** A contactor is rated for a few thousand operations under load. Ninety-three in seven minutes
is a destroyed part in an afternoon, and every one of those operations is also the house going dark.

**Why no test caught it at first.** Every test asserted what a protection scheme should assert: that the fault
latched, that the contactor opened, that nothing was published. All of that was true, ninety-three times.
Counting the operations is what turned a passing test into a finding.

**The fix.** Three trips without a settled minute between them lock the pack out for five minutes
(`retries_before_lockout`, `lockout_s`, `settled_s` in `bms.py`). After it: **5 operations, 58.4 A·s**.

### BC-2 — charging had a margin, discharging did not

**What happened.** The charge limit reaches zero at 3.550 V, a hundred millivolts below the 3.650 V that opens
the contactor. The discharge limit, written to look symmetrical, reached zero at 2.500 V — which *is* the hard
floor. The `empty` run therefore ended with the lowest cell at exactly 2.500 V and the contactor opening on a
pack that was merely flat.

**Why it matters.** The margin is not decoration: it is what makes the difference between a controlled stop and a
protection event. Discharging deserves the same one, and an inverter that stops at 2.600 V is an inverter whose
owner never sees a fault code.

**The fix.** A separate `cell_empty_v = 2.600` line that the discharge taper aims at. After it, the lowest cell
in the `empty` run stops at 2.600 V and the contactor is not needed. `test_the_discharge_limit_also_stops_short_of_its_hard_floor`
pins it.

### BC-3 — the code that was deleted after being measured

**What happened.** An early version damped its own published limits with a slew limiter, on the reasoning that a
taper reacting to a voltage that the charger's own current affects is a feedback loop, and feedback loops
oscillate.

**What the measurement said.** Probes with the limiter and without it, at charger ramp rates of 25 A/s and
300 A/s, at 25 °C and at −2 °C, produced identical numbers: the same two contactor operations, the same
amp-seconds, the same overshoot. There was no oscillation to damp.

**Why.** The taper reads the terminal voltage, which already contains I·R. Less current lowers the very voltage
the taper is reacting to, so the loop damps itself. The limiter was solving a problem the physics had already
solved, while adding a state variable and a configuration constant to a safety-critical class.

**The fix.** Deleted, with the reasoning written into the docstring of `bms.py` so the next person does not add it
back.

### Four bugs that walked through the suite

Not a defect in the system under test, but the most useful thing the mutation check did. The first full run
planted 37 bugs and **four of them survived**: a recovery that cleared while the cell was still high, a quiet
period that was never restarted, a trip counter forgiven by one healthy reading, and a published charge voltage
set to the hard ceiling instead of the full line.

All four live in the part of the BMS that is about *time* rather than about one reading, and every scenario in
`test_promises` happens to bring a faulted cell down past the recovery line and keep it there — so no run could
tell a BMS that waits properly from one that does not. `tests/test_latch.py` exists because of this, and the
published charge voltage now has a test of its own. A suite of ninety-odd tests had a hole in it exactly where
the state machine was, and only mutation testing found it.

Two further mutants turned out to be *equivalent* — changes that no input could reach, because a defensive clamp
sat on a branch that the early return above it had already made impossible. Those were not covered with a test;
the dead clamps were removed, leaving one clamp on the path that is genuinely reachable (a cell below the empty
line), and the mutants were re-pointed at it.

### The control run that went red

Worth recording because it is the failure mode of mutation testing itself. One full run reported
37 of 37 caught with the control run failing, and a result like that is worse than no result: when
the suite fails without a planted bug, every mutant looks caught.

The cause was not a bug in the code. Hypothesis fails an example that takes longer than its
deadline, and the mutation check runs several copies of the whole suite at once on two cores, where
a property example can easily take a quarter of a second. The suite was green on an idle machine
and red under its own load.

The fix is one line in `tests/conftest.py`: a Hypothesis profile with no deadline, because these
properties are about values and not about speed. The script's exit code already treats a failed
control as a failure; what was missing was a reason to read it, which is why the control line is
now printed first and recorded in `evidence/mutants.json`.

### The property test that passed 400 times and then did not

The first CI run on a real machine failed one property test — not on a counterexample, but on a
Hypothesis health check: `test_a_cell_at_or_past_the_full_line_is_never_offered_charge` generated
eight usable readings and threw away fifty. It had been written with `assume(cell_max_v >=
cell_full_v)` over a strategy that puts a cell anywhere between 1.5 V and 4.5 V, so three readings
in four were discarded, and whether the run tripped the check depended on the order the examples
came in.

Hypothesis was right, and the fix was not to suppress the check: a run that spends most of its
examples on inputs it then discards is both slow and thin. Both filtering properties now build the
condition into the strategy — a full cell, or one of the five hard faults injected into an
otherwise ordinary reading — so every example exercises the rule it is about. The same applies to
the readings' age: generating four stale readings in five proves the stale-sensor fault over and
over while the live paths of the law go unvisited.

## 4. Deviations from the plan

- **CAN FD is not tested**, as section 3 of the plan says. It would change the frame size and nothing in the law.
- **The SocketCAN pass needs an interface**, so on a developer machine without `vcan0` three tests skip with the
  commands that create one in the skip message. CI has no such gap.
- **No balancing circuit.** The pack can be out of balance and the BMS reacts to the cell that leads, but what to
  do about it is out of scope.

## 5. Evaluation

The suite does what the plan asks of it. The three promises are measured in units an engineer would defend, every
line of the voltage window is tested on both sides, the state machine around the contactor now has tests of its
own, and the frame layout is held to an independent reading of the DBC rather than to the library that produced
it. The mutation check catches 37 of 37 after the four holes it found were filled.

What would make it better: a real pack on a bench, with a programmable load and a thermal chamber, to replace a
model that is plausible with measurements that are true; and a second BMS implementation — a real one, from a
real pack — to point the same test suite at, which is the test that would say something about the industry rather
than about this repository.
