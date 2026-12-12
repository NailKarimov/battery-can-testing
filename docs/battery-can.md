# A battery that says no

The written version of the [visual page](https://nailkarimov.github.io/battery-can-testing/battery-can.html).
Same material, same order, no JavaScript. If you only read one section, read
[the gap](#the-gap-everything-in-this-project-lives-in).

---

## What the thing is

A big lithium battery — in a car, in a cellar beside a solar inverter, in a forklift — cannot be charged like a
phone. Push current into a cell that is already full and it is damaged. Push current into a cell below freezing
and metal plates onto the anode and never comes off, which is both a capacity loss and, eventually, a short
circuit inside a sealed can.

So every pack of any size has a management board, a BMS. It measures each cell, and a few times a second it
publishes two numbers on a CAN bus:

- **the charge current limit** — how many amps may go in right now;
- **the discharge current limit** — how many may come out.

Plus a charge *voltage* limit, a state of charge, and a word of alarm flags. Six messages in all, in this project,
at 500 kbit/s, with identifiers that follow the convention most LiFePO₄ packs on the market use.

## The gap everything in this project lives in

Nothing makes anyone obey those numbers.

The charger on the other end of the wire is a separate box, usually from a separate company, running firmware the
pack's maker has never seen. The BMS cannot reach into it. It has exactly one physical lever: a **contactor**
inside the pack — a relay the size of a fist that opens the circuit. Pulling that lever protects the cells and,
in the same instant, switches off whatever was being powered. In a house, the lights. In a vehicle, the drive.

That gap — between a limit being published and a limit being obeyed — is where every interesting failure in this
repository lives, and the test suite is built to measure it rather than to describe it.

## The law

The whole of `bms.py` is a function from one reading to two numbers. Here is what it does, in the order it does
it, with the constants this project uses.

### Charging

| Condition                            | What is published                                                        |
| -------------------------------------- | -------------------------------------------------------------------------- |
| Any cell ≥ **3.650 V**               | Hard fault: contactor opens, both limits zero                            |
| Fullest cell ≥ **3.550 V**           | Zero. The cell is full                                                   |
| Coldest sensor < **0 °C**            | Zero. Below freezing lithium plates, and this is not a derating          |
| Fullest cell > **3.400 V**           | A straight line from 100 A at 3.400 V down to 0 A at 3.550 V             |
| Warmest sensor > **45 °C**           | Scaled down in proportion, reaching zero at 55 °C                        |
| Otherwise                            | 100 A, the pack's rating                                                 |

The two tapers take the smaller of themselves. The published charge *voltage* is 3.550 V × 16 = 56.8 V — the full
line, not the ceiling, because a constant-voltage charger will sit on whatever number it is given all night.

### Discharging

The mirror image, with the same shape and its own margin: full current down to **2.900 V**, then a straight line
reaching zero at **2.600 V**, with the hard floor at **2.500 V** a hundred millivolts below that. That margin did
not exist in the first version; see finding BC-2.

### The five hard faults

A cell over its ceiling, a cell under its floor, the pack over 55 °C, more than 180 A in either direction, or a
measurement more than 0.5 seconds old. Any one of them opens the contactor and publishes zeros.

**A stale measurement is a fault, not a reason to keep the last one.** Half a second is a long time at 100 A, and
a BMS that cannot see its cells knows nothing about them.

### Closing it again

This is the part that is actually difficult, and the part a planted bug walked straight through the first time.

A latched fault clears only when all of these are true: the measurement is fresh, the fullest cell has come back
to **3.450 V** or below (not merely below the ceiling), the emptiest is above 2.900 V, the pack is below 45 °C —
and all of that has been true continuously for **five seconds**. Any bad reading restarts the five seconds.

And then, because the thing on the other end may not have changed its mind: **three trips without a settled
minute between them lock the pack out for five minutes.** That rule is finding BC-1, and it took the measured
difference between 93 contactor operations and 5 to justify it.

## Why a limit always arrives late

Between deciding and obeying there is always current the BMS has already forbidden, and it is a quantity:

| Part                                | This project | Why it cannot be zero                                                |
| ------------------------------------- | -------------- | ---------------------------------------------------------------------- |
| The publish cycle                   | 100 ms       | A bus carries other traffic; a BMS has other work                    |
| The frame on the wire               | 0.22 ms      | 111 bits at 500 kbit/s                                               |
| The charger's power stage coming down | 80 A/s       | A switching converter has an inductor in it                          |

A charger at 100 A told to stop immediately therefore passes about 10 A·s while the frame is still travelling and
another 62 A·s while it winds down: **72 A·s**, with everything working perfectly.

This is why the taper matters more than the limit does. Charging stops at 3.550 V but starts coming down at
3.400 V, 150 mV earlier, so the published number never has to step off a cliff — and the measured overshoot on an
ordinary top-up is zero millivolts.

## Eight bytes

A CAN frame carries eight bytes, and everything above has to fit in them. A current limit is not a number: it is
sixteen bits at a particular start bit, times a scale, plus an offset, signed or not, read from the little end or
the big one.

```
0x351 BMS_Limits         every 100 ms
  ChargeVoltageLimit     bit  0, 16 bits, little endian, unsigned, × 0.1 V
  ChargeCurrentLimit     bit 16, 16 bits, little endian, signed,   × 0.1 A
  DischargeCurrentLimit  bit 32, 16 bits, little endian, signed,   × 0.1 A
  DischargeVoltageLimit  bit 48, 16 bits, little endian, unsigned, × 0.1 V
```

56.8 V becomes 568, becomes `0x0238`, becomes the bytes `38 02` — low byte first. Get the order wrong and the
charger reads 1,435.2 V and refuses, which is the good case. The bad case is a signed value read as unsigned:
−12.3 A decodes as 6,541.3 A.

Two byte orders live in this bus on purpose. `BMS_Alarms` and `CONSUMER_Status` are Motorola (big endian), where
bit numbering starts at the most significant bit and counts *downwards*, wrapping to the top of the next byte —
the sawtooth everyone reaches for a diagram to explain. A bus with only one byte order in it teaches nothing, and
real buses are mixed.

`wire.py` lays the bits out by hand, and `test_signals.py` checks it against `cantools` reading
[`dbc/battery.dbc`](../dbc/battery.dbc). Encoding with a library and then testing it with the same library proves
nothing at all.

## When the bus fails

A wire between two boxes is not a promise. The suite injects three faults.

### Frames dropped at random

The insidious one: every limit eventually gets through, so nothing looks broken. What it costs is *time* — the
charger acts on a limit older than it should be — and time at the wrong moment is amp-seconds. With one frame in
seven lost near the top of a charge, the run measures 11.1 A·s over what the BMS published and 4.3 A·s over what
the charger had actually heard. The gap between those two numbers is the price of the wire.

### Silence

The whole project in one comparison. The bus goes quiet for two and a half minutes, at 93 % state of charge,
while the BMS is still deciding and still publishing into nothing.

| Charger                                    | Over the published limit | Past the full line | Contactor |
| -------------------------------------------- | -------------------------: | -------------------: | ----------: |
| Times out after 400 ms and falls to zero   |                   6.0 A·s |               0 mV |         0 |
| Keeps the last limit it heard              |               2,809.2 A·s |             100 mV |         1 |

The difference is one rule in the consumer: *a limit you have not heard for 400 ms is not a limit.* Without it
the cells go past their own full line and the only thing that stops them is the contactor — which also switches
the house off. This is not a straw man. It is what a charger does when nobody wrote the timeout.

### Bus-off

CAN controllers count their own failures: eight on the transmit error counter per failed transmission, one off
per success. At 96 the controller raises an error warning; at 256 it stops transmitting altogether, because a
node that cannot transmit cleanly is jamming the bus for everyone else. It recovers by itself after a quiet
period, with the counter back at zero.

Note the asymmetry — eight up, one down. Thirty-two clean frames are needed to undo one bad one. That is the
standard saying that a bus which is failing is likely to keep failing.

### Arbitration

Two nodes that start transmitting in the same instant do not collide: the lower identifier wins, bit by bit, and
the other backs off. Which means the identifiers in a DBC file are a priority list whether their author meant
them to be or not. In this bus the consumer's own status frame (`0x305`) has a lower identifier than the BMS's
limits (`0x351`) — a real design smell, taken from the real convention, and the arbitration test exists to make
it visible rather than to defend it.

## The tester in the workshop

When a pack comes back under warranty nobody reads its CAN traffic. A technician plugs in a scan tool and speaks
UDS (ISO 14229), the language behind every garage diagnostic device. This BMS answers seven services:

| Service                                 | What it does here                                                        |
| ----------------------------------------- | -------------------------------------------------------------------------- |
| `0x10` DiagnosticSessionControl          | Default or extended session; extended is required before anything is written |
| `0x22` ReadDataByIdentifier              | Pack voltage, state of charge, the fullest cell, the warmest sensor, the charge cap, the serial number |
| `0x2E` WriteDataByIdentifier             | The charge current cap — the one writable value, and only when unlocked    |
| `0x27` SecurityAccess                    | Seed and key, three attempts, then a ten-second delay                      |
| `0x19` ReadDTCInformation                | Stored fault codes, by status mask                                         |
| `0x14` ClearDiagnosticInformation        | Clear them                                                                 |
| `0x3E` TesterPresent                     | Keep the session alive; the suppress bit means answer nothing              |

Two behaviours are worth more than the rest of the list put together.

**A session that goes quiet locks itself.** Five seconds without a word and the server is back in the default
session, locked. A tester unplugged halfway through a job must not leave a pack writable.

**Clearing a code whose fault is still present brings it straight back.** Clearing codes is a diagnostic step,
not a repair, and a server that pretended otherwise would be helping somebody ship a broken pack.

A serial number is twelve bytes and a frame carries eight, so UDS rides on ISO-TP: a first frame that announces
the length, consecutive frames numbered 1…15 and round again, and a flow-control frame from the receiver. A
segment arriving out of order is refused rather than stitched over, because a plausible wrong answer is worse
than an error.

## How the tests are built

Nine named runs, each a whole thing that happens to a battery, played by stepping the pack, the BMS, the bus and
the charger together fifty times a second. Each is held to a budget in amp-seconds, millivolts and contactor
operations — not in flags. A test that asserts a flag was set proves only that the code set a flag.

The suite runs three times over three different links:

| `LINK=`   | What it is                                                                                         |
| ----------- | ---------------------------------------------------------------------------------------------------- |
| `memory`  | Frames handed from one object to another, with arbitration and frame time still modelled            |
| `virtual` | python-can's own virtual bus: the real library, the real `Message` objects, the real notifier       |
| `vcan`    | A real SocketCAN interface in the Linux kernel, the same path a USB adapter would take              |

`test_links.py` plays the same two minutes of charging over the first two and compares them decision by decision.

## The page

Seven views, the same material as this document, in English and Russian:

1. **In two minutes** — the law as a picture you can push on, and the lateness you cannot design away.
2. **Nine runs** — pick one, see the cells and the current, and what the run cost.
3. **Eight bytes** — type a value into a signal and watch which bits of which bytes carry it.
4. **When the bus fails** — the silence comparison, the lossy bus, and the error counter.
5. **Workshop tester** — a working UDS server you can interrogate.
6. **Last test run** — every check as one sentence with the numbers it measured.
7. **Bug hunt** — 37 planted bugs and the tests that caught each.

Everything on it is generated from the project by `scripts/build_pages.py`: the limits come from `Settings`, the
frame layouts from the same tables the code encodes with, the runs from playing the real scenarios, the test list
from the last run's evidence, the planted bugs from the mutation check.

The interactive parts need a second implementation of the law in the browser, which would be a liability if
nobody checked it. So the build records what Python decided — 2,040 readings from the real runs and from a
generator, 12 charger runs, 360 frames, a whole diagnostic session — and `site/test/twin.test.mjs` replays all of
it through the JavaScript and fails the build on a single differing number.
