"""Mutation check: plant one bug at a time and make sure the test suite notices.

    python scripts/mutants.py              # every mutant
    python scripts/mutants.py BM07 BM21    # only these
    python scripts/mutants.py --list       # what each one breaks

Each mutant is one small change to the source, applied to a private copy of the project. The suite
then runs against the copy. A mutant is "caught" if at least one test fails. A control run with no
change must pass, otherwise the result means nothing.

These are the bugs a person writes on a Thursday afternoon: a comparison that should have been
strict, a margin dropped because "the hard limit catches it anyway", a latch that clears itself, a
signal laid into the frame the other way round. Every one of them leaves a battery that charges
perfectly well on a mild day with a well-behaved charger — which is exactly why they ship.

Writes ``evidence/mutants.json`` (shown on the "Bug hunt" page) and ``mutants-result.md``.
Exit code 1 if a mutant survives or a control run fails.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = "src/battery_lab/"


@dataclass(frozen=True)
class Mutant:
    id: str
    area: str  # law | latch | obey | wire | bus | diag
    file: str
    old: str
    new: str
    title: str  # what is broken, in plain words
    link: str = "memory"


# fmt: off
MUTANTS = [
    # ---- the law: how much current the pack will accept and give ---------------------------------
    Mutant("BM01", "law", "bms.py", "        if reading.cell_max_v >= s.cell_full_v:\n            return 0.0, flags | FLAG_CELL_HIGH | FLAG_CHARGE_TAPER, \"a cell is full\"", "        if reading.cell_max_v >= s.cell_max_v:\n            return 0.0, flags | FLAG_CELL_HIGH | FLAG_CHARGE_TAPER, \"a cell is full\"", "Charging stops at the hard ceiling instead of a margin below it, so the overshoot lands on the cell"),
    Mutant("BM02", "law", "bms.py", "        if reading.min_temp_c < s.temp_min_charge_c:", "        if reading.min_temp_c < -20.0:", "A frozen pack is charged anyway, which is how lithium plates onto an anode"),
    Mutant("BM03", "law", "bms.py", "        if reading.min_temp_c < s.temp_min_charge_c:", "        if reading.max_temp_c < s.temp_min_charge_c:", "The warmest cell decides whether it is too cold, so the coldest one is charged while frozen"),
    Mutant("BM04", "law", "bms.py", "        if reading.cell_max_v > s.cell_taper_v:", "        if reading.cell_max_v > s.cell_full_v:", "Tapering never starts, so full current runs until the cell is full and then stops dead"),
    Mutant("BM05", "law", "bms.py", "            share = (s.cell_full_v - reading.cell_max_v) / span", "            share = (s.cell_max_v - reading.cell_max_v) / span", "The taper is measured to the wrong ceiling, so it never reaches zero where it should"),
    Mutant("BM06", "law", "bms.py", "            share = (s.cell_full_v - reading.cell_max_v) / span\n            allowed = s.max_charge_a * share", "            share = (reading.cell_max_v - s.cell_taper_v) / span\n            allowed = s.max_charge_a * share", "The taper runs the wrong way: the fuller the cell, the more current is offered"),
    Mutant("BM07", "law", "bms.py", "        if reading.max_temp_c > s.temp_derate_c:\n            span = s.temp_max_c - s.temp_derate_c\n            share = max(0.0, (s.temp_max_c - reading.max_temp_c) / span)\n            warm = s.max_charge_a * share\n            if warm < allowed:\n                allowed, why = warm, \"derating: the pack is warm\"\n            flags |= FLAG_TEMP_HIGH", "        if reading.max_temp_c > s.temp_max_c:\n            span = s.temp_max_c - s.temp_derate_c\n            share = max(0.0, (s.temp_max_c - reading.max_temp_c) / span)\n            warm = s.max_charge_a * share\n            if warm < allowed:\n                allowed, why = warm, \"derating: the pack is warm\"\n            flags |= FLAG_TEMP_HIGH", "Charge current is never derated for heat: it is full current right up to the thermal fault"),
    Mutant("BM08", "law", "bms.py", "            share = max(0.0, (reading.cell_min_v - s.cell_empty_v) / (s.cell_low_v - s.cell_empty_v))", "            share = max(0.0, (reading.cell_min_v - s.cell_min_v) / (s.cell_low_v - s.cell_min_v))", "The discharge taper aims at the hard floor again, undoing finding BC-2"),
    Mutant("BM09", "law", "bms.py", "        if reading.cell_min_v <= s.cell_low_v:", "        if reading.cell_min_v <= s.cell_empty_v:", "Discharge tapering starts 300 mV too late, so the pack is pulled hard until it is nearly flat"),
    Mutant("BM10", "law", "bms.py", "            share = max(0.0, (reading.cell_min_v - s.cell_empty_v) / (s.cell_low_v - s.cell_empty_v))", "            share = (reading.cell_min_v - s.cell_empty_v) / (s.cell_low_v - s.cell_empty_v)", "A cell below the empty line publishes a negative discharge limit, which means whatever the reader guesses"),
    Mutant("BM11", "law", "bms.py", "                charge_voltage_v=s.cell_full_v * CELL_COUNT,", "                charge_voltage_v=s.cell_max_v * CELL_COUNT,", "The published charge voltage is the hard ceiling times sixteen, so a CV charger sits on the limit"),

    # ---- the latch: a contactor is not a fuse ----------------------------------------------------
    Mutant("BM12", "latch", "bms.py", "        if reading.age_s > s.stale_after_s:\n            return \"the sensors have gone quiet\"", "        if False:\n            return \"the sensors have gone quiet\"", "A measurement from any time at all is treated as current, so a dead sensor reads as a healthy pack"),
    Mutant("BM13", "latch", "bms.py", "        if abs(reading.current_a) >= s.over_current_a:", "        if reading.current_a >= s.over_current_a:", "Only charging counts as over-current, so a short circuit on the load side is not a fault"),
    Mutant("BM14", "latch", "bms.py", "        fault = self._hard_faults(reading)\n        if fault and not self.fault:", "        fault = self._hard_faults(reading)\n        if fault and self.fault:", "A fault never latches the first time, so the contactor stays closed through it"),
    Mutant("BM15", "latch", "bms.py", "            if self.trips >= s.retries_before_lockout:\n                self.locked_until = reading.clock + s.lockout_s", "            if False:\n                self.locked_until = reading.clock + s.lockout_s", "The lockout is gone: the BMS re-closes into the same fault for ever, which is finding BC-1"),
    Mutant("BM16", "latch", "bms.py", "            and reading.cell_max_v <= s.recover_cell_v", "            and reading.cell_max_v <= s.cell_max_v", "A high-cell fault clears while the cell is still high, so the contactor chatters at the ceiling"),
    Mutant("BM17", "latch", "bms.py", "        return reading.clock - self._recover_since >= s.recover_hold_s", "        return True", "Recovery needs no quiet period at all, so one calm reading re-closes the contactor"),
    Mutant("BM18", "latch", "bms.py", "        if not calm:\n            self._recover_since = None\n            return False", "        if not calm:\n            return False", "The quiet period is not restarted when things go wrong again, so old calm counts for new trouble"),
    Mutant("BM19", "latch", "bms.py", "        elif reading.clock - self._healthy_since >= self.s.settled_s:\n            self.trips = 0", "        elif reading.clock - self._healthy_since >= 0:\n            self.trips = 0", "One healthy reading forgives every trip, so the lockout can never be reached"),
    Mutant("BM20", "latch", "bms.py", "            if reading.clock < self.locked_until:\n                return False", "            if False:\n                return False", "The lockout is announced and then ignored"),

    # ---- obedience: what the charger does with the limits it hears --------------------------------
    Mutant("BM21", "obey", "consumer.py", "        if self.heard is None or clock - self.heard_at > self.s.trust_limits_for_s:\n            return 0.0", "        if self.heard is None:\n            return 0.0", "A limit heard once is trusted for ever: exactly the reckless charger, now shipped as the normal one"),
    Mutant("BM22", "obey", "consumer.py", "        if self.wants_a >= 0:\n            return min(self.s.own_max_charge_a, self.heard.charge_current_a)\n        return min(self.s.own_max_discharge_a, self.heard.discharge_current_a)\n\n    def step", "        if self.wants_a >= 0:\n            return min(self.s.own_max_charge_a, self.heard.discharge_current_a)\n        return min(self.s.own_max_discharge_a, self.heard.charge_current_a)\n\n    def step", "The two limits are swapped, so a full pack is charged at the discharge limit"),
    Mutant("BM23", "obey", "consumer.py", "        target = min(abs(self.wants_a), ceiling)", "        target = abs(self.wants_a)", "The charger takes what it wants and ignores the limit entirely"),
    Mutant("BM24", "obey", "consumer.py", "        rate = self.s.fall_ramp_a_per_s if falling else self.s.ramp_a_per_s", "        rate = self.s.ramp_a_per_s", "Coming down is as slow as going up, so every published cut takes four times as long to land"),
    Mutant("BM25", "obey", "consumer.py", "        falling = abs(target) < abs(self.drawing_a)", "        falling = abs(target) > abs(self.drawing_a)", "The ramp rates are the wrong way round: brisk going up, leisurely coming down"),

    # ---- the wire: signals in and out of eight bytes ----------------------------------------------
    Mutant("BM26", "wire", "wire.py", "    if not signal.big_endian:\n        return [signal.start + index for index in range(signal.length)]", "    if True:\n        return [signal.start + index for index in range(signal.length)]", "Every signal is laid out little-endian, so the big-endian alarm word reads as nonsense"),
    Mutant("BM27", "wire", "wire.py", "    return list(reversed(out))  # the last bit written is the least significant", "    return out  # the last bit written is the least significant", "A big-endian signal is written with its bits in the wrong order"),
    Mutant("BM28", "wire", "wire.py", "    if signal.signed and raw >= (1 << (signal.length - 1)):\n        raw -= 1 << signal.length", "    if False:\n        raw -= 1 << signal.length", "A negative current decodes as about 6,553 amps, because the sign is never undone"),
    Mutant("BM29", "wire", "wire.py", "        raw = max(-span, min(span - 1, raw))", "        raw = raw", "A value past the end of a signed signal wraps round, so too much charge reads as discharge"),
    Mutant("BM30", "wire", "wire.py", "    return raw * signal.scale + signal.offset", "    return raw * signal.scale", "The offset is dropped, so temperatures in kelvin are reported as kelvin"),
    Mutant("BM31", "wire", "wire.py", "    if len(data) != message.length:\n        raise ValueError(f\"{message.name} is {message.length} bytes, got {len(data)}\")", "    if False:\n        raise ValueError(f\"{message.name} is {message.length} bytes, got {len(data)}\")", "A short frame is decoded anyway, from whatever bytes happen to be there"),

    # ---- the bus: what happens when frames do not arrive -------------------------------------------
    Mutant("BM32", "bus", "bus.py", "        self.transmit_errors += 8", "        self.transmit_errors += 0", "The transmit error counter never climbs, so a node that cannot transmit never goes bus-off"),
    Mutant("BM33", "bus", "bus.py", "        if self.transmit_errors >= BUS_OFF_AT and not self.bus_off:", "        if self.transmit_errors >= BUS_OFF_AT * 10 and not self.bus_off:", "Bus-off comes ten times too late, long after the standard says to stop talking"),
    Mutant("BM34", "bus", "bus.py", "        out = sorted(self.queued, key=lambda frame: (frame.at, frame.frame_id))", "        out = sorted(self.queued, key=lambda frame: (frame.at, -frame.frame_id))", "Arbitration is backwards: the least urgent identifier wins the bus"),

    # ---- diagnostics: the service a workshop uses --------------------------------------------------
    Mutant("BM35", "diag", "uds.py", "        return self.kind != DEFAULT_SESSION and now - self.last_heard > S3_TIMEOUT_S", "        return False", "A diagnostic session never times out, so a tester unplugged mid-job leaves the ECU unlocked"),
    Mutant("BM36", "diag", "uds.py", "                if self.session.attempts >= MAX_ATTEMPTS:\n                    self.session.locked_until = now + SECURITY_DELAY_S", "                if False:\n                    self.session.locked_until = now + SECURITY_DELAY_S", "Keys can be guessed without limit, at bus speed"),
    Mutant("BM37", "diag", "uds.py", "            raise ValueError(f\"consecutive frame out of order: wanted {expected & 0x0F}, got {frame[0] & 0x0F}\")", "            pass", "Out-of-order segments are stitched together as if they had arrived in order"),
]
# fmt: on

IGNORE = shutil.ignore_patterns(
    ".venv",
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".hypothesis",
    "evidence",
    "allure-*",
    "site",
    "docs",
)


def run_suite(workdir: Path, link: str) -> tuple[bool, list[dict[str, str]], float]:
    """Run the suite in ``workdir``. Returns (passed, failed tests, seconds)."""
    env = {**os.environ, "LINK": link, "PYTHONDONTWRITEBYTECODE": "1", "EVIDENCE": "1"}
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-m", "not pages"],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
    )
    seconds = time.monotonic() - started
    failed: list[dict[str, str]] = []
    evidence = workdir / "evidence" / f"run-{link}.json"
    if evidence.exists():
        for test in json.loads(evidence.read_text())["tests"]:
            if test["outcome"] == "failed":
                failed.append({"id": test["id"], "name": test["name"], "title": test["title"], "suite": test["suite"]})
    if result.returncode not in (0, 1):
        failed.append({"id": "pytest", "name": "pytest", "title": result.stdout[-400:], "suite": "pytest"})
    return result.returncode == 0, failed, seconds


def check(mutant: Mutant | None, tmp: Path, link: str) -> dict[str, object]:
    name = mutant.id if mutant else f"control-{link}"
    work = tmp / name
    shutil.copytree(ROOT, work, ignore=IGNORE)
    if mutant:
        target = work / SRC / mutant.file
        text = target.read_text()
        if text.count(mutant.old) != 1:
            raise SystemExit(f"{mutant.id}: pattern found {text.count(mutant.old)} times in {mutant.file}, expected 1")
        target.write_text(text.replace(mutant.old, mutant.new))
    passed, failed, seconds = run_suite(work, link)
    shutil.rmtree(work, ignore_errors=True)
    return {"passed": passed, "failed": failed, "seconds": round(seconds, 1)}


def main(argv: list[str]) -> int:
    if "--list" in argv:
        for mutant in MUTANTS:
            print(f"{mutant.id}  {mutant.area:<6} {mutant.file:<12} {mutant.title}")
        return 0
    chosen = [m for m in MUTANTS if not argv or m.id in argv]
    workers = int(os.getenv("MUTANT_WORKERS", str(min(4, os.cpu_count() or 2))))
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="mutants-") as tmp_name, ThreadPoolExecutor(workers) as pool:
        tmp = Path(tmp_name)
        links = sorted({m.link for m in chosen})
        controls = {link: pool.submit(check, None, tmp, link) for link in links}
        futures = {m.id: pool.submit(check, m, tmp, m.link) for m in chosen}
        control_ok = True
        for link, future in controls.items():
            outcome = future.result()
            print(f"control ({link}): {'passed' if outcome['passed'] else 'FAILED'} in {outcome['seconds']} s")
            if not outcome["passed"]:
                control_ok = False
                print(json.dumps(outcome["failed"], indent=1)[:2000], file=sys.stderr)
        results = []
        for mutant in chosen:
            outcome = futures[mutant.id].result()
            failed = outcome["failed"]
            assert isinstance(failed, list)
            caught = not outcome["passed"]
            print(
                f"{mutant.id}: {'caught by ' + str(len(failed)) + ' tests' if caught else 'SURVIVED'} - {mutant.title}"
            )
            results.append(
                {
                    "id": mutant.id,
                    "area": mutant.area,
                    "file": SRC + mutant.file,
                    "title": mutant.title,
                    "link": mutant.link,
                    "old": mutant.old.strip("\n"),
                    "new": mutant.new.strip("\n"),
                    "caught": caught,
                    "killers": failed[:12],
                    "killer_count": len(failed),
                    "seconds": outcome["seconds"],
                }
            )

    survived = [r for r in results if not r["caught"]]
    total = len(results)
    meta = {
        "finished": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": os.getenv("GITHUB_SHA", "")[:7],
        "total": total,
        "caught": total - len(survived),
        "control": control_ok,
        "seconds": round(time.monotonic() - started),
    }
    out = ROOT / "evidence"
    out.mkdir(exist_ok=True)
    (out / "mutants.json").write_text(
        json.dumps({"meta": meta, "mutants": results}, ensure_ascii=False, indent=1) + "\n"
    )

    lines = [
        "# Mutation check",
        "",
        f"**{meta['caught']}/{total} planted bugs caught.** Control runs without a planted bug: "
        f"{'passed' if control_ok else 'FAILED'}.",
        "",
        "| Id | File | Planted bug | Result | Tests that failed |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in results:
        verdict = "caught" if r["caught"] else "**survived**"
        lines.append(f"| {r['id']} | `{r['file']}` | {r['title']} | {verdict} | {r['killer_count']} |")
    (ROOT / "mutants-result.md").write_text("\n".join(lines) + "\n")
    print(f"{meta['caught']}/{total} caught in {meta['seconds']} s")
    return 1 if survived or not control_ok else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
