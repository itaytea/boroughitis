"""Browser test: share button label, Shared/Copied announcements, URL in copied text.

Needs pytest-playwright and a Chromium install. When pytest-playwright is not
installed (as in the plain unit-test workflow) this module is skipped.
"""
import functools
import http.server
import pathlib
import threading

import pytest

pytest.importorskip("pytest_playwright", reason="pytest-playwright not installed")
from playwright.sync_api import Page, expect  # noqa: E402

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

# Stubs installed before the page scripts run. __shareCalls / __copied record use.
STUB_CLIPBOARD_ONLY = """
window.__copied = [];
Object.defineProperty(navigator, 'share', {value: undefined, configurable: true});
Object.defineProperty(navigator, 'clipboard', {
  value: {writeText: (t) => { window.__copied.push(t); return Promise.resolve(); }},
  configurable: true,
});
"""
STUB_SHARE = """
window.__shared = [];
Object.defineProperty(navigator, 'share', {
  value: (d) => { window.__shared.push(d); return Promise.resolve(); },
  configurable: true,
});
"""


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


def finish_game(page: Page, site_url: str):
    """Open the page and make guesses until the game ends (win or lose)."""
    page.goto(site_url)
    expect(page.locator("#guess-grid .row")).to_have_count(6)
    if page.locator("#howto-dialog[open]").count():
        page.keyboard.press("Escape")
    names = page.eval_on_selector_all("#muni-options option", "els => els.map(e => e.value)")
    for name in names[:6]:
        if page.locator("#end-state").is_visible():
            break
        page.fill("#guess-input", name)
        page.click("#guess-btn")
    expect(page.locator("#end-state")).to_be_visible()


def test_clipboard_label_note_and_url(page: Page, site_url: str):
    page.add_init_script(STUB_CLIPBOARD_ONLY)
    finish_game(page, site_url)

    btn = page.locator("#share-btn")
    expect(btn).to_have_attribute("aria-label", "Copy result to clipboard")
    btn.click()
    expect(page.locator("#note")).to_have_text("Copied to clipboard!")

    copied = page.evaluate("window.__copied")
    assert len(copied) == 1
    expected_url = site_url  # origin + "/" pathname
    assert copied[0].splitlines()[-1] == expected_url
    assert copied[0].startswith("Boroughitis #")


def test_share_label_and_shared_note(page: Page, site_url: str):
    page.add_init_script(STUB_SHARE)
    finish_game(page, site_url)

    btn = page.locator("#share-btn")
    expect(btn).to_have_attribute("aria-label", "Share result")
    btn.click()
    expect(page.locator("#note")).to_have_text("Shared!")
    expect(page.locator("#sr-status")).to_have_text("Shared!")

    shared = page.evaluate("window.__shared")
    assert len(shared) == 1
    assert shared[0]["url"] == site_url


def test_single_live_region(page: Page, site_url: str):
    page.goto(site_url)
    expect(page.locator("#sr-status")).to_have_attribute("aria-live", "polite")
    assert page.locator("[aria-live], [role=status]").count() == 1
