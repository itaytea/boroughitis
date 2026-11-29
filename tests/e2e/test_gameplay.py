"""Browser gameplay tests: win, invalid guess, duplicate guess, and stats.

The clock is frozen so the daily answer is deterministic. The answer is derived
from data/schedule.json the same way game.js's todaysMuni() picks it.

Needs pytest-playwright and a Chromium install. When pytest-playwright is not
installed (as in the plain unit-test workflow) this module is skipped.
"""
import datetime as dt
import functools
import http.server
import json
import pathlib
import threading

import pytest

pytest.importorskip("pytest_playwright", reason="pytest-playwright not installed")
from playwright.sync_api import Page, expect  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = REPO_ROOT / "data"


def _load(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _displays(munis):
    """Map id -> display string, mirroring loadData() in game.js."""
    counts = {}
    for m in munis:
        key = (m["name"], m["county"])
        counts[key] = counts.get(key, 0) + 1
    out = {}
    for m in munis:
        if counts[(m["name"], m["county"])] > 1:
            out[m["id"]] = f"{m['name']} ({m['type']}), {m['county']}"
        else:
            out[m["id"]] = f"{m['name']}, {m['county']}"
    return out


SCHEDULE = _load("schedule.json")
MUNIS = _load("municipalities.json")
DISPLAY = _displays(MUNIS)

# Freeze "now" a few days into the schedule so the answer comes from schedule.json.
DAY = 3
START = dt.date.fromisoformat(SCHEDULE["start_date"])
FROZEN = dt.datetime.combine(START + dt.timedelta(days=DAY), dt.time(12, 0), tzinfo=dt.timezone.utc)
ANSWER_ID = SCHEDULE["munis"][DAY]
ANSWER = DISPLAY[ANSWER_ID]
# Any municipality that is not the answer.
WRONG = next(d for i, d in DISPLAY.items() if i != ANSWER_ID)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site_url():
    handler = functools.partial(_QuietHandler, directory=str(REPO_ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)  # port 0 = free port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def game(page: Page, site_url: str):
    page.clock.set_fixed_time(FROZEN)
    page.goto(site_url)
    expect(page.locator("#guess-grid .row")).to_have_count(6)
    expect(page.locator("#puzzle-num")).to_have_text(f"#{DAY + 1:03d}")
    page.keyboard.press("Escape")  # close the first-visit how-to dialog
    expect(page.locator("#howto-dialog")).not_to_have_attribute("open", "")
    return page


def guess(page: Page, text: str):
    page.fill("#guess-input", text)
    page.click("#guess-btn")


def test_win(game: Page):
    rows = game.locator("#guess-grid .row:not(.empty)")
    guess(game, ANSWER)
    expect(rows).to_have_count(1)
    expect(rows.first.locator(".cell.name")).to_have_class("cell name green")
    expect(game.locator("#end-state")).not_to_have_class("end-state hidden")
    expect(game.locator("#end-message")).to_contain_text("Got it in 1!")
    expect(game.locator("#guess-input")).to_be_disabled()
    expect(game.locator("#guess-btn")).to_be_disabled()


def test_invalid_guess(game: Page):
    guess(game, "Not A Real Place, Nowhere")
    expect(game.locator("#note")).to_contain_text("Not a NJ municipality")
    expect(game.locator("#guess-grid .row:not(.empty)")).to_have_count(0)


def test_duplicate_guess(game: Page):
    rows = game.locator("#guess-grid .row:not(.empty)")
    guess(game, WRONG)
    expect(rows).to_have_count(1)
    guess(game, WRONG)
    expect(game.locator("#note")).to_have_text("Already guessed that one.")
    expect(rows).to_have_count(1)


def test_stats_after_win(game: Page):
    guess(game, WRONG)
    guess(game, ANSWER)
    expect(game.locator("#end-message")).to_contain_text("Got it in 2!")

    game.click("#stats-btn")
    expect(game.locator("#stats-dialog")).to_have_attribute("open", "")
    expect(game.locator("#stat-played")).to_have_text("1")
    expect(game.locator("#stat-winpct")).to_have_text("100%")
    expect(game.locator("#stat-streak")).to_have_text("1")
    expect(game.locator("#stat-max")).to_have_text("1")
    bars = game.locator("#stat-dist .bar .fill")
    expect(bars).to_have_text(["0", "1", "0", "0", "0", "0"])
