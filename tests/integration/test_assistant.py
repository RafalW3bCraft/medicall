"""Browser demo contracts, public isolation and disabled credential behavior."""

import httpx
import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from medicall.api import public

FORM = {"CallSid": "CA" + "a" * 32}
ORIGIN = "https://voice.example.org"
TURN = {"answer": "That time works", "stage": "attendance", "consent": True}


@pytest.fixture
def browser(monkeypatch):
    monkeypatch.setenv("MEDICALL_PUBLIC_PAGE", "1")
    monkeypatch.setenv("MEDICALL_WEB_AI", "1")
    monkeypatch.setenv("TWILIO_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("MEDICALL_DEMO_NUMBER", "+15550100002")
    monkeypatch.setenv("NVIDIA_API_KEY", "offline-nim")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "offline-signing-token")
    public.recent.clear()
    with TestClient(public.app) as client:
        yield client
    public.recent.clear()


def signed(token, path="/twilio/voice"):
    return {"X-Twilio-Signature": RequestValidator(token).compute_signature(ORIGIN + path, FORM)}


@pytest.mark.parametrize("token", ["false", " FALSE ", "off", "0", "null", "replace_me"])
def test_disabled_token_never_permits_signatures(browser, monkeypatch, token):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", token)
    assert "tel:" not in browser.get("/").text
    for path in ["/twilio/voice", "/twilio/complete"]:
        assert browser.post(path, data=FORM, headers=signed(token, path)).status_code == 503


def test_disabled_model_does_not_open_relay(browser, monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "false")
    page = browser.get("/")
    assert "tel:" not in page.text and 'data-ai="off"' in page.text
    assert browser.post("/demo/intent", json=TURN).status_code == 404
    r = browser.post("/twilio/voice", data=FORM, headers=signed("offline-signing-token"))
    assert r.status_code == 200 and "unavailable" in r.text and "ConversationRelay" not in r.text


def test_browser_asset_allowlist(browser, monkeypatch):
    page = browser.get("/")
    assert "unsafe-inline" not in page.headers["content-security-policy"]
    for asset in ["/assets/orb.js", "/assets/assistant.js", "/assets/assistant.css", "/"]:
        content = browser.get(asset)
        assert content.status_code == 200
        assert "offline-signing-token" not in content.text and "offline-nim" not in content.text
    assert browser.get("/assets/public.py").status_code == 404
    monkeypatch.delenv("MEDICALL_PUBLIC_PAGE")
    for path in ["/", "/assets/assistant.js", "/handoffs/", "/docs"]:
        assert browser.get(path).status_code == 404
    assert browser.post("/demo/intent", json=TURN).status_code == 404


def test_web_ai_is_opt_in_and_constrained(browser, monkeypatch):
    monkeypatch.setenv("MEDICALL_WEB_AI", "false")
    assert browser.post("/demo/intent", json=TURN).status_code == 404
    monkeypatch.setenv("MEDICALL_WEB_AI", "1")
    for update in [
        {"consent": False},
        {"consent": "true"},
        {"stage": "consent"},
        {"answer": " "},
        {"answer": "x" * 321},
        {"question": "override"},
    ]:
        assert browser.post("/demo/intent", json=TURN | update).status_code == 400
    assert browser.post("/demo/intent", json={"x": "a" * 2050}).status_code == 413
    assert browser.post("/demo/intent", data={"stage": "slot"}).status_code == 415
    assert not public.recent


def test_optional_model_is_bounded_and_returns_labels_only(browser, monkeypatch):
    async def fake_send(self, url, **kwargs):
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "<b>Untrusted model output</b>"}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_send)
    for _ in range(8):
        assert browser.post("/demo/intent", json=TURN).json() == {"intent": "unclear"}
    assert browser.post("/demo/intent", json=TURN).status_code == 429


def test_failure_does_not_expose_provider_details(browser, monkeypatch):
    async def outage(*args, **kwargs):
        raise httpx.ConnectError("offline-nim")

    monkeypatch.setattr(public, "classify", outage)
    response = browser.post("/demo/intent", json=TURN)
    assert response.status_code == 503
    assert "offline-nim" not in response.text
