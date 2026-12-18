"""Offline Chromium regression test. Run against a local public listener with web AI off."""

import os

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8181"
FAKE_SPEECH = """
window.SpeechRecognition = class {
    start() { window.listeningForTest = this; }
    abort() { window.listeningForTest = null; }
};
window.SpeechSynthesisUtterance = class { constructor(text) { this.text=text; } };
Object.defineProperty(window, 'speechSynthesis', {value: {
    speak(u) { setTimeout(()=>u.onend(),5); }, cancel() {}
}});
"""


def check():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH"))
        for width, height in [(1366, 850), (820, 730), (390, 844), (320, 640)]:
            errors, posts = [], []
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_default_timeout(4000)
            page.on("pageerror", lambda e: errors.append(e))
            page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
            page.add_init_script(FAKE_SPEECH)
            page.goto(URL)

            def click(title, page=page):
                page.get_by_role("button", name=title, exact=True).click()

            def send(text, page=page):
                page.locator("#message").fill(text)
                page.locator("#message").press("Enter")

            def outcome(text, page=page):
                assert text in page.locator("#log").inner_text()
                assert page.evaluate("document.body.scrollWidth <= innerWidth")

            click("How it works")
            click("Got it")
            click("Settings")
            page.locator("#speed").select_option("1.25")
            page.locator("#motion").check()
            click("Done")
            click("Call by phone")
            assert page.locator("#offline").is_visible()
            click("Back to chat")
            click("No thanks")
            outcome("stopped")
            click("New check-in")
            send("maybe")
            outcome("didn’t catch")
            send("yes")
            send("I can't make Monday")
            send("Wednesday works")
            send("No changes")
            outcome("Rescheduled")
            click("New check-in")
            send("yes")
            send("reschedule")
            send("Wednesday works")
            send("Actually, keep Monday.")
            outcome("Nothing has been changed")
            click("Confirm Monday")
            click("No changes")
            outcome("Confirmed")
            assert "moved to Wednesday" not in page.locator("#log").inner_text()
            click("New check-in")
            click("Yes, let’s start")
            click("Confirm Monday")
            click("No changes")
            outcome("Confirmed")
            click("New check-in")
            click("Yes, let’s start")
            click("Reschedule")
            click("Another time")
            outcome("reception")
            click("New check-in")
            click("Yes, let’s start")
            click("Leave a note")
            send("<b>My arm hurts</b>")
            outcome("nurse")
            assert page.locator(".bubble b").count() == 0
            click("Start over")
            click("Clear and restart")
            assert "hurts" not in page.locator("#log").inner_text()
            click("Start voice chat")
            click("Continue to microphone")
            for phrase in ("yes", "confirm", "no changes"):
                page.get_by_text("Listening…", exact=True).wait_for()
                page.evaluate(
                    "s=>window.listeningForTest.onresult({results:[[{transcript:s}]]})", phrase
                )
            outcome("Confirmed")
            click("New check-in")
            click("Dictate a message")
            click("Continue to microphone")
            page.evaluate("window.listeningForTest.onresult({results:[[{transcript:'yes'}]]})")
            assert page.locator("#message").input_value() == "yes"
            click("Send message")
            send("stop")
            outcome("cleared")
            assert not errors, errors
            assert not posts, posts
            print(f"PASS {width}x{height} guided, consent, appointments, notes, mocked speech")
            page.close()
        browser.close()


if __name__ == "__main__":
    check()
