"""key.html, the privacy modal, language toggle, and tool switching."""

import re

from playwright.sync_api import Page, expect

from conftest import TEST_KEY


# ── key.html ──────────────────────────────────────────────────────────────────

def test_key_page_requires_a_key(open_page):
    page = open_page("key.html", dismiss=False)
    page.get_by_role("button", name="Images").click()
    expect(page.locator("#error-msg")).to_have_text("Please enter your API key.")
    expect(page).to_have_url(re.compile(r"key\.html"))

    # Typing clears the error.
    page.fill("#api-key", "x")
    expect(page.locator("#error-msg")).to_have_text("")


def test_key_page_toggles_visibility(open_page):
    page = open_page("key.html", dismiss=False)
    key_input = page.locator("#api-key")
    expect(key_input).to_have_attribute("type", "password")
    page.click("#toggle-vis")
    expect(key_input).to_have_attribute("type", "text")
    page.click("#toggle-vis")
    expect(key_input).to_have_attribute("type", "password")


def test_key_page_opens_images_with_key(open_page):
    page = open_page("key.html", dismiss=False)
    page.fill("#api-key", "  sk-or-a/b+c  ")
    page.get_by_role("button", name="Images").click()
    expect(page).to_have_url(re.compile(r"/images/image\.html\?key=sk-or-a%2Fb%2Bc&lang=en$"))


def test_key_page_opens_chat_with_key_via_enter_after_choice(open_page):
    page = open_page("key.html", dismiss=False)
    page.fill("#api-key", TEST_KEY)
    page.get_by_role("button", name="Chat").click()
    expect(page).to_have_url(re.compile(rf"/images/chat\.html\?key={TEST_KEY}&lang=en$"))


def test_key_page_keeps_language(open_page):
    page = open_page("key.html?lang=de", dismiss=False)
    expect(page.locator("h1")).not_to_have_text("Enter your API key")
    page.fill("#api-key", TEST_KEY)
    page.locator('button[data-dest="chat"]').click()
    expect(page).to_have_url(re.compile(r"chat\.html\?key=.*&lang=de$"))


# ── Privacy modal ─────────────────────────────────────────────────────────────

def test_privacy_modal_shown_on_every_load(open_page):
    page = open_page(f"chat.html?key={TEST_KEY}", dismiss=False)
    expect(page.get_by_role("dialog")).to_contain_text("Data Protection Notice")
    page.click("#privacy-ok")
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.reload()
    expect(page.get_by_role("dialog")).to_be_visible()


# ── Missing key ───────────────────────────────────────────────────────────────

def test_chat_without_key_shows_instructions(open_page, mock):
    page = open_page("chat.html", dismiss=False)
    expect(page.locator("body")).to_contain_text("?key=sk-or-")
    expect(page.locator("#chat-input")).to_have_count(0)
    assert mock.calls("models") == []


def test_image_without_key_shows_instructions(open_page, mock):
    page = open_page("image.html", dismiss=False)
    expect(page.locator("body")).to_contain_text("?key=YOUR_OPENROUTER_API_KEY")
    expect(page.locator("#form-generate")).to_have_count(0)
    assert mock.calls("models") == []


# ── Language toggle ───────────────────────────────────────────────────────────

def test_language_toggle_switches_to_german(open_page):
    page = open_page(f"chat.html?key={TEST_KEY}")
    expect(page.locator("#btn-new-chat")).to_contain_text("Start new Chat")
    page.locator("#lang-toggle").get_by_role("button", name="DE").click()
    expect(page).to_have_url(re.compile(r"lang=de"))
    expect(page).to_have_url(re.compile(rf"key={TEST_KEY}"))
    expect(page.locator("html")).to_have_attribute("lang", "de")
    expect(page.locator("#btn-new-chat")).to_contain_text("Neuen Chat starten")


# ── Tool switcher ─────────────────────────────────────────────────────────────

def test_tool_switch_carries_key_and_language(open_page):
    page = open_page(f"chat.html?key={TEST_KEY}&lang=de")
    page.select_option("#tool-switch", "image.html")
    expect(page).to_have_url(re.compile(rf"/images/image\.html\?key={TEST_KEY}&lang=de$"))
    page.click("#privacy-ok")
    page.select_option("#tool-switch", "chat.html")
    expect(page).to_have_url(re.compile(rf"/images/chat\.html\?key={TEST_KEY}&lang=de$"))
