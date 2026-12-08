"""credits.html calls https://openrouter.ai/api/v1/key directly from the browser,
so these tests intercept that request with Playwright routing."""

import json

from playwright.sync_api import expect

from conftest import TEST_KEY

KEY_URL = "https://openrouter.ai/api/v1/key"


def test_credits_without_key(open_page):
    page = open_page("credits.html", dismiss=False)
    expect(page.locator("#content")).to_contain_text("key")
    expect(page.locator("#content a")).to_have_attribute("href", "key.html")


def test_credits_shows_key_details(page, app_url):
    seen = {}

    def handle(route):
        seen["auth"] = route.request.headers.get("authorization")
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": {
            "label": "Course key", "limit": 10, "limit_remaining": 7.5, "limit_reset": "monthly",
            "usage": 2.5, "usage_daily": 0.1, "usage_weekly": 0.5, "usage_monthly": 2.5,
            "byok_usage": 0, "is_free_tier": False, "include_byok_in_limit": True,
        }}))

    page.route(KEY_URL, handle)
    page.goto(f"{app_url}credits.html?key={TEST_KEY}")
    content = page.locator("#content")
    expect(content).to_contain_text("Course key")
    expect(content).to_contain_text("$7.5000")
    expect(content).to_contain_text("$10.0000")
    expect(content).to_contain_text("monthly")
    assert seen["auth"] == f"Bearer {TEST_KEY}"


def test_credits_unlimited_key(page, app_url):
    page.route(KEY_URL, lambda r: r.fulfill(status=200, content_type="application/json",
                                            body=json.dumps({"data": {"label": "x", "limit": None}})))
    page.goto(f"{app_url}credits.html?key={TEST_KEY}")
    expect(page.locator("#content")).to_contain_text("Unlimited")


def test_credits_error_is_escaped(page, app_url):
    page.route(KEY_URL, lambda r: r.fulfill(
        status=401, content_type="application/json",
        body=json.dumps({"error": {"message": '<img src=x onerror="window.__xss=1">bad key'}})))
    page.goto(f"{app_url}credits.html?key={TEST_KEY}")
    expect(page.locator("#content .error")).to_contain_text("bad key")
    expect(page.locator("#content .error")).to_contain_text("<img")
    assert page.evaluate("window.__xss") is None


def test_credits_label_is_escaped(page, app_url):
    page.route(KEY_URL, lambda r: r.fulfill(status=200, content_type="application/json",
                                            body=json.dumps({"data": {"label": "<b>bold</b>"}})))
    page.goto(f"{app_url}credits.html?key={TEST_KEY}")
    expect(page.locator("#content")).to_contain_text("<b>bold</b>")
