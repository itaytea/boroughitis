"""Browser tests for the unhappy paths: losing a game and failing to load data.

Needs pytest-playwright and a Chromium install. When pytest-playwright is not
installed (as in the plain unit-test workflow) this module is skipped.
"""
import datetime
import functools
import http.server
import json
import pathlib
import re
import threading

import pytest

pytest.importorskip("pytest_playwright", reason="pytest-playwright not installed")
from playwright.sync_api import Page, expect  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MAX_GUESSES = 6  # MAX_GUESSES in game.js
ANSWER_ID = "tenafly-borough-bergen"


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


def _munis():
    return json.loads((REPO_ROOT / "data" / "municipalities.json").read_text())


def _display_names(munis):
    """Mirror the display-name rule in game.js loadData()."""
    counts = {}
    for m in munis:
        key = (m["name"], m["county"])
        counts[key] = counts.get(key, 0) + 1
    out = {}
    for m in munis:
        if counts[(m["name"], m["county"])] > 1:
            out[m["id"]] = f'{m["name"]} ({m["type"]}), {m["county"]}'
        else:
            out[m["id"]] = f'{m["name"]}, {m["county"]}'
    return out


def test_losing_a_game(page: Page, site_url: str):
    munis = _munis()
    names = _display_names(munis)
    answer = next(m for m in munis if m["id"] == ANSWER_ID)
    wrong = [names[m["id"]] for m in munis if m["id"] != ANSWER_ID][:MAX_GUESSES]
    assert len(wrong) == MAX_GUESSES

    # Pin today's answer. The schedule starts yesterday and repeats the answer
    # so the test also holds if UTC midnight passes while it runs.
    start = datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=1)
    schedule = {"start_date": start.isoformat(), "munis": [ANSWER_ID] * 3}
    page.route(
        "**/data/schedule.json",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(schedule)
        ),
    )

    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    page.goto(site_url)
    expect(page.locator("#guess-grid .row")).to_have_count(MAX_GUESSES)
    page.keyboard.press("Escape")  # first-visit how-to dialog

    rows = page.locator("#guess-grid .row:not(.empty)")
    for i, guess in enumerate(wrong, start=1):
        expect(page.locator("#guess-input")).to_be_enabled()
        page.fill("#guess-input", guess)
        page.click("#guess-btn")
        expect(rows).to_have_count(i)

    # Loss state: answer revealed, no win message, input locked.
    end_message = page.locator("#end-message")
    expect(page.locator("#end-state")).not_to_have_class(re.compile(r"\bhidden\b"))
    expect(end_message).to_have_text(f"The answer was {answer['name']}, {answer['county']}.")
    expect(end_message).not_to_contain_text("Got it")
    expect(page.locator("#guess-input")).to_be_disabled()
    expect(page.locator("#guess-btn")).to_be_disabled()
    expect(page.locator("#guess-grid .row.empty")).to_have_count(0)

    # Stats: one game played, no wins, no streak.
    page.click("#stats-btn")
    expect(page.locator("#stats-dialog")).to_have_attribute("open", "")
    expect(page.locator("#stat-played")).to_have_text("1")
    expect(page.locator("#stat-winpct")).to_have_text("0%")
    expect(page.locator("#stat-streak")).to_have_text("0")
    expect(page.locator("#stat-max")).to_have_text("0")
    fills = page.locator("#stat-dist .fill")
    expect(fills).to_have_count(MAX_GUESSES)
    for i in range(MAX_GUESSES):
        expect(fills.nth(i)).to_have_text("0")

    assert errors == [], f"page errors: {errors}"


def test_municipalities_data_failure_shows_error(page: Page, site_url: str):
    page.route(
        "**/data/municipalities.json",
        lambda route: route.fulfill(status=500, body="server error"),
    )
    page_errors = []
    page.on("pageerror", lambda e: page_errors.append(str(e)))

    page.goto(site_url)

    # game.js retries once after 500ms before giving up, so allow some time.
    expect(page.locator("#note")).to_contain_text(
        re.compile(r"error|try again|couldn't", re.I), timeout=10_000
    )
    expect(page.locator("#note button")).to_be_visible()  # retry button
    expect(page.locator("#guess-grid .row")).to_have_count(0)

    assert page_errors == [], f"uncaught page errors: {page_errors}"
