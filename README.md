# battery-can-testing

[![Tests](https://github.com/NailKarimov/battery-can-testing/actions/workflows/tests.yml/badge.svg)](https://github.com/NailKarimov/battery-can-testing/actions/workflows/tests.yml)
[![Allure report](https://img.shields.io/badge/report-Allure-orange)](https://nailkarimov.github.io/battery-can-testing/index.html)
[![Release](https://img.shields.io/github/v/release/NailKarimov/battery-can-testing)](https://github.com/NailKarimov/battery-can-testing/releases)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/NailKarimov/battery-can-testing?quickstart=1)

### ▶ Open online

| Page                                                                                                            | What it is                                                                           |
| --------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| **[What this is, in two minutes](https://nailkarimov.github.io/battery-can-testing/battery-can.html#tour)**     | the law in one picture you can push on, and why a limit always arrives late          |
| **[Nine runs](https://nailkarimov.github.io/battery-can-testing/battery-can.html#runs)**                        | a top-up, a frozen morning, a bus that drops frames — each played for real           |
| **[Eight bytes](https://nailkarimov.github.io/battery-can-testing/battery-can.html#wire)**                      | type a value into a signal and watch which bits of which bytes carry it              |
| **[When the bus fails](https://nailkarimov.github.io/battery-can-testing/battery-can.html#bus)**                | the same two and a half minutes of silence, with two different chargers              |
| **[Workshop tester](https://nailkarimov.github.io/battery-can-testing/battery-can.html#diag)**                  | a working UDS tester: sessions, the seed-and-key lock, fault codes                   |
| [Last test run, replayed](https://nailkarimov.github.io/battery-can-testing/battery-can.html#tests)             | every check as one sentence, with the amp-seconds it measured                        |
| [Bug hunt](https://nailkarimov.github.io/battery-can-testing/battery-can.html#bugs)                             | 37 planted bugs and the tests that caught each                                       |
| [Allure test report](https://nailkarimov.github.io/battery-can-testing/index.html)                              | latest CI run, the suite over three kinds of CAN link                                |

Click these links: opening an `.html` file in the file list shows its source code, GitHub does not run it.

[![The same silence, two chargers: one stops at 93 %, the other pushes a cell to its ceiling](docs/img/silence.png)](https://nailkarimov.github.io/battery-can-testing/battery-can.html#bus)

A lithium battery pack cannot be charged like a phone. Push current into a cell that is already full and it is
damaged; push current into a frozen one and metal plates onto the inside and never comes off. So every pack has a
management board — a BMS — whose whole job is to know where the cells are and to say, on a CAN bus, a few times a
second, how much current they will take.

And then nothing makes anyone obey. The charger is a separate box, often from a separate company, and the only
thing that can physically stop the current is a contactor inside the pack: a relay that protects the cells and, in
the same instant, switches the house off.

This project is a model of that pair — a 16-cell LiFePO₄ pack, its BMS, and a consumer on the other end of the
wire — and a **Python + pytest** suite that measures, in amp-seconds and millivolts, what happens when one of them
stops listening. The headline number: a charger that keeps the last limit it heard pushes **2.8 kA·s** past the
published limit and **100 mV** past the cell's own full line during a two-and-a-half-minute bus silence. The same
silence, with a charger that times out after 400 ms, costs **6 A·s** and **0 mV**.

The project is built to be shown to people who do not read code. Every test is one plain sentence, and one page
turns the run into pictures: [open it](https://nailkarimov.github.io/battery-can-testing/battery-can.html).

## At a glance

| Row                | Content                                                                                                                                                                                                 |
| -------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| System under test  | A BMS (`src/battery_lab/bms.py`), the pack it protects (`pack.py`), the charger that is supposed to obey it (`consumer.py`), the CAN layer they speak over (`wire.py`, `bus.py`) and its diagnostic server (`uds.py`) |
| Language and tools | Python 3.12; pytest, Hypothesis, python-can, cantools, SocketCAN, Allure, ruff, mypy; Playwright and Node.js for the visual page                                                                        |
| Protocols          | CAN 2.0A at 500 kbit/s with a real DBC (Victron CAN-bus-BMS identifiers), UDS (ISO 14229) over ISO-TP (ISO 15765-2)                                                                                      |
| Types of testing   | Behaviour over whole runs, boundary (every line of the voltage window), state transitions (the fault latch and its lockout), negative, fail-safe, fault injection on the bus, property-based fuzzing, protocol conformance, cross-implementation |
| Tests              | 129: 98 behaviour tests plus 31 browser tests of the visual page. The seven that are about the wire run over all three links — a bus in memory, python-can's virtual bus and a real SocketCAN `vcan0` — and the rest run once, because a cell does not care which cable its limit came down |
| Test quality       | 37 planted bugs, caught (`scripts/mutants.py`); the JavaScript twin reproduces 2,040 recorded decisions, 12 charger runs, 360 frames and a whole diagnostic session, number for number                   |
| Reports            | [Allure](https://nailkarimov.github.io/battery-can-testing/index.html) · [visual page](https://nailkarimov.github.io/battery-can-testing/battery-can.html) · [mutation table](https://nailkarimov.github.io/battery-can-testing/mutants/result.md) |

## What is tested

| Suite              | What it proves                                                                                                                |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `test_promises`    | Over nine whole runs: amp-seconds past the published limit, millivolts past the cell's full line, contactor operations        |
| `test_limits`      | The law rule by rule: the taper, both margins, the cold refusal, the thermal derating, the five hard faults                   |
| `test_latch`       | What it takes to close a contactor again — the recovery line, the quiet period, and the lockout after three trips             |
| `test_obedience`   | The charger's three rules, including the timeout whose absence is the headline run                                            |
| `test_signals`     | Every message against `cantools` reading the real DBC: byte order, sign, scale, offset, clipping, wrong length                |
| `test_bus_faults`  | Lost frames, silence, the transmit error counter, bus-off and recovery, arbitration by identifier                             |
| `test_uds`         | Sessions, every data identifier, every negative response code, seed-and-key with its attempt limit, DTCs, ISO-TP segmentation |
| `test_robustness`  | Hypothesis: no generated reading, however strange, makes the BMS publish something outside the pack's rating                  |
| `test_links`       | The same charge over three links, decision for decision, and the bytes python-can really carried                              |
| `test_pages`, `twin.test.mjs` | The visual page works in a browser, and its JavaScript twin decides exactly like the Python BMS                    |

## The nine runs

Measured, not asserted. This table is produced by playing the real scenarios through the real BMS.

| Run                               | Length | Over the published limit | Past the full line | Contactor | Into the pack |
| ----------------------------------- | -------: | -------------------------: | -------------------: | ----------: | --------------: |
| A top-up from 90 %                |  10 min |                   9.9 A·s |               0 mV |         0 |       199 Wh |
| A pack out of balance             |  15 min |                   8.9 A·s |               0 mV |         0 |       127 Wh |
| Six below zero, then a thaw       |  30 min |                  25.2 A·s |               0 mV |         0 |       742 Wh |
| A hot afternoon                   |  15 min |                   6.3 A·s |               0 mV |         0 |     1,131 Wh |
| One frame in seven is lost        |  10 min |                  11.1 A·s |               0 mV |         0 |       172 Wh |
| The bus goes quiet for two minutes |   7 min |                   6.0 A·s |               0 mV |         0 |       117 Wh |
| **The same silence, careless charger** | 7 min |              **2.8 kA·s** |         **100 mV** |     **1** |       143 Wh |
| A charger that ignores the limits |   7 min |                  58.4 A·s |               0 mV |         5 |         3 Wh |
| Down to the floor                 |  15 min |                   9.3 A·s |               0 mV |         0 |   −225 Wh out |

The amp-seconds in the ordinary runs are not slack in the controller: they are the frame still on its way and the
charger's power stage winding down. That bill cannot be designed away, only made small, and the taper is what
makes it small. The eighth row is the one to read twice — a charger that obeys nothing is stopped by the
contactor, and stopping it costs five operations rather than the ninety-three it cost before finding BC-1.

[![The frame bit by bit: a signal, its bytes, and the sawtooth of Motorola byte order](docs/img/wire.png)](https://nailkarimov.github.io/battery-can-testing/battery-can.html#wire)

## Findings

No defects are open: the system under test is this project's own BMS, and it is corrected when a test finds a
fault. Three findings made on the way are in [`docs/test-report.md`](docs/test-report.md), section 3:

- **BC-1** — a latched fault cleared as soon as the pack looked calm and closed back into a charger that had not
  changed its mind: 93 contactor operations and 40 kA·s in seven minutes. A lockout after three trips brought that
  to 5 operations and 58 A·s.
- **BC-2** — the charge limit reached zero 100 mV below the hard ceiling; the discharge limit, written to look
  symmetrical, reached zero exactly **at** the hard floor, so a merely flat pack opened its contactor.
- **BC-3** — a slew limiter that was deleted after being measured. Probes with and without it, at four rates and
  two temperatures, gave identical numbers: the taper reads the terminal voltage, which already contains I·R, so
  the loop damps itself.

Bug reports for third-party systems of the portfolio are on the
[QA defects board](https://github.com/users/NailKarimov/projects/2).

## Running it

No local setup: the **Open in GitHub Codespaces** badge starts a browser VS Code with Python, Node and Chromium
installed; then `pytest` works in the terminal.

Locally:

```bash
pip install -e ".[dev,pages]"
pytest                                # the whole suite over an in-memory bus
LINK=virtual pytest                   # the same suite over python-can's virtual bus
sudo ip link add dev vcan0 type vcan && sudo ip link set up vcan0
LINK=vcan pytest                      # and over a real SocketCAN interface
python scripts/mutants.py             # plant 37 bugs, one at a time, and count the catches
python scripts/build_pages.py         # rebuild docs/battery-can.html from the last run
node --test site/test/twin.test.mjs   # the JavaScript twin against what Python decided
```

## Project structure

```text
src/battery_lab/pack.py       sixteen cells with an OCV curve, internal resistance that rises when cold, and a contactor
src/battery_lab/bms.py        the system under test: the voltage window, the derating, the fault latch and its lockout
src/battery_lab/consumer.py   a charger or an inverter on the other end — and Reckless, the one without a timeout
src/battery_lab/wire.py       signals into eight bytes and back, Intel and Motorola, by hand rather than by library
src/battery_lab/bus.py        three links (memory, python-can virtual, SocketCAN) and what can be wrong with a bus
src/battery_lab/uds.py        the diagnostic server: sessions, identifiers, seed and key, fault codes, ISO-TP
src/battery_lab/run.py        the rig that steps pack, BMS, bus and charger together and measures the whole run
src/battery_lab/scenarios.py  the nine runs, by name
dbc/battery.dbc               the real DBC the tests check the hand-written layout against
tests/                        one file per subject; conftest.py picks the link and records the run
scripts/                      mutants.py (the bug hunt), build_pages.py (the visual page and the twin's vectors)
site/                         source of the visual page: seven views, the chart, and the JavaScript twin
docs/                         the built page, test plan, test report, guide, screenshots
evidence/                     mutants.json; run-<link>.json is written by every test run
```

## Design decisions

- **The BMS sees only what a BMS sees.** Cell voltages, two temperatures, a current and the age of that
  measurement. It does not know what the charger intends, and the charger does not know what the cells are doing.
  Every interesting failure in this project lives in that gap.
- **Measured in amp-seconds and millivolts, not in assertions about flags.** A test that asserts a flag was set
  proves the code set a flag. "Amp-seconds over the published limit" is a quantity an engineer would defend in
  front of a warranty claim, and every run is held to a budget in it.
- **Two budgets, not one.** Over the limit the BMS *published*, and over the limit the charger had *heard*. The
  gap between them is the price of the wire, and keeping them apart is what makes a lossy bus measurable instead
  of arguable.
- **The limits are published; obedience is the other end's business.** The BMS gets exactly one physical lever,
  and it is a blunt one. The suite is largely about how rarely it should be pulled.
- **A contactor is not a fuse.** It wears out, and it switches the house off. The lockout after three trips exists
  because the first version could operate it ninety-three times in seven minutes — see finding BC-1.
- **The frame layout is written by hand and checked against a library.** Encoding signals with `cantools` and then
  testing them with `cantools` proves nothing. `wire.py` lays the bits out itself; `test_signals.py` holds it to
  the DBC as `cantools` reads it.
- **Time moves only on command.** There is no real clock in the tests. Thirty minutes of charging runs in
  milliseconds, and every run sees the same thirty minutes.
- **Every test is a sentence.** A test without a one-sentence docstring fails collection. The sentence is the
  title in Allure and on the visual page, in English and in Russian.

## CI

`.github/workflows/tests.yml` runs on push, pull request, nightly and on demand: lint and type check, the suite
over all three links (it brings up a real `vcan0` in the runner's kernel first), the build of the visual page from
that run, the twin check and the browser tests. The Allure report with history, the visual page and the mutation
table go to GitHub Pages. The mutation job runs on demand (a checkbox in "Run workflow").

Releases: committing `.github/releases/<tag>.md` runs the Release workflow, which creates the tag and the GitHub
release with that file as its notes.

## Documentation

| Document                                                                                            | What it is                                                     |
| ----------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| [`docs/test-plan.md`](docs/test-plan.md)                                                            | test plan (ISO/IEC/IEEE 29119-3)                               |
| [`docs/test-report.md`](docs/test-report.md)                                                        | test summary report: latest results, findings, deviations      |
| [`docs/battery-can.md`](docs/battery-can.md)                                                        | guide: the pack, the law, the bus, the diagnostics, the page   |
| [`docs/battery-can.html`](https://nailkarimov.github.io/battery-can-testing/battery-can.html)       | the same as an interactive page with seven views (EN/RU)       |
| [`mutants-result.md`](mutants-result.md)                                                            | the mutation table of the latest full run                      |

## Part of a portfolio

One of the test automation projects by [Nail Karimov](https://github.com/NailKarimov):
[all projects](https://github.com/NailKarimov) ·
[testing map](https://nailkarimov.github.io/api-test-automation/testing-map.html) ·
[toolbox](https://nailkarimov.github.io/api-test-automation/toolbox.html).

It is the fourth of the energy-protocol projects and the one underneath the others: the pack in this repository is
what [solar-surplus-charging](https://github.com/NailKarimov/solar-surplus-charging) fills from the roof, what the
inverter in [solar-inverter-testing](https://github.com/NailKarimov/solar-inverter-testing) draws from after dark,
and what the vehicle in [ev-charging-testing](https://github.com/NailKarimov/ev-charging-testing) is carrying
around.
