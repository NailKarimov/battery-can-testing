# Test plan — battery-can-testing

Structure after ISO/IEC/IEEE 29119-3. One page, because the project is one component and the bus it speaks on.

## 1. Context

| Item               | Value                                                                                                                                                      |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Item under test    | `battery_lab` 1.0.0 — the management board of a 16-cell LiFePO₄ pack, the charger that is supposed to obey it, and the CAN bus between them                |
| Purpose            | Show, on a portfolio project, how a safety law is tested: in current that actually flowed and millivolts that actually appeared, not in assertions about flags |
| Audience           | Interviewers and reviewers, including those who do not read code; hence the visual page beside the report                                                   |
| Test levels        | Component and component-integration. No system level: there is no product around the component                                                              |
| Standards involved | ISO 11898-1 for CAN arbitration and the error counters; ISO 14229 (UDS) for the diagnostic services; ISO 15765-2 (ISO-TP) for segmentation; the identifier and signal layout follows the Victron CAN-bus-BMS convention that most LiFePO₄ packs on the market speak |

## 2. What is in scope

1. **The law.** How much current the pack will take and give, from cell voltages, temperatures, the measured
   current and the age of that measurement: the taper, the two margins, the cold refusal, the thermal derating.
2. **The five hard faults.** A cell over its ceiling, a cell under its floor, a pack too hot, more current than
   the pack is rated for, and a measurement that has gone stale. Each opens the contactor and publishes zero.
3. **The latch, over time.** What it takes to close a contactor again: the cell must come back below a recovery
   line and stay there for a quiet period, and three trips without a settled minute between them lock the pack
   out for five minutes.
4. **Three promises, over whole runs.** Amp-seconds past the limit the BMS published; amp-seconds past the limit
   the charger had actually heard; millivolts past the cell's own full line; contactor operations. Measured over
   nine runs, each with a written budget.
5. **Obedience.** What the charger does with the limits it hears: it never exceeds the lower of its own rating
   and the pack's; a limit it has not heard for 400 ms means zero; it comes down faster than it goes up. And the
   charger that does none of that, which is a scenario rather than a defect.
6. **The frame.** Every signal of every message into eight bytes and back: Intel and Motorola byte order, signed
   and unsigned, scale and offset, clipping rather than wrapping, and a frame of the wrong length refused.
7. **Bus faults.** Frames dropped at random, a bus that goes silent, the transmit error counter, the error
   warning at 96 and bus-off at 256 with automatic recovery, and arbitration by identifier.
8. **Diagnostics.** UDS sessions and their S3 timeout; every data identifier the server claims; every negative
   response code; seed-and-key with its attempt limit and delay; fault codes stored, read by status mask and
   cleared; ISO-TP single frames, first and consecutive frames, flow control, and a segment out of order.
9. **Link equivalence.** The same charge carried over a bus in memory, over python-can's virtual bus and over a
   real SocketCAN `vcan0`, compared decision by decision and by the energy that ended up in the pack.
10. **Robustness.** Hypothesis over generated readings, including ones no battery would produce: the published
    limits are never outside the pack's rating, a full cell is never offered charge, a frozen pack is never
    offered charge, a hard fault always opens the contactor, and the diagnostic server answers any bytes at all
    without raising.
11. **The visual page.** Seven views open, the language switch works, the charts are drawn from the real runs,
    and the JavaScript twin decides exactly like the Python BMS.

## 3. What is out of scope

- Real hardware. There is no pack, no contactor and no charger; a real one would also be tested on a bench with a
  programmable load, and that bench is not something a portfolio repository can contain.
- Cell chemistry beyond what the model needs. The OCV curve, the internal resistance and the thermal behaviour are
  plausible for LiFePO₄ at the scale the tests work on, and no more than that. A real pack's model comes from
  measurements of real cells.
- Balancing. The pack can be out of balance and the BMS reacts to the cell that leads, but the balancing circuit
  itself — when to bleed a cell, and how much — is a subject of its own.
- State-of-health estimation, cycle counting and calendar ageing.
- CAN FD. The bus here is classical CAN 2.0A at 500 kbit/s with eight-byte frames, which is what packs of this
  class use. FD would change the frame layout and nothing else in the law; see section 7.
- Functional safety process (ISO 26262 work products). The behaviour a safety case would rest on is tested; the
  process artefacts around it are not.
- Performance and endurance. The suite proves behaviour, not throughput.

## 4. Approach

| Technique                   | Where                                        | Why                                                                                                            |
| ----------------------------- | ---------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| Functional, over whole runs | `test_promises`                              | A BMS can publish a correct limit every 100 ms and still let a cell go over its ceiling                        |
| Specification-based         | `test_signals`, `test_uds`, `test_bus_faults` | The DBC, ISO 14229 and ISO 11898-1 say what the bytes and the counters must do                                 |
| Boundary values             | `test_limits`                                | Every line of the voltage window, exactly on it and either side: 3.400, 3.550, 3.650, 2.900, 2.600, 2.500 V    |
| State transitions           | `test_latch`                                 | Healthy, faulted, waiting to recover, locked out — and every edge between them, over a clock                   |
| Fault injection             | `test_bus_faults`, `test_promises`           | Lost frames, silence and a charger that does not listen are the conditions the contactor exists for            |
| Negative testing            | `test_signals`, `test_uds`                   | A short frame, a value too big for its signal, a request from the wrong session, a key that is wrong three times |
| Property-based (Hypothesis) | `test_robustness`, `test_signals`            | Invariants that must hold on readings nobody wrote, including ones no battery produces                         |
| Cross-implementation        | `test_signals`, `test_links`, `twin.test.mjs` | The hand-written layout against `cantools`; three links against each other; the page's twin against Python     |
| Mutation testing            | `scripts/mutants.py`                         | 37 planted bugs measure whether the suite would notice a real one                                              |

Each test carries one claim, written as the docstring sentence. Collection fails without it, so the report and the
visual page cannot drift from the code.

**What a budget is.** The promises are not "never". Between the BMS deciding and the charger obeying there is
always current the BMS has already forbidden: the publish cycle, the frame on the wire, and a power stage that
cannot step to zero. A suite that demanded zero amp-seconds would be demanding a different universe. Each run
therefore has a budget, written in `tests/test_promises.py` as plain numbers, and the measured values are
published in the report and on the page.

## 5. Test environment

| Item         | Value                                                                                                        |
| -------------- | -------------------------------------------------------------------------------------------------------------- |
| Runtime      | Python 3.12 on Linux; Node.js 24 for the twin; Chromium through Playwright for the page                      |
| Dependencies | pytest, pytest-timeout, Hypothesis, python-can, cantools, allure-pytest, ruff, mypy                          |
| Links        | `LINK=memory` (default), `virtual` (python-can's own virtual bus), `vcan` (SocketCAN, needs `vcan0` up)      |
| Clock        | Simulated. The rig advances 20 ms at a time only when a test asks it to; thirty minutes runs in milliseconds |
| CI           | GitHub Actions: lint, type check, three passes of the suite, page build, twin check, browser tests           |

The law suites are marked `once` and run in the `memory` pass only: a cell does not care which cable its limit
came down, and the claim that it does not is itself tested by `test_links`, which builds all three inside that
same pass. The SocketCAN tests skip with an explanation on a machine without `vcan0`; CI brings one up.

## 6. Entry and exit criteria

**Entry.** The package installs, `ruff` and `mypy` are clean.

**Exit.** All three passes green and the browser tests green; `build_pages.py --check` leaves no text
untranslated; the twin check reports no difference over the recorded decisions, charger runs, frames and
diagnostic session; the mutation check catches 37 of 37 with the control run passing; every finding recorded in
the test report with its fix.

## 7. Risks

| Risk                                                                   | Handling                                                                                                    |
| ------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------- |
| A BMS tested against its own pack model passes by agreeing with it     | The promises are measured in current the model actually moved and voltages it actually reached, and the pack is mutated too |
| Budgets tuned until the tests pass                                     | Budgets are round numbers with headroom, written per run, and the measured values are published             |
| A test passes because it asserts what the code happens to do           | Mutation testing: 37 planted bugs must each turn some test red. Four of them did not, the first time        |
| The frame layout is tested with the library that produced it           | `wire.py` lays the bits out by hand; `cantools` reads the DBC independently and the two are compared        |
| The visual page shows something other than the real BMS                | The twin reproduces 2,040 recorded decisions; a single difference fails the build                           |
| Classical CAN only, where the industry is moving to CAN FD             | The layout code is a table of start bit, length, byte order, scale and offset, and FD changes the frame size rather than the table. The DBC and `wire.py` would both need a payload longer than eight bytes; nothing in the law would move |
| A scenario the author happened to think of                             | Hypothesis generates 1,500 readings for the twin vectors and several hundred per property test             |

## 8. Deliverables

Allure report, the seven-view visual page, `docs/test-report.md`, `mutants-result.md`, and the evidence files
`evidence/run-<link>.json`.
