"""End-to-end tests against the real OpenRouter API.

Uses OPENROUTER_API_KEY from .env (skipped when missing). These cost a little
credit, so they use a cheap model with small token limits. Image generation is
the most expensive call and only runs with LIVE_IMAGE=1.

  pytest -m live              # only live tests
  pytest -m "not live"        # everything else (no network/credits needed*)
  LIVE_IMAGE=1 pytest -m live # include live image generation

  * chat.html still loads marked/DOMPurify from the jsDelivr CDN.

Override models with LIVE_TEXT_MODEL / LIVE_IMAGE_MODEL.
"""

import base64
import json
import os
import re
import urllib.error
import urllib.request

import pytest
from playwright.sync_api import Page, expect

from conftest import dismiss_privacy
from mock_openrouter import TINY_PNG_B64

pytestmark = pytest.mark.live

TEXT_MODEL = os.environ.get("LIVE_TEXT_MODEL", "openai/gpt-4o-mini")
IMAGE_MODEL = os.environ.get("LIVE_IMAGE_MODEL", "google/gemini-2.5-flash-image")
LIVE_TIMEOUT = 60_000


def open_live(page: Page, live_url: str, path: str) -> Page:
    page.goto(live_url + path)
    dismiss_privacy(page)
    return page


def select_model(page: Page, select: str, model: str) -> None:
    # Wait for the live list (it has far more entries than the fallback list).
    expect(page.locator(f"{select} option")).not_to_have_count(0)
    page.wait_for_function(f"document.querySelectorAll('{select} option').length > 10",
                           timeout=LIVE_TIMEOUT)
    if page.locator(f'{select} option[value="{model}"]').count() == 0:
        pytest.skip(f"{model} is not offered for {select}; set LIVE_*_MODEL")
    page.select_option(select, model)


def test_models_endpoint(live_url, live_key):
    req = urllib.request.Request(f"{live_url}api/models", headers={"x-api-key": live_key})
    with urllib.request.urlopen(req, timeout=30) as res:
        data = json.load(res)
    ids = {m["id"] for m in data["data"]}
    assert len(ids) > 50
    assert TEXT_MODEL in ids


def test_invalid_key_is_rejected(live_url):
    req = urllib.request.Request(
        f"{live_url}api/chat", method="POST",
        headers={"x-api-key": "sk-or-v1-invalid", "Content-Type": "application/json"},
        data=json.dumps({"model": TEXT_MODEL, "messages": [{"role": "user", "content": "hi"}]}).encode(),
    )
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(req, timeout=30)
    assert exc.value.code == 401


def test_invalid_key_shows_message_in_chat(page, live_url):
    open_live(page, live_url, "chat.html?key=sk-or-v1-invalid")
    page.fill("#chat-input", "hi")
    page.click("#btn-send")
    expect(page.locator(".message.error")).to_contain_text("Invalid API key", timeout=LIVE_TIMEOUT)


def test_chat_roundtrip(page, live_url, live_key):
    open_live(page, live_url, f"chat.html?key={live_key}")
    select_model(page, "#chat-model", TEXT_MODEL)
    page.fill("#chat-system-task", "Reply with a single word only.")
    page.click("text=Parameters")
    page.fill("#chat-max-tokens", "20")
    page.fill("#chat-input", "Say the word: pong")
    page.click("#btn-send")
    reply = page.locator(".message.assistant:not(#typing-indicator) .message-bubble")
    expect(reply).to_have_count(1, timeout=LIVE_TIMEOUT)
    expect(page.locator("#btn-send")).to_be_enabled(timeout=LIVE_TIMEOUT)
    expect(reply).to_contain_text("pong", ignore_case=True)
    expect(page.locator(".message.error")).to_have_count(0)


def test_improve_prompt(page, live_url, live_key):
    open_live(page, live_url, f"image.html?key={live_key}&tab=improve-prompt")
    select_model(page, "#ip-model", TEXT_MODEL)
    page.fill("#ip-prompt", "cat on a roof")
    page.click("#form-ip [type=submit]")
    expect(page.locator("#results-ip .cursor")).to_have_count(0, timeout=LIVE_TIMEOUT)
    expect(page.locator("#results-ip .error-card")).to_have_count(0)
    text = page.locator("#results-ip .text-card p").inner_text()
    assert len(text.split()) > 5


def test_image_to_prompt(page, live_url, live_key, tmp_path):
    f = tmp_path / "orange.png"
    f.write_bytes(base64.b64decode(TINY_PNG_B64))
    open_live(page, live_url, f"image.html?key={live_key}&tab=image-to-prompt")
    select_model(page, "#i2p-model", TEXT_MODEL)
    page.set_input_files("#i2p-file", str(f))
    page.click("#form-i2p [type=submit]")
    expect(page.locator("#results-i2p .text-card p")).not_to_be_empty(timeout=LIVE_TIMEOUT)
    expect(page.locator("#results-i2p .cursor")).to_have_count(0, timeout=LIVE_TIMEOUT)
    expect(page.locator("#results-i2p .error-card")).to_have_count(0)


def test_credits_page(page, live_url, live_key):
    page.goto(f"{live_url}credits.html?key={live_key}")
    expect(page.locator("#content .row")).not_to_have_count(0, timeout=LIVE_TIMEOUT)
    expect(page.locator("#content .error")).to_have_count(0)


@pytest.mark.skipif(os.environ.get("LIVE_IMAGE") != "1", reason="set LIVE_IMAGE=1 to run (costs more)")
def test_generate_image(page, live_url, live_key):
    open_live(page, live_url, f"image.html?key={live_key}")
    select_model(page, "#gen-model", IMAGE_MODEL)
    page.fill("#gen-prompt", "a simple flat orange circle on white background")
    page.click('[data-ratio="1:1"]')
    page.click("#btn-generate")
    card = page.locator("#results-generate .image-card")
    expect(card.or_(page.locator("#results-generate .error-card"))).to_have_count(1, timeout=120_000)
    expect(page.locator("#results-generate .error-card")).to_have_count(0)
    expect(card.locator("img")).to_have_attribute("src", re.compile(r"^data:image/"))
