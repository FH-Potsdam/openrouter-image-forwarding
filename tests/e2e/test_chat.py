"""chat.html: models, streaming, system prompt, history, export/import, errors."""

import json

import pytest
from playwright.sync_api import Page, expect

from conftest import TEST_KEY
from mock_openrouter import error, sse


@pytest.fixture
def chat(open_page) -> Page:
    page = open_page(f"chat.html?key={TEST_KEY}")
    # Wait until the live model list has replaced the fallback list.
    expect(page.locator('#chat-model option[value="acme/text-only"]')).to_have_count(1)
    return page


def send(page: Page, text: str) -> None:
    page.fill("#chat-input", text)
    page.click("#btn-send")


def assistant_bubbles(page: Page):
    return page.locator(".message.assistant:not(#typing-indicator) .message-bubble")


# ── Models ────────────────────────────────────────────────────────────────────

def test_models_are_loaded_and_filtered(chat, mock):
    assert mock.last("models")["headers"]["Authorization"] == f"Bearer {TEST_KEY}"
    options = chat.locator("#chat-model option")
    values = options.evaluate_all("els => els.map(e => e.value)")
    # Image-output models are excluded from the chat list.
    assert sorted(values) == ["acme/text-only", "openai/gpt-4o", "openai/gpt-4o-mini"]
    groups = chat.locator("#chat-model optgroup").evaluate_all("els => els.map(e => e.label)")
    assert groups == ["acme", "openai"]
    expect(chat.locator("#chat-model")).to_have_value("openai/gpt-4o")


def test_fallback_models_when_api_fails(open_page, mock):
    mock.on("models", error(500, "boom"))
    page = open_page(f"chat.html?key={TEST_KEY}")
    expect(page.locator("#chat-model")).to_be_enabled()
    expect(page.locator('#chat-model option[value="mistralai/mistral-large"]')).to_have_count(1)
    expect(page.locator("#chat-model")).to_have_value("openai/gpt-4o")


def test_model_picked_before_list_loads_is_kept(open_page, mock):
    mock.on("models", {"json": {"data": [
        {"id": "openai/gpt-4o-mini", "name": "GPT-4o mini",
         "architecture": {"output_modalities": ["text"]}},
        {"id": "openai/gpt-4o", "name": "GPT-4o",
         "architecture": {"output_modalities": ["text"]}},
    ]}, "delay": 1.5})
    page = open_page(f"chat.html?key={TEST_KEY}")
    page.select_option("#chat-model", "openai/gpt-4o-mini")
    # Live list arrives (fallback-only models disappear) …
    expect(page.locator('#chat-model option[value="mistralai/mistral-large"]')).to_have_count(0)
    # … but the user's choice survives.
    expect(page.locator("#chat-model")).to_have_value("openai/gpt-4o-mini")


# ── Sending & streaming ───────────────────────────────────────────────────────

def test_send_streams_markdown_reply(chat, mock):
    send(chat, "Hi there")
    expect(chat.locator(".message.user .message-bubble")).to_have_text("Hi there")
    reply = assistant_bubbles(chat).last
    expect(reply).to_have_text("Hello world")
    expect(reply.locator("strong")).to_have_text("world")
    expect(chat.locator("#typing-indicator")).to_have_count(0)
    expect(chat.locator("#btn-send")).to_be_enabled()
    expect(chat.locator("#chat-input")).to_have_value("")

    body = mock.last("chat")["body"]
    assert body["model"] == "openai/gpt-4o"
    assert body["stream"] is True
    assert body["messages"] == [{"role": "user", "content": "Hi there"}]
    # Default slider values are sent, empty optional fields are not.
    assert body["temperature"] == 1
    assert body["top_p"] == 1
    assert body["frequency_penalty"] == 0
    assert body["presence_penalty"] == 0
    for k in ("max_tokens", "top_k", "seed"):
        assert k not in body


def test_ctrl_enter_sends(chat, mock):
    chat.fill("#chat-input", "via keyboard")
    chat.press("#chat-input", "Control+Enter")
    expect(assistant_bubbles(chat)).to_have_count(1)
    assert mock.last("chat")["body"]["messages"][-1]["content"] == "via keyboard"


def test_empty_message_is_not_sent(chat, mock):
    chat.fill("#chat-input", "   ")
    chat.click("#btn-send")
    chat.wait_for_timeout(300)
    assert mock.calls("chat") == []
    expect(chat.locator(".message")).to_have_count(0)


def test_send_disabled_while_streaming(chat, mock):
    mock.on("chat", {**sse("slow ", "reply"), "chunk_delay": 0.5})
    send(chat, "first")
    expect(chat.locator("#btn-send")).to_be_disabled()
    expect(assistant_bubbles(chat).last).to_have_text("slow reply")
    expect(chat.locator("#btn-send")).to_be_enabled()


def test_multi_turn_sends_history(chat, mock):
    send(chat, "one")
    expect(assistant_bubbles(chat)).to_have_count(1)
    mock.on("chat", sse("second answer"))
    send(chat, "two")
    expect(assistant_bubbles(chat)).to_have_count(2)
    assert mock.last("chat")["body"]["messages"] == [
        {"role": "user", "content": "one"},
        {"role": "assistant", "content": "Hello **world**"},
        {"role": "user", "content": "two"},
    ]


def open_system_prompt(page):
    page.click("summary:has-text('System prompt')")


def test_system_prompt_and_parameters_are_sent(chat, mock):
    open_system_prompt(chat)
    chat.fill("#chat-system-name", "Pirate bot")
    chat.fill("#chat-system-role", "You are a pirate.")
    chat.fill("#chat-system-tonality", "Gruff")
    chat.fill("#chat-system-task", "Answer briefly.")
    chat.click("text=Parameters")
    chat.locator("#chat-temperature").fill("0.5")
    chat.fill("#chat-max-tokens", "100")
    chat.fill("#chat-top-k", "40")
    chat.fill("#chat-seed", "7")
    chat.select_option("#chat-model", "acme/text-only")

    send(chat, "Ahoy")
    expect(assistant_bubbles(chat)).to_have_count(1)

    body = mock.last("chat")["body"]
    assert body["model"] == "acme/text-only"
    assert body["messages"][0] == {
        "role": "system",
        "content": "# Role\nYou are a pirate.\n\n# Tonality\nGruff\n\n# Task\nAnswer briefly.",
    }
    assert "Pirate bot" not in json.dumps(body), "Name is UI-only"
    assert body["temperature"] == 0.5
    assert (body["max_tokens"], body["top_k"], body["seed"]) == (100, 40, 7)


def test_partial_system_prompt(chat, mock):
    open_system_prompt(chat)
    chat.fill("#chat-system-task", "Only a task")
    send(chat, "x")
    expect(assistant_bubbles(chat)).to_have_count(1)
    assert mock.last("chat")["body"]["messages"][0]["content"] == "# Task\nOnly a task"


def test_slider_readout_updates(chat):
    chat.click("text=Parameters")
    chat.locator("#chat-top-p").fill("0.25")
    expect(chat.locator("#chat-top-p-val")).to_have_text("0.25")


def test_info_toggle(chat):
    chat.click("text=Parameters")
    icon = chat.locator(".info-icon").first
    info = chat.locator(".field-info").first
    expect(info).to_be_hidden()
    icon.click()
    expect(info).to_be_visible()
    expect(icon).to_have_attribute("aria-expanded", "true")
    icon.click()
    expect(info).to_be_hidden()


# ── Rendering safety ──────────────────────────────────────────────────────────

def test_assistant_html_is_sanitized(chat, mock):
    mock.on("chat", sse('<img src=x onerror="window.__xss=1"><script>window.__xss=2</script>safe'))
    send(chat, "x")
    expect(assistant_bubbles(chat).last).to_contain_text("safe")
    assert chat.evaluate("window.__xss") is None
    assert chat.locator(".message.assistant img[onerror]").count() == 0


def test_user_message_is_shown_as_text(chat):
    send(chat, "<b>not bold</b>")
    expect(chat.locator(".message.user .message-bubble")).to_have_text("<b>not bold</b>")


# ── Errors ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("status,text", [
    (401, "Invalid API key"),
    (402, "Insufficient credits"),
    (429, "Rate limit hit"),
    (400, "Model xyz does not exist"),
])
def test_http_errors_are_shown(chat, mock, status, text):
    mock.on("chat", error(status, "Model xyz does not exist"))
    send(chat, "x")
    expect(chat.locator(".message.error")).to_contain_text(text)
    expect(chat.locator("#typing-indicator")).to_have_count(0)
    expect(chat.locator("#btn-send")).to_be_enabled()


def test_error_inside_stream_is_shown(chat, mock):
    mock.on("chat", {"sse": [
        {"choices": [{"delta": {"content": "partial"}}]},
        {"error": {"code": 402, "message": "out of credits"}},
    ]})
    send(chat, "x")
    expect(chat.locator(".message.error")).to_contain_text("Insufficient credits")


def test_failed_message_is_not_added_to_history(chat, mock):
    mock.on("chat", error(500, "boom"))
    send(chat, "lost")
    expect(chat.locator(".message.error")).to_be_visible()
    mock.on("chat", sse("ok"))
    send(chat, "kept")
    expect(assistant_bubbles(chat)).to_have_count(1)
    assert mock.last("chat")["body"]["messages"] == [{"role": "user", "content": "kept"}]


# ── Chat history sidebar ──────────────────────────────────────────────────────

def test_chat_title_from_first_message(chat):
    send(chat, "A very long first message that should be truncated")
    expect(chat.locator(".chat-item.active .chat-item-title")).to_have_text("A very long first message that…")


def test_chats_persist_across_reload(chat):
    send(chat, "remember me")
    expect(assistant_bubbles(chat)).to_have_count(1)
    chat.reload()
    chat.click("#privacy-ok")
    expect(chat.locator(".chat-item-title")).to_have_text(["remember me"])
    expect(chat.locator(".message.user .message-bubble")).to_have_text("remember me")
    expect(assistant_bubbles(chat).last.locator("strong")).to_have_text("world")


def test_new_chat_switch_and_rename(chat, mock):
    send(chat, "first chat")
    expect(assistant_bubbles(chat)).to_have_count(1)

    chat.click("#btn-new-chat")
    expect(chat.locator(".empty-state")).to_be_visible()
    expect(chat.locator(".chat-item")).to_have_count(2)
    send(chat, "second chat")
    expect(assistant_bubbles(chat)).to_have_count(1)
    # New chat starts with fresh history.
    assert mock.last("chat")["body"]["messages"] == [{"role": "user", "content": "second chat"}]

    # Newest first.
    expect(chat.locator(".chat-item-title")).to_have_text(["second chat", "first chat"])

    chat.locator(".chat-item", has_text="first chat").click()
    expect(chat.locator(".message.user .message-bubble")).to_have_text("first chat")
    expect(chat.locator(".chat-item.active")).to_have_text("first chat")

    # Renaming in place via the edit button; Enter saves.
    first = chat.locator(".chat-item", has_text="first chat")
    first.hover()
    first.locator(".chat-item-edit").click()
    field = chat.locator(".chat-item-input")
    expect(field).to_be_focused()
    expect(field).to_have_value("first chat")
    field.fill("Renamed")
    field.press("Enter")
    expect(chat.locator(".chat-item-title")).to_have_text(["second chat", "Renamed"])
    # Renaming doesn't switch chats.
    expect(chat.locator(".chat-item.active")).to_have_text("Renamed")

    # Escape cancels; an empty name keeps the old one.
    second = chat.locator(".chat-item", has_text="second chat")
    second.hover()
    second.locator(".chat-item-edit").click()
    chat.locator(".chat-item-input").fill("discarded")
    chat.locator(".chat-item-input").press("Escape")
    expect(chat.locator(".chat-item-title")).to_have_text(["second chat", "Renamed"])
    expect(chat.locator(".message.user .message-bubble")).to_have_text("first chat")

    second.hover()
    second.locator(".chat-item-edit").click()
    chat.locator(".chat-item-input").fill("   ")
    chat.locator(".chat-item-input").press("Enter")
    expect(chat.locator(".chat-item-title")).to_have_text(["second chat", "Renamed"])

    # Renames persist across reload.
    chat.reload()
    chat.click("#privacy-ok")
    expect(chat.locator(".chat-item-title")).to_have_text(["second chat", "Renamed"])


def test_rename_from_heading(chat):
    expect(chat.locator("#chat-title")).to_have_text("New chat")
    send(chat, "hello there")
    expect(assistant_bubbles(chat)).to_have_count(1)
    expect(chat.locator("#chat-title")).to_have_text("hello there")

    chat.click("#btn-rename-chat")
    field = chat.locator(".chat-heading-input")
    expect(field).to_be_focused()
    expect(field).to_have_value("hello there")
    field.fill("My heading")
    field.press("Enter")
    expect(chat.locator("#chat-title")).to_have_text("My heading")
    expect(chat.locator(".chat-item-title")).to_have_text(["My heading"])

    chat.click("#btn-rename-chat")
    chat.locator(".chat-heading-input").fill("nope")
    chat.locator(".chat-heading-input").press("Escape")
    expect(chat.locator("#chat-title")).to_have_text("My heading")

    # Clicking the title itself also starts editing.
    chat.click("#chat-title")
    expect(chat.locator(".chat-heading-input")).to_be_focused()
    chat.locator(".chat-heading-input").fill("Via title")
    chat.locator(".chat-heading-input").press("Enter")
    expect(chat.locator("#chat-title")).to_have_text("Via title")

    # Renaming from the sidebar updates the heading; switching chats swaps it.
    item = chat.locator(".chat-item")
    item.hover()
    item.locator(".chat-item-edit").click()
    chat.locator(".chat-item-input").fill("From sidebar")
    chat.locator(".chat-item-input").press("Enter")
    expect(chat.locator("#chat-title")).to_have_text("From sidebar")
    chat.click("#btn-new-chat")
    expect(chat.locator("#chat-title")).to_have_text("New chat")


def test_new_conversation_button(chat):
    send(chat, "keep me")
    expect(assistant_bubbles(chat)).to_have_count(1)
    chat.click("#btn-new-conversation")
    expect(chat.locator(".message")).to_have_count(0)
    expect(chat.locator(".empty-state")).to_be_visible()
    expect(chat.locator(".chat-item")).to_have_count(2)
    expect(chat.locator(".chat-item.active")).to_have_text("New chat")
    expect(chat.locator("#btn-download")).to_be_disabled()


def test_reset_cancel_keeps_chats(chat):
    send(chat, "keep me")
    expect(assistant_bubbles(chat)).to_have_count(1)
    chat.click("#btn-reset")
    expect(chat.locator(".modal-overlay .modal-highlight")).to_be_visible()
    chat.click("#reset-cancel")
    expect(chat.locator(".modal-overlay")).to_have_count(0)
    expect(assistant_bubbles(chat)).to_have_count(1)


def test_reset_download_all_chats(chat):
    chat.click("#btn-reset")
    expect(chat.locator("#reset-download-all")).to_be_disabled()
    chat.click("#reset-cancel")
    send(chat, "first")
    expect(assistant_bubbles(chat)).to_have_count(1)
    chat.click("#btn-new-chat")
    send(chat, "second")
    expect(assistant_bubbles(chat)).to_have_count(1)
    chat.click("#btn-new-chat")  # empty chat is left out of the export
    chat.click("#btn-reset")
    with chat.expect_download() as dl:
        chat.click("#reset-download-all")
    assert dl.value.suggested_filename.startswith("all-chats-")
    text = open(dl.value.path()).read()
    parts = text.split("\n\n" + "-" * 20 + "\n\n")
    assert len(parts) == 2
    assert "Human: second" in parts[0]
    assert "Human: first" in parts[1]
    # The modal stays open so the chats can still be deleted afterwards.
    expect(chat.locator(".modal-overlay")).to_have_count(1)


def test_reset_deletes_all_chats(chat):
    send(chat, "first")
    expect(assistant_bubbles(chat)).to_have_count(1)
    chat.click("#btn-new-chat")
    send(chat, "second")
    expect(assistant_bubbles(chat)).to_have_count(1)
    expect(chat.locator(".chat-item")).to_have_count(2)
    chat.click("#btn-reset")
    chat.click("#reset-confirm")
    expect(chat.locator(".modal-overlay")).to_have_count(0)
    expect(chat.locator(".chat-item")).to_have_count(1)
    expect(chat.locator(".chat-item.active")).to_have_text("New chat")
    expect(chat.locator(".message")).to_have_count(0)
    chat.reload()
    expect(chat.locator(".chat-item")).to_have_count(1)


# ── Downloads ─────────────────────────────────────────────────────────────────

def test_download_disabled_for_empty_chat(chat):
    expect(chat.locator("#btn-download")).to_be_disabled()


def test_download_json(chat, tmp_path):
    open_system_prompt(chat)
    chat.fill("#chat-system-role", "Be nice.")
    send(chat, "Export me")
    expect(assistant_bubbles(chat)).to_have_count(1)
    # JSON export has no UI entry point; call the kept function directly.
    with chat.expect_download() as dl:
        chat.evaluate("downloadChatJson()")
    assert dl.value.suggested_filename == "export-me.json"
    data = json.loads(open(dl.value.path()).read())
    assert data["title"] == "Export me"
    assert data["model"] == "openai/gpt-4o"
    assert data["system_prompt"] == "# Role\nBe nice."
    assert data["messages"] == [
        {"role": "system", "content": "# Role\nBe nice."},
        {"role": "user", "content": "Export me"},
        {"role": "assistant", "content": "Hello **world**"},
    ]
    assert data["parameters"]["temperature"] == 1


def test_download_text(chat):
    send(chat, "Export text")
    expect(assistant_bubbles(chat)).to_have_count(1)
    with chat.expect_download() as dl:
        chat.click("#btn-download")
    assert dl.value.suggested_filename == "export-text.txt"
    text = open(dl.value.path()).read()
    assert "Human: Export text" in text
    assert "AI: Hello **world**" in text
    assert "Model: openai/gpt-4o" in text
    assert "System prompt: (none)" in text


# ── Settings export / import ──────────────────────────────────────────────────

def test_settings_export_import_roundtrip(chat, tmp_path):
    open_system_prompt(chat)
    chat.fill("#chat-system-name", "My Bot")
    chat.fill("#chat-system-role", "Role text")
    chat.fill("#chat-system-tonality", "Tone text")
    chat.fill("#chat-system-task", "Task text")
    chat.click("text=Parameters")
    chat.locator("#chat-temperature").fill("0.3")
    chat.fill("#chat-seed", "42")
    chat.select_option("#chat-model", "openai/gpt-4o-mini")

    with chat.expect_download() as dl:
        chat.click("#btn-export-settings")
    assert dl.value.suggested_filename == "my-bot.json"
    exported = json.loads(open(dl.value.path()).read())
    assert exported == {
        "name": "My Bot", "role": "Role text", "tonality": "Tone text", "task": "Task text",
        "model": "openai/gpt-4o-mini", "temperature": 0.3, "top_p": 1,
        "frequency_penalty": 0, "presence_penalty": 0,
        "max_tokens": None, "top_k": None, "seed": 42,
    }

    # Change everything, then import the file back.
    chat.reload()
    chat.click("#privacy-ok")
    expect(chat.locator("#chat-system-name")).to_have_value("")
    chat.set_input_files("#import-settings-file", dl.value.path())
    expect(chat.locator("#chat-system-name")).to_have_value("My Bot")
    expect(chat.locator("#chat-system-task")).to_have_value("Task text")
    expect(chat.locator("#chat-temperature")).to_have_value("0.3")
    expect(chat.locator("#chat-temperature-val")).to_have_text("0.30")
    expect(chat.locator("#chat-seed")).to_have_value("42")
    expect(chat.locator("#chat-model")).to_have_value("openai/gpt-4o-mini")


def test_import_unknown_model_adds_option(chat, tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"model": "custom/unlisted-model", "temperature": "bad"}))
    chat.set_input_files("#import-settings-file", str(f))
    expect(chat.locator("#chat-model")).to_have_value("custom/unlisted-model")
    # Invalid numbers fall back to defaults.
    expect(chat.locator("#chat-temperature-val")).to_have_text("1.00")


def test_import_invalid_json_alerts(chat, tmp_path):
    f = tmp_path / "bad.json"
    f.write_text("{not json")
    messages = []
    chat.on("dialog", lambda d: (messages.append(d.message), d.dismiss()))
    chat.set_input_files("#import-settings-file", str(f))
    chat.wait_for_timeout(300)
    assert messages and "settings" in messages[0].lower()
