"""Shared fixtures for the Playwright browser tests.

Mocked tests (default) run server.js against tests/e2e/mock_openrouter.py.
Tests marked `live` run server.js against the real OpenRouter API, using
OPENROUTER_API_KEY from .env; they are skipped when no key is configured.
"""

from __future__ import annotations

import os
import socket
import subprocess
import time
from pathlib import Path

import pytest
from dotenv import load_dotenv
from playwright.sync_api import Page, expect

from mock_openrouter import MockOpenRouter

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

TEST_KEY = "sk-or-test-key"

expect.set_options(timeout=10_000)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_server(upstream_url: str | None) -> tuple[subprocess.Popen, str, Path]:
    port = _free_port()
    env = {**os.environ, "PORT": str(port)}
    if upstream_url:
        env["OPENROUTER_BASE_URL"] = upstream_url
    else:
        env.pop("OPENROUTER_BASE_URL", None)
    log = ROOT / "tests" / "e2e" / f".server-{port}.log"
    proc = subprocess.Popen(
        ["node", "server.js"], cwd=ROOT, env=env,
        stdout=log.open("w"), stderr=subprocess.STDOUT,
    )
    deadline = time.time() + 15
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"server.js exited early:\n{log.read_text()}")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return proc, f"http://127.0.0.1:{port}/images/", log
        except OSError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError(f"server.js did not start:\n{log.read_text()}")


def _stop_server(proc: subprocess.Popen, log: Path) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.unlink(missing_ok=True)


# ── Mocked stack ──────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def mock_upstream():
    mock = MockOpenRouter()
    yield mock
    mock.stop()


@pytest.fixture(scope="session")
def app_url(mock_upstream):
    proc, url, log = _start_server(mock_upstream.url)
    yield url
    _stop_server(proc, log)


@pytest.fixture
def mock(mock_upstream):
    """The mock upstream, reset for this test."""
    mock_upstream.reset()
    yield mock_upstream


@pytest.fixture
def browser_context_args(browser_context_args):
    return {
        **browser_context_args,
        "permissions": ["clipboard-read", "clipboard-write"],
        "accept_downloads": True,
    }


def dismiss_privacy(page: Page) -> None:
    btn = page.locator("#privacy-ok")
    expect(btn).to_be_visible()
    btn.click()
    expect(page.locator("#privacy-overlay")).to_have_count(0)


@pytest.fixture
def open_page(page: Page, app_url, mock):
    """Open a page of the app (relative to /images/) and dismiss the privacy modal."""

    def _open(path: str, *, dismiss: bool = True) -> Page:
        page.goto(app_url + path)
        if dismiss:
            dismiss_privacy(page)
        return page

    return _open


# ── Live stack ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def live_key():
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        pytest.skip("OPENROUTER_API_KEY not set in .env")
    return key


@pytest.fixture(scope="session")
def live_url(live_key):
    proc, url, log = _start_server(None)
    yield url
    _stop_server(proc, log)
