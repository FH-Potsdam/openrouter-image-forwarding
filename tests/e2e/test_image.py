"""image.html: Generate Image, Image to Prompt, Improve Prompt."""

import base64
import re

import pytest
from playwright.sync_api import Page, expect

from conftest import TEST_KEY
from mock_openrouter import TINY_PNG_B64, TINY_PNG_DATA_URL, error, image_response, sse

PLACEHOLDER_PREFIX = "data:image/svg+xml"


@pytest.fixture
def images(open_page) -> Page:
    page = open_page(f"image.html?key={TEST_KEY}")
    expect(page.locator('#gen-model option[value="acme/painter"]')).to_have_count(1)
    return page


@pytest.fixture
def png_file(tmp_path):
    f = tmp_path / "ref.png"
    f.write_bytes(base64.b64decode(TINY_PNG_B64))
    return str(f)


# ── Tabs ──────────────────────────────────────────────────────────────────────

def test_tabs_switch_panels_and_update_url(images):
    expect(images.locator("#panel-generate")).to_be_visible()
    images.click('.tab[data-tab="improve-prompt"]')
    expect(images.locator("#panel-improve-prompt")).to_be_visible()
    expect(images.locator("#panel-generate")).to_be_hidden()
    expect(images).to_have_url(re.compile(rf"key={TEST_KEY}&tab=improve-prompt&lang=en"))


def test_initial_tab_from_url(open_page):
    page = open_page(f"image.html?key={TEST_KEY}&tab=image-to-prompt")
    expect(page.locator("#panel-image-to-prompt")).to_be_visible()
    expect(page.locator('.tab[data-tab="image-to-prompt"]')).to_have_class(re.compile("active"))


def test_unknown_tab_in_url_is_ignored(open_page):
    page = open_page(f"image.html?key={TEST_KEY}&tab=nope")
    expect(page.locator("#panel-generate")).to_be_visible()


# ── Models ────────────────────────────────────────────────────────────────────

def test_model_lists_filtered_by_modality(images):
    values = lambda sel: sorted(images.locator(f"{sel} option").evaluate_all("e => e.map(o => o.value)"))
    assert values("#gen-model") == ["acme/painter"]
    assert values("#i2p-model") == ["acme/painter", "openai/gpt-4o", "openai/gpt-4o-mini"]
    assert values("#ip-model") == ["acme/text-only", "openai/gpt-4o", "openai/gpt-4o-mini"]
    expect(images.locator("#i2p-model")).to_have_value("openai/gpt-4o")


# ── Aspect ratio chips ────────────────────────────────────────────────────────

def test_aspect_ratio_chips(images):
    aspect = images.locator("#gen-aspect")
    portrait = images.locator('[data-orient="portrait"]')
    expect(aspect).to_have_value("")
    expect(portrait).to_be_disabled()

    images.click('[data-ratio="16:9"]')
    expect(aspect).to_have_value("16:9")
    expect(images.locator('[data-ratio="16:9"]')).to_have_attribute("aria-pressed", "true")
    expect(portrait).to_be_enabled()

    portrait.click()
    expect(aspect).to_have_value("9:16")

    # 1:1 and 21:9 cannot be rotated.
    images.click('[data-ratio="1:1"]')
    expect(aspect).to_have_value("1:1")
    expect(portrait).to_be_disabled()
    images.click('[data-ratio="21:9"]')
    expect(aspect).to_have_value("21:9")

    # Clicking the active chip clears it.
    images.click('[data-ratio="21:9"]')
    expect(aspect).to_have_value("")


# ── Generate image ────────────────────────────────────────────────────────────

def test_generate_image(images, mock):
    images.fill("#gen-prompt", "a red fox")
    images.click('[data-ratio="4:3"]')
    images.click('[data-orient="portrait"]')
    images.click("#btn-generate")

    card = images.locator("#results-generate .image-card")
    expect(card).to_have_count(1)
    expect(card.locator("img")).to_have_attribute("src", TINY_PNG_DATA_URL)
    expect(card.locator(".meta-prompt")).to_have_text("a red fox")
    expect(card.locator(".meta-tag")).to_have_text(["acme/painter", "3:4"])
    expect(card.locator("a[download]")).to_have_attribute("download", "generated.png")
    expect(images.locator("#results-generate .empty-state")).to_have_count(0)
    expect(images.locator("#btn-generate")).to_be_enabled()

    body = mock.last("image")["body"]
    assert body["model"] == "acme/painter"
    assert body["messages"] == [{"role": "user", "content": "a red fox"}]
    assert body["image_config"] == {"aspect_ratio": "3:4"}


def test_generate_requires_prompt(images, mock):
    images.click("#btn-generate")
    images.wait_for_timeout(300)
    assert mock.calls("image") == []


def test_new_results_are_prepended(images, mock):
    images.fill("#gen-prompt", "first")
    images.click("#btn-generate")
    expect(images.locator(".image-card")).to_have_count(1)
    images.fill("#gen-prompt", "second")
    images.click("#btn-generate")
    expect(images.locator(".image-card .meta-prompt")).to_have_text(["second", "first"])


def test_generate_shows_loading_state(images, mock):
    mock.on("image", {**image_response(), "delay": 1})
    images.fill("#gen-prompt", "slow")
    images.click("#btn-generate")
    expect(images.locator("#results-generate .loading")).to_be_visible()
    expect(images.locator("#btn-generate")).to_be_disabled()
    expect(images.locator(".image-card")).to_have_count(1)
    expect(images.locator("#results-generate .loading")).to_have_count(0)


def test_generate_without_image_in_response(images, mock):
    mock.on("image", {"json": {"choices": [{"message": {"content": "I can't draw"}}]}})
    images.fill("#gen-prompt", "x")
    images.click("#btn-generate")
    expect(images.locator("#results-generate .error-card")).to_be_visible()
    expect(images.locator(".image-card")).to_have_count(0)


@pytest.mark.parametrize("status,text", [
    (401, "Invalid or missing API key"),
    (402, "Insufficient credits"),
    (429, "Rate limit"),
    (400, "Bad aspect"),
    (503, ""),
])
def test_generate_http_errors(images, mock, status, text):
    mock.on("image", error(status, "Bad aspect"))
    images.fill("#gen-prompt", "x")
    images.click("#btn-generate")
    expect(images.locator("#results-generate .error-card")).to_contain_text(text)
    expect(images.locator("#btn-generate")).to_be_enabled()


def test_error_message_is_not_rendered_as_html(images, mock):
    mock.on("improve", error(400, '<img src=x onerror="window.__xss=1">'))
    images.click('.tab[data-tab="improve-prompt"]')
    images.fill("#ip-prompt", "x")
    images.click("#form-ip [type=submit]")
    expect(images.locator("#results-ip .error-card")).to_contain_text("<img src=x")
    assert images.locator("#results-ip .error-card img").count() == 0
    assert images.evaluate("window.__xss") is None


def test_generated_image_url_is_escaped(images, mock):
    mock.on("image", image_response('data:image/png;base64,AAAA" onerror="window.__xss=1'))
    images.fill("#gen-prompt", "x")
    images.click("#btn-generate")
    expect(images.locator(".image-card")).to_have_count(1)
    assert images.locator(".image-card img[onerror]").count() == 0
    assert images.evaluate("window.__xss") is None


# ── Reference images ──────────────────────────────────────────────────────────

def test_use_generated_image_as_reference(images, mock):
    images.fill("#gen-prompt", "base")
    images.click("#btn-generate")
    use_ref = images.locator(".btn-use-ref")
    use_ref.click()
    expect(use_ref).to_have_text("Selected ✓")
    expect(images.locator("#gen-last-thumb")).to_have_attribute("src", TINY_PNG_DATA_URL)
    expect(images.locator("#i2p-last-thumb")).to_have_attribute("src", TINY_PNG_DATA_URL)
    expect(images.locator("#btn-use-last-gen")).to_be_visible()

    images.fill("#gen-prompt", "variation")
    images.click("#btn-generate")
    expect(images.locator(".image-card")).to_have_count(2)
    content = mock.last("image")["body"]["messages"][0]["content"]
    assert content[0] == {"type": "image_url", "image_url": {"url": TINY_PNG_DATA_URL}}
    assert content[1] == {"type": "text", "text": "variation"}
    expect(images.locator(".image-card").first.locator(".meta-tag--ref")).to_be_visible()


def test_reference_toggle_and_remove(images, mock):
    images.fill("#gen-prompt", "base")
    images.click("#btn-generate")
    use_ref = images.locator(".btn-use-ref")

    use_ref.click()
    use_ref.click()  # second click deselects
    expect(use_ref).to_have_text("Use as reference")
    expect(images.locator("#gen-last-thumb")).to_have_attribute("src", re.compile("^" + re.escape(PLACEHOLDER_PREFIX)))

    use_ref.click()
    images.click("#btn-use-last-gen")
    expect(use_ref).to_have_text("Use as reference")
    expect(images.locator("#btn-use-last-gen")).to_be_hidden()

    images.click("#btn-generate")
    expect(images.locator(".image-card")).to_have_count(2)
    assert mock.last("image")["body"]["messages"][0]["content"] == "base"


def test_generate_with_uploaded_reference(images, mock, png_file):
    images.click("#panel-generate details.advanced-toggle summary")
    images.set_input_files("#gen-ref-file", png_file)
    expect(images.locator("#gen-last-thumb")).to_have_attribute("src", re.compile("^blob:"))
    images.fill("#gen-prompt", "from upload")
    images.click("#btn-generate")
    expect(images.locator(".image-card")).to_have_count(1)
    content = mock.last("image")["body"]["messages"][0]["content"]
    assert content[0]["image_url"]["url"].startswith("data:image/png;base64,")

    images.click("#btn-use-last-gen")
    expect(images.locator("#gen-last-thumb")).to_have_attribute("src", re.compile("^" + re.escape(PLACEHOLDER_PREFIX)))
    images.click("#btn-generate")
    expect(images.locator(".image-card")).to_have_count(2)
    assert mock.last("image")["body"]["messages"][0]["content"] == "from upload"


# ── Image to prompt ───────────────────────────────────────────────────────────

@pytest.fixture
def i2p(images) -> Page:
    images.click('.tab[data-tab="image-to-prompt"]')
    return images


def test_i2p_requires_an_image(i2p, mock):
    i2p.click("#form-i2p [type=submit]")
    expect(i2p.locator("#results-i2p .error-card")).to_contain_text("Please upload an image")
    assert mock.calls("i2p") == []


def test_i2p_from_url(i2p, mock):
    i2p.fill("#i2p-url", "https://example.com/cat.jpg")
    expect(i2p.locator("#i2p-last-thumb")).to_have_attribute("src", "https://example.com/cat.jpg")
    i2p.click("#form-i2p [type=submit]")
    expect(i2p.locator("#results-i2p .text-card p")).to_have_text("A small orange square")
    expect(i2p.locator("#results-i2p .cursor")).to_have_count(0)

    body = mock.last("i2p")["body"]
    assert body["model"] == "openai/gpt-4o"
    assert body["messages"][1]["content"][0]["image_url"]["url"] == "https://example.com/cat.jpg"


def test_i2p_from_upload(i2p, mock, png_file):
    i2p.set_input_files("#i2p-file", png_file)
    i2p.select_option("#i2p-model", "openai/gpt-4o-mini")
    i2p.click("#form-i2p [type=submit]")
    expect(i2p.locator("#results-i2p .text-card p")).to_have_text("A small orange square")
    body = mock.last("i2p")["body"]
    assert body["model"] == "openai/gpt-4o-mini"
    assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")


def test_i2p_remove_clears_url(i2p, mock):
    i2p.fill("#i2p-url", "https://example.com/cat.jpg")
    i2p.click("#btn-use-last-i2p")
    expect(i2p.locator("#i2p-url")).to_have_value("")
    expect(i2p.locator("#i2p-last-thumb")).to_have_attribute("src", re.compile("^" + re.escape(PLACEHOLDER_PREFIX)))
    i2p.click("#form-i2p [type=submit]")
    expect(i2p.locator("#results-i2p .error-card")).to_be_visible()


def test_i2p_with_selected_reference(images, mock):
    images.fill("#gen-prompt", "base")
    images.click("#btn-generate")
    images.click(".btn-use-ref")
    images.click('.tab[data-tab="image-to-prompt"]')
    images.click("#form-i2p [type=submit]")
    expect(images.locator("#results-i2p .text-card")).to_be_visible()
    assert mock.last("i2p")["body"]["messages"][1]["content"][0]["image_url"]["url"] == TINY_PNG_DATA_URL


def test_i2p_use_as_prompt(i2p):
    i2p.fill("#i2p-url", "https://example.com/cat.jpg")
    i2p.click("#form-i2p [type=submit]")
    expect(i2p.locator("#results-i2p .text-card p")).to_have_text("A small orange square")
    i2p.get_by_role("button", name="Use as prompt").click()
    expect(i2p.locator("#panel-generate")).to_be_visible()
    expect(i2p.locator("#gen-prompt")).to_have_value("A small orange square")


def test_i2p_error(i2p, mock):
    mock.on("i2p", error(402, "no credits"))
    i2p.fill("#i2p-url", "https://example.com/cat.jpg")
    i2p.click("#form-i2p [type=submit]")
    expect(i2p.locator("#results-i2p .error-card")).to_contain_text("Insufficient credits")


# ── Improve prompt ────────────────────────────────────────────────────────────

@pytest.fixture
def ip(images) -> Page:
    images.click('.tab[data-tab="improve-prompt"]')
    return images


def test_improve_prompt_streams(ip, mock):
    mock.on("improve", {**sse("A majestic ", "dog ", "in a forest"), "chunk_delay": 0.2})
    ip.fill("#ip-prompt", "dog in forest")
    ip.click("#form-ip [type=submit]")
    text = ip.locator("#results-ip .text-card p")
    expect(ip.locator("#results-ip .cursor")).to_be_visible()  # streaming cursor
    expect(text).to_have_text("A majestic dog in a forest")
    expect(ip.locator("#results-ip .cursor")).to_have_count(0)

    body = mock.last("improve")["body"]
    assert body["model"] == "openai/gpt-4o"
    assert body["messages"][1] == {"role": "user", "content": "dog in forest"}


def test_improve_prompt_copy(ip):
    ip.fill("#ip-prompt", "dog")
    ip.click("#form-ip [type=submit]")
    expect(ip.locator("#results-ip .text-card p")).to_have_text("A majestic dog in a misty forest")
    copy = ip.get_by_role("button", name="Copy")
    copy.click()
    expect(ip.get_by_role("button", name="Copied!")).to_be_visible()
    assert ip.evaluate("navigator.clipboard.readText()") == "A majestic dog in a misty forest"


def test_improve_prompt_use_as_prompt(ip):
    ip.fill("#ip-prompt", "dog")
    ip.click("#form-ip [type=submit]")
    expect(ip.locator("#results-ip .text-card")).to_be_visible()
    ip.get_by_role("button", name="Use as prompt").click()
    expect(ip.locator("#gen-prompt")).to_have_value("A majestic dog in a misty forest")
    expect(ip).to_have_url(re.compile("tab=generate"))


def test_improve_prompt_in_stream_error(ip, mock):
    mock.on("improve", {"sse": [{"error": {"code": 429, "message": "slow down"}}]})
    ip.fill("#ip-prompt", "dog")
    ip.click("#form-ip [type=submit]")
    expect(ip.locator("#results-ip .error-card")).to_contain_text("Rate limit")
