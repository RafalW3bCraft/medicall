"""Run with Playwright against eval.role_server only. Use the same temporary setup token."""

import os
import re
import secrets
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

URL = "http://127.0.0.1:8181/"
setup = os.environ["WADJET_TEST_SETUP"]
assert len(setup) >= 32
password = secrets.token_urlsafe(22)
errors = []


class Workspace:
    def __init__(self, browser, width=390):
        self.page = browser.new_context(
            viewport={"width": width, "height": 844},
            timezone_id="Asia/Kolkata",
            reduced_motion="reduce",
        ).new_page()
        self.page.on("pageerror", lambda exc: errors.append(exc))
        self.page.on("dialog", lambda prompt: prompt.accept())
        self.page.set_default_timeout(6000)
        self.page.route(
            "**/*", lambda r: r.continue_() if r.request.url.startswith(URL) else r.abort()
        )
        if self.page.request.get(URL + "isolated-check").status != 204:
            raise SystemExit("Missing isolated test fixture")
        self.page.goto(URL)
        self.idle()

    def idle(self):
        self.page.locator("body:not(.working)").wait_for()

    def click(self, label):
        self.page.get_by_role("button", name=label, exact=True).filter(visible=True).last.click()
        self.idle()

    def field(self, label, value):
        self.page.get_by_label(label, exact=True).filter(visible=True).fill(value)

    def expand(self, label):
        self.page.locator("summary").filter(has_text=label).first.click()

    def check(self, label):
        self.page.get_by_label(label, exact=True).filter(visible=True).check()

    def verify(self, text):
        assert text in self.page.locator("body").inner_text(), text

    def authenticate(self, name, create=False, pw=password):
        self.click("Register" if create else "Sign in")
        self.field("Username", name)
        self.field("Password", pw)
        self.click("Create account" if create else "Sign in")

    def edit_member(self):
        self.field("Find a user", "member")
        self.expand("member ·")


with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
    owner = Workspace(browser, 1280)
    owner.authenticate("owner", True)
    owner.click("Settings")
    owner.expand("Owner setup")
    owner.field("One-time owner code", setup)
    owner.click("Claim administrator access")
    owner.click("Close")
    member = Workspace(browser)
    member.authenticate("member", True)
    assert not member.page.locator("#admin").is_visible()
    member.field("Message Mira", "hi")
    member.click("Send message")
    member.verify("Hi! What can I help with?")
    member.field("Message Mira", "call me and say bring the blue folder")
    member.click("Send message")
    member.verify("Add your own number")
    member.click("Cancel")
    member.click("Voice message")
    member.field("Recipient · leave blank to call me", "555")
    member.field("What should I say?", "Bring the folder")
    member.click("Review message")
    member.verify("Include + and the country code")
    member.field("Recipient · leave blank to call me", "+1 415 555 0199")
    member.click("Review message")
    member.verify("Recipient +14155550199")
    member.click("Cancel")
    member.click("Settings")
    member.expand("Calling preferences")
    member.page.get_by_label("Preferred provider").select_option("calle")
    member.click("Save preference")
    member.expand("Calling preferences")
    expect(member.page.get_by_label("Preferred provider")).to_have_value("calle")
    member.click("Close")
    member.click("Set reminder")
    member.field("Date and time", "2030-04-20T14:30")
    member.click("Save reminder")
    member.click("Change time")
    member.field("Date and time", "2030-04-20T15:30")
    member.click("Save reminder")
    expect(member.page.locator(".slot")).to_have_count(1)
    member.verify("3:30 PM")
    member.field("Message Mira", "How many calls do I have left?")
    member.click("Send message")
    member.verify("3 platform calls left")
    member.click("Dashboard")
    member.expand("Email notifications")
    member.field("Email address", "qa@example.invalid")
    member.click("Email me a verification code")
    member.field("Verification code", "wrong")
    member.click("Verify email")
    member.verify("Invalid code")
    member.field("Verification code", Path(os.environ["WADJET_TEST_MAILBOX"]).read_text())
    member.click("Verify email")
    member.click("Enable email updates")
    member.expand("Email notifications")
    member.click("Disable email updates")
    member.expand("Email notifications")
    member.click("Remove email")
    member.click("Phone and billing")
    member.field("Your phone number", "+14155550100")
    member.click("Save phone number")
    member.click("Remove phone number")
    member.click("Confirm removal")
    member.verify("Phone removed.")
    member.field("Your phone number", "+14155550100")
    member.click("Save phone number")
    member.expand("Hey Call-E")
    member.field("Personal Hey Call-E API key", secrets.token_hex(16) + "1234")
    member.click("Save encrypted key")
    member.expand("Hey Call-E")
    member.field("Personal Hey Call-E API key", secrets.token_hex(16) + "4321")
    member.click("Replace key")
    member.verify("••••4321")
    member.expand("Premium access")
    member.click("Request Premium")
    member.click("Close")
    print("PASS registration, India clock, edit, email lifecycle, key rotation, premium request")
    owner.click("Admin")
    owner.edit_member()
    owner.check("I verified ownership of +14155550100")
    owner.check("Premium approved")
    owner.field("Calls left", "5")
    owner.field("Seconds per call", "10")
    owner.check("Manual payment recorded")
    owner.field("Receipt reference (no card details)", "test-only")
    owner.click("Save access")
    owner.verify("member · premium")
    for refusal in (
        "Please don't call me",
        "Do not call me tomorrow at 2 pm",
        "No calls today at 3 pm",
        "Don't ring my phone number",
    ):
        member.field("Message Mira", refusal)
        member.click("Send message")
        expect(member.page.locator("#panel")).not_to_be_visible(timeout=1000)
        expect(member.page.locator("#log > *").last).to_contain_text("No call was placed")
        member.verify("3:30 PM")
    member.click("Dashboard")
    member.page.locator("summary").filter(has_text=re.compile(r"^Notifications ·")).click()
    member.verify("Your reminder was saved.")
    member.click("Close")
    member.field("Message Mira", "Call +14155550199 and say Bring the folder")
    member.click("Send message")
    member.verify("Ask the recipient to allow one call")
    member.click("Cancel")
    member.field("Message Mira", "Call me and say Bring the folder")
    member.click("Send message")
    member.verify("Preferred · CALL-E")
    member.verify("Allow the other provider")
    member.click("Cancel")
    print("PASS chat, message review, recipient permission, provider choice and cancellation")
    member.click("Call me now")
    member.click("Call using my CALL-E key")
    member.verify("Confirm you own")
    member.click("Use one platform call")
    member.verify("Confirm you own")
    member.click("Cancel")
    member.click("Activity")
    member.verify("No calls yet")
    member.click("Close")
    member.click("Call me now")
    member.check("I own this number and agree to an automated call now.")
    member.click("Use one platform call")
    member.click("Activity")
    member.click("Check status")
    member.verify("Twilio · completed")
    member.click("Close")
    member.click("Dashboard")
    member.verify("4 platform calls left")
    member.click("Close")
    print("PASS approval, mock payment, cancel, consent, simulated call, refresh and debit")
    owner.click("Close")
    owner.click("Admin")
    owner.edit_member()
    owner.click("Revoke stored key")
    owner.edit_member()
    owner.check("Suspend outbound calls")
    owner.field("Calls left", "2")
    owner.field("Seconds per call", "8")
    owner.click("Save access")
    member.click("Call me now")
    member.verify("Calling suspended")
    member.click("Close")
    owner.edit_member()
    owner.click("End active sessions")
    member.click("Dashboard")
    member.verify("Sign in to continue")
    member.authenticate("member")
    owner.edit_member()
    owner.click("Lock account")
    member.click("Settings")
    member.authenticate("member")
    member.verify("Check your username and password")
    member.click("Close")
    owner.edit_member()
    owner.click("Unlock account")
    member.authenticate("member")
    member.click("Dashboard")
    member.verify("2 platform calls left")
    member.expand("Security")
    member.field("Current password", password)
    new = secrets.token_urlsafe(26)
    member.field("New password", new)
    member.click("Change password and sign out")
    member.click("Close")
    member.authenticate("member", pw=new)
    tab = member.page.context.new_page()
    tab.goto(URL)
    tab.get_by_role("button", name="Dashboard").click()
    tab.get_by_text("Your dashboard", exact=True).wait_for()
    member.click("Sign out")
    expect(tab.locator("#panel")).not_to_be_visible()
    expect(tab.locator("#log")).not_to_contain_text("member")
    owner.expand("Recent admin changes")
    owner.verify("unlock")
    owner.click("Close")
    owner.click("Sign out")
    assert not errors, errors
    print("PASS revocation, suspension, limits, end sessions, lock/unlock, password, tab isolation")
    browser.close()
