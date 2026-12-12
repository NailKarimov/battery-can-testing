"""Fixtures and hooks shared by every test.

One environment variable decides what a run exercises:

- ``LINK``  ``memory`` (default), ``virtual`` or ``vcan`` — what the frames actually travel down.

How a pack behaves does not depend on which wire its numbers came along, so the behaviour suites
are marked ``once`` and run in the ``memory`` pass only. The suites that are about the wire run
everywhere, because that is the part that differs — and the claim that the three agree is itself a
test, in ``test_links.py``, which builds all three inside the memory pass.

Every test has a docstring of one plain sentence: collection fails without it, because that
sentence is the title in the Allure report and on the visual page. The run is saved to
``evidence/run-<link>.json``.
"""

from __future__ import annotations

import os
import platform
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import allure
import pytest
from hypothesis import HealthCheck, settings
from support.can_tools import vcan_is_up
from support.evidence import RECORDER, TestRecord

from battery_lab import __version__
from battery_lab.bms import Settings
from battery_lab.run import Rig, Trace
from battery_lab.scenarios import BY_ID, Scenario

# Hypothesis measures how long an example takes and fails one that is slower than its deadline.
# That is a sensible default for a library and the wrong one here: these properties are about
# values, not speed, and the mutation check runs several copies of the whole suite at once on two
# cores, where a single example can easily take a quarter of a second. A deadline left on turned a
# control run red once, which is worse than useless - it makes every mutant look caught.
settings.register_profile("project", deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile("project")

LINK = os.getenv("LINK", "memory")
ROOT = Path(__file__).resolve().parent.parent
LINKS = ("memory", "virtual", "vcan")

if LINK not in LINKS:
    raise pytest.UsageError(f"LINK={LINK!r}: use one of {', '.join(LINKS)}")


def plain_title(item: pytest.Item) -> str:
    doc = getattr(getattr(item, "function", None), "__doc__", None) or ""
    return " ".join(doc.strip().split("\n\n")[0].split())


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    untitled = [item.nodeid for item in items if not plain_title(item)]
    if untitled:
        raise pytest.UsageError("tests without a one-sentence docstring:\n  " + "\n  ".join(untitled))
    vcan_missing = LINK == "vcan" and not vcan_is_up()
    for item in items:
        if "once" in item.keywords and LINK != "memory":
            item.add_marker(
                pytest.mark.skip(reason="a pack does not care which wire its numbers came down: this runs on memory")
            )
        if vcan_missing:
            item.add_marker(pytest.mark.skip(reason="no vcan interface here: sudo ip link add dev vcan0 type vcan"))
        if "bench" in item.keywords and not os.getenv("BENCH"):
            item.add_marker(pytest.mark.skip(reason="needs a real CAN adapter: set BENCH=1 on a machine that has one"))


# ---- evidence -----------------------------------------------------------------------------------


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None) -> Iterator[None]:
    name = getattr(item, "originalname", None) or item.name
    params = item.name[len(name) :].strip("[]") if item.name != name else ""
    suite = Path(str(item.fspath)).stem
    RECORDER.start(TestRecord(id=item.nodeid, name=name, suite=suite, title=plain_title(item), params=params))
    yield
    RECORDER.current = None


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    outcome = yield
    report = outcome.get_result()  # type: ignore[attr-defined]
    record = RECORDER.current
    if record is None:
        return
    if report.when == "call":
        record.ms = report.duration * 1000
    if report.skipped and record.outcome == "passed":
        record.outcome = "skipped"
        longrepr = report.longrepr
        record.reason = str(longrepr[2] if isinstance(longrepr, tuple) else longrepr).removeprefix("Skipped: ")
    elif report.failed:
        record.outcome = "failed"
        record.reason = str(call.excinfo.value).splitlines()[0][:300] if call.excinfo else report.when


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    records = RECORDER.records
    if not records or os.getenv("EVIDENCE", "1") == "0":
        return
    import json

    counts = {key: sum(r.outcome == key for r in records) for key in ("passed", "failed", "skipped")}
    meta = {
        "link": LINK,
        "finished": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "release": __version__,
        "python": platform.python_version(),
        "commit": os.getenv("GITHUB_SHA", "")[:7],
        "run": os.getenv("GITHUB_RUN_NUMBER", ""),
        "tests": len(records),
        **counts,
        "frames": sum(r.frames for r in records),
    }
    out = ROOT / "evidence"
    out.mkdir(exist_ok=True)
    payload = {"meta": meta, "tests": [r.as_dict() for r in records]}
    (out / f"run-{LINK}.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")


@pytest.fixture(autouse=True)
def _report_labels(request: pytest.FixtureRequest) -> None:
    allure.dynamic.title(plain_title(request.node))
    allure.dynamic.parameter("link", LINK)
    allure.dynamic.parent_suite(f"over the {LINK} link")


# ---- the bench ------------------------------------------------------------------------------------


@pytest.fixture
def link_name() -> str:
    return LINK


class MakeRig(Protocol):
    """Build a rig: a named scenario, or a pack of your own, over this run's link."""

    def __call__(
        self,
        scenario: str | None = ...,
        *,
        soc: float = ...,
        ambient_c: float = ...,
        wants_a: float = ...,
        spread: float = ...,
        settings: Settings | None = ...,
        link: str | None = ...,
    ) -> Rig: ...


@pytest.fixture
def make_rig() -> Iterator[MakeRig]:
    """Build rigs and close their links afterwards, whatever the test did with them."""
    from battery_lab.run import build as build_rig

    built: list[Rig] = []

    def factory(
        scenario: str | None = None,
        *,
        soc: float = 0.5,
        ambient_c: float = 25.0,
        wants_a: float = 100.0,
        spread: float = 0.015,
        settings: Settings | None = None,
        link: str | None = None,
    ) -> Rig:
        if scenario is not None:
            rig = BY_ID[scenario].make(link or LINK)
        else:
            rig = build_rig(
                soc=soc, ambient_c=ambient_c, wants_a=wants_a, spread=spread, settings=settings, link=link or LINK
            )
        built.append(rig)
        return rig

    yield factory
    for rig in built:
        rig.wire.close()


class PlayScenario(Protocol):
    """Play a named scenario over this run's link and hand back what happened."""

    def __call__(self, name: str, *, sample_s: float = ...) -> Trace: ...


_PLAYED: dict[tuple[str, float], Trace] = {}


@pytest.fixture
def played() -> PlayScenario:
    """Play a named scenario over this run's link. It closes its own link when it finishes.

    The traces are kept for the length of the session: several tests measure the same run from
    different angles, and a run is deterministic, so playing it twice would only cost time.
    """
    from battery_lab.scenarios import play

    def factory(name: str, *, sample_s: float = 2.0) -> Trace:
        key = (name, sample_s)
        if key not in _PLAYED:
            scenario: Scenario = BY_ID[name]
            _PLAYED[key] = play(scenario, link=LINK, sample_s=sample_s)
        return _PLAYED[key]

    return factory
