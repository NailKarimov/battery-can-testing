"""The visual page, opened in a real browser.

The page is the part of this project most people will actually look at, so it is tested like
everything else: every view opens, the language switch leaves nothing behind, the sliders re-decide
the limits the way the Python does, the bytes change when a value is typed, and the diagnostic
tester really locks itself.

These are driven through the interface rather than through a debug hook, because a hook can keep
working long after the thing a visitor clicks has stopped.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.pages

PAGE = Path(__file__).resolve().parent.parent / "docs" / "battery-can.html"
VIEWS = ("tour", "runs", "wire", "bus", "diag", "tests", "bugs")


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    missing = "Playwright is not installed: pip install -e '.[pages]'"
    sync_api = pytest.importorskip("playwright.sync_api", reason=missing)
    if not PAGE.exists():
        pytest.skip("docs/battery-can.html is not built: python scripts/build_pages.py")
    with sync_api.sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def page(browser: Any) -> Iterator[Any]:
    context = browser.new_context(viewport={"width": 1366, "height": 950}, locale="en-US")
    tab = context.new_page()
    tab.errors = []
    tab.on("pageerror", lambda error: tab.errors.append(str(error)))
    yield tab
    context.close()


def open_view(page: Any, view: str) -> None:
    page.goto(f"{PAGE.as_uri()}#{view}")
    page.wait_for_selector(f"#view-{view}.on")
    page.wait_for_timeout(250)


def amps(text: str) -> float:
    """The number out of '42.5 A', in either language."""
    return float(text.split()[0].replace(",", "").replace("−", "-"))


# ---- every view ------------------------------------------------------------------------------------


@pytest.mark.parametrize("view", VIEWS)
def test_every_view_opens_without_a_script_error(page: Any, view: str) -> None:
    """Each of the seven views opens by its own address, draws a heading and runs without a script error."""
    open_view(page, view)
    assert page.errors == []
    assert page.locator(f"#view-{view} h2").inner_text().strip()
    assert page.locator(".view.on").count() == 1


def test_the_language_switch_leaves_nothing_in_the_other_language(page: Any) -> None:
    """In Russian every view is Russian: no English paragraph is left visible behind the switch."""
    open_view(page, "tour")
    page.click("#lang-ru")
    for view in VIEWS:
        page.click(f'.tabs a[data-view="{view}"]')
        page.wait_for_timeout(250)
        english = page.eval_on_selector_all(
            f"#view-{view} .en", "els => els.filter(e => e.offsetParent !== null).length"
        )
        assert english == 0, f"{view} still shows English with the page set to Russian"
        text = page.locator(f"#view-{view}").inner_text()
        assert sum(1 for ch in text if "Ѐ" <= ch <= "ӿ") > 60, f"{view} has almost no Russian in it"
    assert page.errors == []


# ---- the law you can push on -------------------------------------------------------------------------


def published(page: Any) -> tuple[float, float]:
    numbers = page.locator("#tour-out .bignum").all_inner_texts()
    return amps(numbers[0]), amps(numbers[1])


def test_the_law_picture_starts_with_the_pack_in_the_middle_of_its_window(page: Any) -> None:
    """A resting pack is offered the full rating in both directions and the contactor is closed."""
    open_view(page, "tour")
    charge, discharge = published(page)
    assert charge == 100.0
    assert discharge == 150.0
    assert "closed" in page.locator("#tour-out .contactor").inner_text()


@pytest.mark.parametrize(
    ("preset", "charge", "discharge", "closed"),
    [
        ("full", 0.0, 150.0, True),
        ("frozen", 0.0, 150.0, True),
        ("over the ceiling", 0.0, 0.0, False),
        ("sensors quiet", 0.0, 0.0, False),
    ],
)
def test_each_preset_of_the_law_picture_publishes_what_the_law_says(
    page: Any, preset: str, charge: float, discharge: float, closed: bool
) -> None:
    """The presets are the interesting corners of the window, and each shows the limits the BMS would publish."""
    open_view(page, "tour")
    page.click(f"#tour-presets button:text-is('{preset}')")
    page.wait_for_timeout(150)
    assert published(page) == (charge, discharge)
    state = page.locator("#tour-out .contactor").inner_text()
    assert ("closed" in state) is closed
    assert page.errors == []


def test_dragging_the_cell_through_the_taper_lowers_the_limit_without_a_step(page: Any) -> None:
    """Between the taper line and the full line the published charge limit comes down smoothly to zero."""
    open_view(page, "tour")
    readings = []
    for millivolts in (3400, 3450, 3500, 3540, 3550):
        page.fill("#tour-hi", str(millivolts))
        page.dispatch_event("#tour-hi", "input")
        page.wait_for_timeout(80)
        readings.append(published(page)[0])
    assert readings == sorted(readings, reverse=True), readings
    assert readings[0] == 100.0
    assert readings[-1] == 0.0
    assert all(readings[i] - readings[i + 1] <= 40 for i in range(len(readings) - 1)), readings


def test_the_lateness_widget_prices_the_delay_in_amp_seconds(page: Any) -> None:
    """Slowing the publish cycle or the charger's power stage makes the bill bigger, and says by how much."""
    open_view(page, "tour")

    def bill() -> float:
        return float(page.locator("#tour-lateout .bignum").inner_text().split()[0].replace(",", ""))

    before = bill()
    page.fill("#tour-cycle", "500")
    page.dispatch_event("#tour-cycle", "input")
    page.wait_for_timeout(120)
    slower_bus = bill()
    page.fill("#tour-cycle", "100")
    page.dispatch_event("#tour-cycle", "input")
    page.fill("#tour-ramp", "10")
    page.dispatch_event("#tour-ramp", "input")
    page.wait_for_timeout(120)
    slower_stage = bill()
    assert slower_bus > before
    assert slower_stage > before
    assert page.errors == []


# ---- the runs -----------------------------------------------------------------------------------------


def test_every_run_draws_its_chart_and_its_totals(page: Any) -> None:
    """All nine runs open, each with a chart, a reason-by-reason list and the numbers the run cost."""
    open_view(page, "runs")
    count = page.locator("#runs-picker .chip").count()
    assert count == 9
    for index in range(count):
        page.locator("#runs-picker .chip").nth(index).click()
        page.wait_for_timeout(200)
        assert page.locator("#runs-chart svg .ln.pub").count() == 1
        assert page.locator("#runs-totals .tile").count() >= 6
        assert page.locator("#runs-moments tbody tr").count() >= 1
    assert page.errors == []


def test_the_careless_charger_run_is_the_one_with_the_damage_on_it(page: Any) -> None:
    """The run where the charger keeps a stale limit is the only one whose chart shows an open contactor."""
    open_view(page, "runs")
    page.click("#runs-picker .chip:text-is('The same silence, with a careless charger')")
    page.wait_for_timeout(250)
    assert page.locator("#runs-chart svg .openband").count() >= 1
    tiles = page.locator("#runs-totals .tile").all_inner_texts()
    assert any("kA·s" in tile for tile in tiles), tiles
    assert any("100 mV" in tile for tile in tiles), tiles

    page.click("#runs-picker .chip:text-is('The bus goes quiet for two minutes')")
    page.wait_for_timeout(250)
    assert page.locator("#runs-chart svg .openband").count() == 0
    assert page.locator("#runs-totals .tile.good").count() >= 3


# ---- the frame ------------------------------------------------------------------------------------------


def test_typing_a_value_into_a_signal_changes_the_bytes_on_the_wire(page: Any) -> None:
    """56.8 V in the charge voltage signal is 0x0238, low byte first, and it reads back as 56.8 V."""
    open_view(page, "wire")
    page.click("#wire-picker .chip:has-text('BMS_Limits')")
    page.wait_for_timeout(150)
    first = page.locator("#wire-signals .signal").first
    first.locator("input.val").fill("56.8")
    first.locator("input.val").dispatch_event("input")
    page.wait_for_timeout(150)
    assert page.locator("#wire-hex .big-hex").inner_text().startswith("38 02")
    row = page.locator("#wire-decoded tbody tr").first.inner_text()
    assert "56.800" in row
    assert page.errors == []


def test_every_message_lays_its_signals_out_without_overlapping(page: Any) -> None:
    """Each message on the bus fills its own bytes, and no bit belongs to two signals at once."""
    open_view(page, "wire")
    count = page.locator("#wire-picker .chip").count()
    assert count == 6
    for index in range(count):
        page.locator("#wire-picker .chip").nth(index).click()
        page.wait_for_timeout(150)
        bits = page.locator("#wire-bits .bitrow:not(.head) .bit").count()
        assert bits % 8 == 0
        assert bits >= 16
        titles = page.eval_on_selector_all(
            "#wire-bits .bitrow:not(.head) .bit", "els => els.map(e => e.getAttribute('title'))"
        )
        owned = [title for title in titles if title and "[" in title]
        assert len(owned) == len(set(owned)), "a bit is claimed by two signals"
    assert page.errors == []


def test_the_sawtooth_puts_the_same_signal_in_different_places(page: Any) -> None:
    """Intel and Motorola are shown side by side, and bit zero of the value is not in the same cell."""
    open_view(page, "wire")
    cases = page.locator("#wire-saw .sawcase")
    assert cases.count() == 2
    places = []
    for index in range(2):
        cells = cases.nth(index).locator(".bit")
        texts = cells.all_inner_texts()
        places.append(texts.index("0"))
    assert places[0] != places[1]


# ---- the bus ---------------------------------------------------------------------------------------------


def test_the_silence_comparison_shows_both_chargers(page: Any) -> None:
    """Two panels, same fault, and the careless one is the one with the contactor operation on it."""
    open_view(page, "bus")
    panels = page.locator("#bus-compare .panel")
    assert panels.count() == 2
    careful = panels.nth(0).inner_text()
    careless = panels.nth(1).inner_text()
    assert "0 contactor operations" in careful.replace("\n", " ")
    assert "1 contactor operations" in careless.replace("\n", " ")
    assert page.locator("#bus-compare .panel svg").count() == 2


def test_the_error_counter_reaches_bus_off_at_the_number_in_the_standard(page: Any) -> None:
    """Eight per failed transmission, so the thirty-second failure is the one that stops the node talking."""
    open_view(page, "bus")
    for _ in range(31):
        page.click("#bus-fail")
    assert "Healthy" not in page.locator("#bus-counterout").inner_text()
    assert "Bus-off" not in page.locator("#bus-counterout").inner_text()
    page.click("#bus-fail")
    assert "Bus-off" in page.locator("#bus-counterout").inner_text()
    page.click("#bus-reset")
    assert "Healthy" in page.locator("#bus-counterout").inner_text()
    assert page.errors == []


def test_the_arbitration_table_is_in_identifier_order(page: Any) -> None:
    """The lower identifier goes first, which makes the table a priority list of the whole bus."""
    open_view(page, "bus")
    ids = page.eval_on_selector_all(
        "#bus-arb tbody tr td:nth-child(2)", "els => els.map(e => parseInt(e.innerText, 16))"
    )
    assert ids == sorted(ids)
    assert len(ids) == 6


# ---- the tester ---------------------------------------------------------------------------------------------


def ask(page: Any, label: str) -> None:
    page.click(f"#diag-asks .ask:has(.asklabel:text-is('{label}'))")
    page.wait_for_timeout(120)


def last_answer(page: Any) -> str:
    text: str = page.locator("#diag-log .turn").first.inner_text()
    return text


def test_the_tester_reads_the_pack_without_being_let_in(page: Any) -> None:
    """Reading data needs no session and no key, which is why those identifiers are the readable ones."""
    open_view(page, "diag")
    ask(page, "pack voltage")
    assert "53.10 V" in last_answer(page)
    ask(page, "an identifier that does not exist")
    assert "request out of range" in last_answer(page)
    assert page.errors == []


def test_writing_needs_the_session_and_then_the_key(page: Any) -> None:
    """A workshop value is refused from the default session, refused while locked, and accepted after the key."""
    open_view(page, "diag")
    ask(page, "cap the charge current at 5 A")
    assert "conditions not correct" in last_answer(page)
    ask(page, "open the extended session")
    ask(page, "cap the charge current at 5 A")
    assert "security access denied" in last_answer(page)
    ask(page, "ask for a seed")
    ask(page, "send the right key")
    assert "unlocked" in last_answer(page)
    ask(page, "cap the charge current at 5 A")
    assert "written" in last_answer(page)
    assert "charge cap 5.0 A" in page.locator("#diag-state").inner_text()


def test_three_wrong_keys_shut_the_door_for_a_while(page: Any) -> None:
    """The attempt limit is the point of seed-and-key, and the delay after it is the other point."""
    open_view(page, "diag")
    ask(page, "open the extended session")
    ask(page, "ask for a seed")
    for _ in range(2):
        ask(page, "send a wrong key")
        assert "invalid key" in last_answer(page)
    ask(page, "send a wrong key")
    assert "exceeded number of attempts" in last_answer(page)
    ask(page, "ask for a seed")
    assert "required time delay not expired" in last_answer(page)


def test_a_session_left_alone_locks_itself(page: Any) -> None:
    """Six seconds of silence and the tester is back in the default session, and locked out of writing."""
    open_view(page, "diag")
    ask(page, "open the extended session")
    ask(page, "ask for a seed")
    ask(page, "send the right key")
    assert "unlocked" in page.locator("#diag-state").inner_text()
    page.click("#diag-wait")
    page.wait_for_timeout(120)
    ask(page, "cap the charge current at 5 A")
    assert "conditions not correct" in last_answer(page)
    assert "locked" in page.locator("#diag-state").inner_text()


def test_a_code_whose_fault_is_still_there_comes_straight_back(page: Any) -> None:
    """Clearing fault codes is a diagnostic step, and the page shows exactly what it does not fix."""
    open_view(page, "diag")
    page.click("#diag-asks .ask:has(.asklabel:text-is('a cell is over its ceiling'))")
    page.wait_for_timeout(120)
    ask(page, "which codes are stored")
    assert "stored: 0x9A0100" in last_answer(page)
    ask(page, "clear the codes")
    ask(page, "which codes are stored")
    assert "stored: 0x9A0100" in last_answer(page), "a fault that is still present must come back"

    page.click("#diag-asks .ask:has(.asklabel:text-is('a cell is over its ceiling'))")
    page.wait_for_timeout(120)
    ask(page, "clear the codes")
    ask(page, "which codes are stored")
    assert "no stored fault codes" in last_answer(page)


# ---- the two report views -------------------------------------------------------------------------------------


def test_the_test_list_opens_a_check_and_shows_what_it_measured(page: Any) -> None:
    """Every check is one sentence, and opening one shows the steps and the numbers behind the sentence."""
    open_view(page, "tests")
    assert page.locator("#tests-links .card").count() >= 1
    first = page.locator(".test > button").first
    first.click()
    page.wait_for_timeout(150)
    detail = page.locator(".test .detail").first.inner_text()
    assert "tests/" in detail
    assert len(detail) > 80
    assert page.errors == []


def test_searching_the_test_list_narrows_it(page: Any) -> None:
    """A word in the search box leaves only the checks that are about it."""
    open_view(page, "tests")
    everything = page.locator(".test").count()
    page.fill("#tests-search", "contactor")
    page.wait_for_timeout(200)
    narrowed = page.locator(".test").count()
    assert 0 < narrowed < everything


def test_the_bug_hunt_shows_every_planted_bug_and_its_catch(page: Any) -> None:
    """Each planted bug is a card with the line that changed and the tests that failed because of it."""
    open_view(page, "bugs")
    cards = page.locator("#bugs-list .mut")
    assert cards.count() >= 30
    assert page.locator("#bugs-list .mut .pill.bad").count() == 0, "a planted bug survived"
    first = cards.first.inner_text()
    assert "Caught by" in first
    areas = page.locator("#bugs-areas .chip")
    assert areas.count() >= 5
    areas.nth(1).click()
    page.wait_for_timeout(150)
    assert 0 < page.locator("#bugs-list .mut").count() < cards.count() + 1
    assert page.errors == []
