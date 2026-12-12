"""Build the visual page from the project itself, so it cannot drift from it.

    python scripts/build_pages.py            # write docs/battery-can.html
    python scripts/build_pages.py --check    # and fail if anything is left untranslated

Nothing on the page is typed in by hand. The limits come from `Settings`, the frame layouts from the
same tables the code encodes with, the runs from playing the real scenarios through the real BMS,
the test list from the evidence the last run wrote, and the planted bugs from the mutation check.

The page also carries a second implementation of the law in JavaScript (`site/js/twin.js`) so that
moving a slider re-decides the limits in the browser. That twin is only worth having if someone
checks it, so this script records what Python decided — for readings taken out of the real runs and
for a few thousand generated ones — into `site/test/vectors.json`, which `site/test/twin.test.mjs`
replays through the twin.

The result is one self-contained HTML file that opens from anywhere, including off a memory stick.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from battery_lab import __version__, uds, wire
from battery_lab.bms import CELL_COUNT, FLAG_NAMES, Bms, Reading, Settings
from battery_lab.bus import BUS_OFF_AT, ERROR_WARNING_AT, FRAME_TIME_S
from battery_lab.consumer import Consumer, ConsumerSettings
from battery_lab.pack import NOMINAL_AH, ocv
from battery_lab.scenarios import SCENARIOS, play

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
EVIDENCE = ROOT / "evidence"
OUT = ROOT / "docs" / "battery-can.html"
PAGE_POINTS = 700  # points kept per run on the chart


def js(name: str, value: Any) -> str:
    return f"window.{name} = {json.dumps(value, ensure_ascii=False, separators=(',', ':'))};"


# ---- the numbers the page explains the law with ---------------------------------------------------


def export_spec() -> dict[str, Any]:
    settings = Settings()
    consumer = ConsumerSettings()
    return {
        "release": __version__,
        "cells": CELL_COUNT,
        "capacityAh": NOMINAL_AH,
        "settings": {key: getattr(settings, key) for key in settings.__dataclass_fields__},
        "consumer": {key: getattr(consumer, key) for key in consumer.__dataclass_fields__},
        "flags": [[bit, name] for bit, name in FLAG_NAMES.items()],
        "bus": {
            "busOffAt": BUS_OFF_AT,
            "errorWarningAt": ERROR_WARNING_AT,
            "frameTimeS": FRAME_TIME_S,
        },
        "ocv": [[round(soc, 3), round(ocv(soc), 4)] for soc in [index / 100 for index in range(0, 101)]],
        "messages": [
            {
                "name": message.name,
                "id": message.frame_id,
                "length": message.length,
                "cycleMs": message.cycle_ms,
                "signals": [asdict(signal) for signal in message.signals],
            }
            for message in wire.MESSAGES
        ],
        "uds": {
            "services": [[code, name] for code, name in uds.SERVICE_NAMES.items()],
            "dids": [[did, name] for did, name in uds.DID_NAMES.items()],
            "nrc": [[code, text] for code, text in uds.NRC_NAMES.items()],
            "dtc": [[code, text] for code, text in uds.DTC_TEXT.items()],
            "s3": uds.S3_TIMEOUT_S,
            "delay": uds.SECURITY_DELAY_S,
            "attempts": uds.MAX_ATTEMPTS,
        },
    }


# ---- the nine runs, played for real ----------------------------------------------------------------


def export_runs() -> dict[str, Any]:
    words = {}
    runs = []
    for scenario in SCENARIOS:
        words[scenario.id] = [scenario.en, scenario.ru, scenario.tells, RU_TELLS[scenario.id]]
        trace = play(scenario, sample_s=max(0.5, scenario.seconds / PAGE_POINTS))
        ticks = trace.ticks
        points = [
            {
                "t": round(tick.at, 2),
                "hi": round(tick.cell_max_v, 4),
                "lo": round(tick.cell_min_v, 4),
                "c": round(tick.temp_c, 2),
                "a": round(tick.current_a, 2),
                "pub": round(tick.published_a, 2),
                "heard": round(tick.heard_a, 2),
                "soc": round(tick.soc, 4),
                "k": 1 if tick.contactor else 0,
                "f": tick.flags,
            }
            for tick in ticks
        ]
        moments = []
        for index, tick in enumerate(ticks):
            previous = ticks[index - 1] if index else None
            changed = previous is None or previous.why != tick.why or previous.contactor != tick.contactor
            if changed:
                moments.append(
                    {
                        "t": round(tick.at, 2),
                        "why": tick.why,
                        "pub": round(tick.published_a, 1),
                        "k": 1 if tick.contactor else 0,
                    }
                )
        totals = trace.totals
        runs.append(
            {
                "id": scenario.id,
                "seconds": scenario.seconds,
                "points": points,
                "moments": moments[:200],
                "totals": {
                    "overPublished": round(totals.over_published_as, 2),
                    "overHeard": round(totals.over_heard_as, 2),
                    "overshootMv": round(totals.overshoot_mv, 2),
                    "ops": totals.contactor_ops,
                    "inWh": round(totals.energy_in_wh, 1),
                    "outWh": round(totals.energy_out_wh, 1),
                    "peakCellV": round(totals.peak_cell_v, 4),
                    "lowestCellV": round(totals.lowest_cell_v, 4),
                    "peakTempC": round(totals.peak_temp_c, 2),
                    "sent": totals.frames_sent,
                    "dropped": totals.frames_dropped,
                    "blindS": round(totals.seconds_without_limits, 2),
                    "faults": totals.faults,
                },
            }
        )
    return {"words": words, "runs": runs}


RU_TELLS = {
    "top-up": "обычный случай: всю работу делает сбавление тока, и ничего ни разу не срабатывает",
    "imbalanced": "одна ячейка далеко впереди остальных и останавливает заряд, когда пакет показывает 93 %",
    "cold-morning": "литий-железо-фосфат нельзя заряжать ниже нуля, поэтому ток не предлагается вообще",
    "hot-afternoon": "снижение по температуре: ток заряда падает, пока пакет греется",
    "lossy-bus": "шина, теряющая кадры, стоит ампер-секунд, и набор говорит, сколько именно",
    "quiet-bus": "аккуратный потребитель падает в ноль через полсекунды после последнего услышанного лимита",
    "quiet-bus-reckless": "та же авария шины с зарядкой, которая держит последний лимит навсегда: ячейки выше потолка",
    "greedy": "остаётся только контактор — и именно он размыкается",
    "empty": "лимит разряда сходит в ноль раньше, чем любая ячейка дойдёт до своего предела",
}


# ---- what Python decided, for the twin to reproduce -------------------------------------------------


def _readings_from_runs() -> list[Reading]:
    """Readings taken out of the real runs: the shapes the law actually meets."""
    out: list[Reading] = []
    for scenario in SCENARIOS:
        trace = play(scenario, sample_s=max(1.0, scenario.seconds / 60))
        for tick in trace.ticks:
            out.append(
                Reading(
                    clock=tick.at,
                    pack_v=tick.cell_max_v * CELL_COUNT,
                    current_a=tick.current_a,
                    cell_max_v=tick.cell_max_v,
                    cell_min_v=tick.cell_min_v,
                    max_temp_c=tick.temp_c,
                    min_temp_c=tick.temp_c - 1.0,
                    soc=tick.soc,
                )
            )
    return out


def _readings_generated(count: int = 1500) -> list[Reading]:
    """And readings nobody wrote, including ones no battery would produce."""
    rng = random.Random(20261212)
    out = []
    for index in range(count):
        high = round(rng.uniform(2.3, 3.8), 4)
        out.append(
            Reading(
                clock=round(index * 0.37, 3),
                pack_v=round(high * CELL_COUNT, 3),
                current_a=round(rng.uniform(-200, 200), 3),
                cell_max_v=high,
                cell_min_v=round(high - abs(rng.gauss(0, 0.08)), 4),
                max_temp_c=round(rng.uniform(-25, 70), 2),
                min_temp_c=round(rng.uniform(-25, 70), 2),
                soc=round(rng.random(), 4),
                age_s=round(rng.choice([0.0, 0.0, 0.0, 0.2, 0.6, 3.0]), 3),
            )
        )
    return out


def record_decisions() -> list[dict[str, Any]]:
    """One fresh BMS per batch, so the twin has to reproduce the latch and the lockout too."""
    batches = [("runs", _readings_from_runs()), ("generated", _readings_generated())]
    out = []
    for name, readings in batches:
        bms = Bms()
        steps = []
        for reading in readings:
            limits = bms.decide(reading)
            steps.append(
                {
                    "r": {
                        "clock": reading.clock,
                        "pack_v": reading.pack_v,
                        "current_a": reading.current_a,
                        "cell_max_v": reading.cell_max_v,
                        "cell_min_v": reading.cell_min_v,
                        "max_temp_c": reading.max_temp_c,
                        "min_temp_c": reading.min_temp_c,
                        "soc": reading.soc,
                        "age_s": reading.age_s,
                    },
                    "l": {
                        "charge_voltage_v": round(limits.charge_voltage_v, 6),
                        "charge_current_a": round(limits.charge_current_a, 6),
                        "discharge_current_a": round(limits.discharge_current_a, 6),
                        "flags": limits.flags,
                        "why": limits.why,
                    },
                    "k": 1 if bms.contactor_closed else 0,
                }
            )
        out.append({"name": name, "steps": steps})
    return out


def record_obedience() -> list[dict[str, Any]]:
    """What a charger did with a sequence of limits, tick by tick.

    The clock is built from the tick number rather than accumulated, so that the numbers written
    here are bit for bit the numbers the twin replays. Accumulating 0.05 and then rounding it for
    the record leaves the two sides doing their arithmetic on different floats, and a trust window
    that expires exactly on a tick boundary then falls one way in Python and the other in
    JavaScript — which is a fact about rounding, not a disagreement worth reporting.
    """
    rng = random.Random(7)
    out = []
    for case in range(12):
        consumer = Consumer(ConsumerSettings(), wants_a=100.0 if case % 3 else -110.0)
        steps: list[dict[str, Any]] = []
        for index in range(240):
            clock = round(index * 0.05, 4)
            if index % rng.choice([2, 3, 7]) == 0:
                charge = round(rng.uniform(0, 120), 3)
                discharge = round(rng.uniform(0, 150), 3)
                consumer.hear(uds_limits(charge, discharge), clock)
                steps.append({"hear": [charge, discharge], "t": clock})
            now = round((index + 1) * 0.05, 4)
            drawn = consumer.step(now, 0.05)
            steps.append({"t": now, "a": round(drawn, 6), "allowed": round(consumer.allowed(now), 6)})
        out.append({"wants": consumer.wants_a, "steps": steps})
    return out


def uds_limits(charge_a: float, discharge_a: float) -> Any:
    from battery_lab.bms import Limits

    return Limits(56.8, charge_a, discharge_a, 50.0, 0)


def record_frames() -> list[dict[str, Any]]:
    """Every message, encoded from values Python chose, for the twin to lay out byte for byte."""
    rng = random.Random(4242)
    out = []
    for message in wire.MESSAGES:
        for _ in range(60):
            values = {}
            for signal in message.signals:
                span = (1 << signal.length) - 1
                low = -(span // 2) if signal.signed else 0
                raw = rng.randint(low, span // 2 if signal.signed else span)
                values[signal.name] = round(raw * signal.scale + signal.offset, 6)
            data = wire.encode(message, values)
            out.append(
                {
                    "message": message.name,
                    "values": values,
                    "data": list(data),
                    "decoded": {k: round(v, 6) for k, v in wire.decode(message, data).items()},
                }
            )
    return out


def record_diagnostics() -> list[dict[str, Any]]:
    """A workshop session, request by request, with what the server answered."""
    server = uds.Server()
    server.observe(pack_v=53.1, soc=0.62, max_cell_mv=3320.0, max_temp_c=24.0, fault="")
    script: list[tuple[float, list[int]]] = [
        (0.0, [uds.TESTER_PRESENT, 0x00]),
        (0.1, [uds.READ_DATA, 0x01, 0x00]),
        (0.2, [uds.READ_DATA, 0x01, 0x01]),
        (0.3, [uds.READ_DATA, 0xF1, 0x90]),
        (0.4, [uds.READ_DATA, 0x99, 0x99]),
        (0.5, [uds.WRITE_DATA, 0x02, 0x00, 0x00, 0x32]),
        (0.6, [uds.SESSION_CONTROL, uds.EXTENDED_SESSION]),
        (0.7, [uds.SECURITY_ACCESS, 0x01]),
        (0.8, [uds.SECURITY_ACCESS, 0x02, 0x00, 0x00]),
        (0.9, [uds.SECURITY_ACCESS, 0x01]),
        (1.0, [uds.WRITE_DATA, 0x02, 0x00, 0x00, 0x32]),
        (1.1, [uds.READ_DTC, 0x02, 0x09]),
        (1.2, [uds.CLEAR_DTC, 0xFF, 0xFF, 0xFF]),
        (9.0, [uds.READ_DATA, 0x01, 0x00]),
    ]
    out = []
    for now, request in script:
        payload = bytes(request)
        if request[:2] == [uds.SECURITY_ACCESS, 0x02]:
            seed = server.session.seed or 0
            payload = bytes([uds.SECURITY_ACCESS, 0x02]) + uds.key_from_seed(seed).to_bytes(2, "big")
        answer = server.request(payload, now)
        out.append({"t": now, "ask": list(payload), "say": list(answer), "session": server.session.kind})
    return out


# ---- the last test run and the planted bugs ---------------------------------------------------------


def load_run() -> dict[str, Any]:
    metas: dict[str, Any] = {}
    tests: dict[str, Any] = {}
    order: list[str] = []
    for path in sorted(EVIDENCE.glob("run-*.json")):
        data = json.loads(path.read_text())
        key = data["meta"]["link"]
        metas[key] = data["meta"]
        for test in data["tests"]:
            node = test["id"]
            if node not in tests:
                tests[node] = {k: test[k] for k in ("id", "name", "suite", "title", "params", "outcome", "ms")}
                tests[node]["runs"] = {}
                order.append(node)
            entry = tests[node]
            entry["runs"][key] = test["outcome"]
            if test["outcome"] == "skipped":
                entry.setdefault("skip", {})[key] = test["reason"]
            if test["outcome"] != "skipped" and "steps" not in entry:
                entry["steps"] = test["steps"]
                entry["via"] = key
    return {"meta": metas, "tests": [tests[node] for node in order]}


def load_mutants() -> dict[str, Any]:
    path = EVIDENCE / "mutants.json"
    if not path.exists():
        return {"meta": {}, "mutants": []}
    data: dict[str, Any] = json.loads(path.read_text())
    for mutant in data["mutants"]:
        mutant["killers"] = [{"name": k["name"], "suite": k["suite"]} for k in mutant["killers"][:6]]
    return data


# ---- putting the file together ------------------------------------------------------------------------


def assemble() -> str:
    shell = (SITE / "shell.html").read_text()
    out = []
    for line in shell.split("\n"):
        marker = line.strip()
        if marker.startswith("<!-- include:") and marker.endswith("-->"):
            name = marker[len("<!-- include:") : -3].strip()
            body = (SITE / name).read_text()
            if name.endswith(".css"):
                out.append("<style>\n" + body + "</style>")
            elif name.endswith(".js"):
                out.append("<script>\n" + body + "</script>")
            else:
                out.append(body)
        else:
            out.append(line)
    return "\n".join(out)


def check_translations(run: dict[str, Any], mutants: dict[str, Any]) -> list[str]:
    import re

    ru = json.loads((SITE / "i18n" / "ru.json").read_text())
    missing = []
    for test in run["tests"]:
        if test["name"] not in ru["tests"]:
            missing.append(f"test: {test['name']}")
        if test["suite"] not in ru["suites"]:
            missing.append(f"suite: {test['suite']}")
    exact = {pair[0] for pair in ru["steps"]}
    patterns = [pair[0] for pair in ru["steps"]]
    for test in run["tests"]:
        for step in test.get("steps", []):
            known = step["text"] in exact or any(re.fullmatch(pattern, step["text"]) for pattern in patterns)
            if step["text"] and not known:
                missing.append(f"step: {step['text']}")
            for note in step.get("notes", []):
                if note[0] not in exact and not any(re.fullmatch(pattern, note[0]) for pattern in patterns):
                    missing.append(f"note: {note[0]}")
    for mutant in mutants["mutants"]:
        if mutant["id"] not in ru["mutants"]:
            missing.append(f"mutant: {mutant['id']}")
        if mutant["area"] not in ru["areas"]:
            missing.append(f"area: {mutant['area']}")
    return sorted(set(missing))


def main(argv: list[str]) -> int:
    check = "--check" in argv
    run = load_run()
    mutants = load_mutants()
    runs = export_runs()

    (SITE / "data").mkdir(exist_ok=True)
    (SITE / "data" / "spec.js").write_text(js("SPEC_DATA", export_spec()) + "\n")
    (SITE / "data" / "runs.js").write_text(js("RUN_DATA", runs["runs"]) + "\n" + js("RUN_WORDS", runs["words"]) + "\n")
    (SITE / "data" / "tests.js").write_text(js("TEST_DATA", run) + "\n")
    (SITE / "data" / "mutants.js").write_text(js("MUTANT_DATA", mutants) + "\n")
    (SITE / "data" / "diag.js").write_text(js("DIAG_DATA", record_diagnostics()) + "\n")
    ru = json.loads((SITE / "i18n" / "ru.json").read_text())
    (SITE / "data" / "ru.js").write_text(js("RU_DATA", ru) + "\n")

    vectors: dict[str, Any] = {
        "release": __version__,
        "decisions": record_decisions(),
        "obedience": record_obedience(),
        "frames": record_frames(),
        "diagnostics": record_diagnostics(),
    }
    (SITE / "test").mkdir(exist_ok=True)
    (SITE / "test" / "vectors.json").write_text(json.dumps(vectors, separators=(",", ":")) + "\n")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    html = assemble()
    OUT.write_text(html)
    decisions = sum(len(batch["steps"]) for batch in vectors["decisions"])
    print(
        f"{OUT.relative_to(ROOT)}: {len(html.encode()) // 1024} KB, "
        f"{len(run['tests'])} tests, {len(mutants['mutants'])} mutants, "
        f"{decisions} recorded decisions, {len(vectors['frames'])} frames"
    )

    if check:
        missing = check_translations(run, mutants)
        if missing:
            print("untranslated:", file=sys.stderr)
            for line in missing:
                print("  " + line, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
