"""Browser test. Run only with a fresh, disposable local account database and owner code."""

import os
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

if (
    not os.environ.get("WADJET_TEST_DSN")
    or os.environ.get("WADJET_DATABASE_URL") != os.environ["WADJET_TEST_DSN"]
    or urlparse(os.environ["WADJET_TEST_DSN"]).hostname not in ("127.0.0.1", "localhost")
    or os.getenv("WADJET_OUTBOUND") == "1"
    or os.getenv("TWILIO_PUBLIC_ORIGIN") != "http://127.0.0.1:8181"
):
    raise SystemExit("Start a disposable local workspace with outbound calling off.")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    for width, height in [(1366, 850), (390, 844), (320, 640)]:
        page = b.new_page(viewport={"width": width, "height": height})
        page.set_default_timeout(4500)
        errors = []
        page.on("pageerror", lambda exc: errors.append(exc))
        page.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith("http://127.0.0.1:8181/")
                else route.abort()
            ),
        )
        page.goto("http://127.0.0.1:8181/")

        def click(t):
            page.get_by_role("button", name=t, exact=True).last.click()

        def field(t, val):
            page.get_by_label(t, exact=True).fill(val)

        page.get_by_text("Hi, I’m Mira.", exact=False).wait_for()
        click("Create account")
        field("Username", "user" + str(width))
        field("Password", "fictional-local-test-only")
        click("Create account")
        page.get_by_text("Set reminder", exact=True).wait_for()
        field("Message Mira", "remind me tomorrow at 2 pm")
        click("Send message")
        assert page.get_by_label("Date and time").input_value().endswith("T14:00")
        field("Date and time", "2030-12-25T16:05")
        click("Save reminder")
        page.locator(".slot").wait_for()
        click("Call me now")
        page.get_by_text("Phone verification", exact=True).wait_for()
        page.get_by_role("button", name="Open settings").press("Enter")
        expect(page.locator("#title")).to_have_text("Settings")
        expect(page.locator("#title")).to_be_focused(timeout=4500)
        page.keyboard.press("Tab")
        expect(page.locator("#close")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.get_by_label("Your phone number")).to_be_focused()
        page.keyboard.press("Escape")
        expect(page.locator("#call")).to_be_focused()
        click("Settings")
        field("Your phone number", "+14155550" + str(width).zfill(4))
        click("Save phone number")
        page.get_by_text("Number saved.").wait_for()
        page.get_by_text("Hey Call-E · Connect").click()
        field("Personal Hey Call-E API key", "synthetic-local-key-only-0000")
        click("Save encrypted key")
        page.get_by_text("Hey Call-E · ••••0000").wait_for()
        if width == 1366:
            page.get_by_text("Owner setup").click()
            field("One-time owner code", os.environ["WADJET_ADMIN_SETUP"])
            click("Claim administrator access")
            page.get_by_text("Owner setup").wait_for(state="hidden")
        click("Close")
        if width == 1366:
            click("Admin")
            page.locator("summary").first.click()
            page.get_by_label("Premium approved").check()
            field("Calls left", "6")
            field("Seconds per call", "30")
            page.get_by_label("Manual payment recorded").check()
            field("Receipt reference (no card details)", "test-1")
            click("Save access")
            page.get_by_text("user1366 · premium", exact=True).wait_for()
            click("Close")
        click("Dashboard")
        page.get_by_text("Your dashboard", exact=True).wait_for()
        page.get_by_text("Security · 1 active session", exact=True).click()
        click("Sign out other sessions")
        with page.expect_download() as item:
            click("Download activity report")
        data = item.value.path().read_text()
        assert "Wadjet Tech" in data and "synthetic-local" not in data and "2030" in data
        click("Close")
        click("Sign out")
        click("Sign in")
        field("Username", "user" + str(width))
        field("Password", "fictional-local-test-only")
        click("Sign in")
        page.locator(".slot").wait_for()
        print(width, "persisted", page.locator(".slot").inner_text())
        assert not errors, errors
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.close()
    b.close()
