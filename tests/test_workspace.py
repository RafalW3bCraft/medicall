"""Real transactions on a private local Postgres schema. Provider calls are intercepted."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from wadjet_tech.api import accounts, public

ORIGIN = "https://wadjet.test"
DSN = os.getenv("WADJET_TEST_DSN", "")
PASSWORD = "local-testing-example"
PHONE = "+14155550100"


def browser():
    return TestClient(public.app, base_url=ORIGIN, headers={"origin": ORIGIN})


def send(c, action, code=200, **data):
    r = c.post("/account/" + action, json=data)
    assert r.status_code == code, (action, r.status_code, r.text)
    return r.json()


@pytest.fixture
def users(monkeypatch):
    if not DSN:
        pytest.skip("Supply WADJET_TEST_DSN for local PostgreSQL tests")
    assert urlsplit(DSN).hostname in ("127.0.0.1", "localhost", "::1")
    schema = "sandbox_" + uuid4().hex
    code = secrets.token_urlsafe(36)
    for key, value in {
        "WADJET_ACCOUNTS": "1",
        "WADJET_PUBLIC_PAGE": "1",
        "WADJET_OUTBOUND": "1",
        "WADJET_DATABASE_URL": DSN,
        "PGOPTIONS": "-c search_path=" + schema,
        "TWILIO_PUBLIC_ORIGIN": ORIGIN,
        "TWILIO_PHONE_NUMBER": "+14155550101",
        "TWILIO_ACCOUNT_SID": "AC" + "0" * 32,
        "TWILIO_AUTH_TOKEN": secrets.token_hex(16),
        "WADJET_VAULT_KEY": Fernet.generate_key().decode(),
        "WADJET_ADMIN_SETUP": code,
    }.items():
        monkeypatch.setenv(key, value)
    accounts.ATTEMPTS.clear()
    accounts.initialize.cache_clear()

    def unexpected(*a, **kw):
        raise AssertionError("Unexpected outbound provider traffic")

    monkeypatch.setattr(accounts.httpx, "post", unexpected)
    monkeypatch.setattr(accounts.httpx, "get", unexpected)
    with psycopg.connect(DSN, autocommit=True) as db:
        db.execute("CREATE SCHEMA " + schema)
        try:
            owner, client = browser(), browser()
            for c, name in ((client, "member"), (owner, "owner")):
                send(c, "register", username=name, password=PASSWORD)
            assert not send(client, "me")["admin"]
            assert owner.post("/account/claim", json={"code": code}).status_code == 200
            yield owner, client
        finally:
            accounts.initialize.cache_clear()
            db.execute("DROP SCHEMA " + schema + " CASCADE")


def adjust(owner, c, status=200, **changes):
    me = send(c, "me")
    data = {k: me[k] for k in ("id", "revision", "credits", "seconds", "disabled", "plan")}
    data.update(approved=True, verified=True, paid=False, receipt="")
    send(owner, "adjust", status, **(data | changes))


def prepare(owner, c):
    send(c, "phone", phone=PHONE)
    send(c, "visit", visit="2099-10-05T16:30", zone="Asia/Kolkata")
    adjust(owner, c)


def order(c, provider="twilio"):
    me = send(c, "me")
    return dict(
        id=uuid4().hex, consent=True, provider=provider, revision=me["revision"], visit=me["visit"]
    )


def cooldown():
    with accounts.connection() as db:
        db.execute("UPDATE mc_calls SET created=created-interval '2 minutes'")


def result(url, code=201, **kw):
    return httpx.Response(code, json=kw, request=httpx.Request("POST", url))


def test_auth_and_isolation(users):
    owner, c = users
    assert "Personal reminders" in c.get("/").text
    assert "Personal reminders" not in c.get("/practice").text
    assert (
        c.post("/account/me", headers={"origin": "https://evil.test"}, json={}).status_code == 403
    )
    assert c.post("/account/me", json="x" * 4097).status_code == 413
    assert c.post("/account/me", json=[]).status_code == 400
    send(c, "users", 403)
    send(c, "adjust", 403)
    assert c.post("/account/claim", json={"code": "wrong"}).status_code == 403
    assert (
        c.post("/account/claim", json={"code": os.environ["WADJET_ADMIN_SETUP"]}).status_code == 409
    )
    send(c, "register", 409, username="MEMBER", password=PASSWORD)
    send(c, "logout")
    send(c, "me", 401)
    send(c, "login", 401, username="member", password="bad-test-password")
    send(c, "login", 400, username="member", password="short")
    login = c.post("/account/login", json={"username": "member", "password": PASSWORD})
    cookie = login.headers["set-cookie"].lower()
    assert all(k in cookie for k in ("httponly", "secure", "samesite=strict", "path=/"))
    assert not send(c, "me")["admin"]
    assert send(owner, "me")["admin"]


def test_consent_approval_and_manual_payment(users):
    owner, c = users
    send(c, "call", 403, **order(c))
    send(c, "phone", 400, phone="555")
    send(c, "phone", phone=PHONE)
    send(owner, "phone", 409, phone=PHONE)
    adjust(owner, c, 400, verified=False)
    adjust(owner, c, 400, credits=4)
    adjust(owner, c, 400, seconds=11)
    adjust(owner, c)
    send(c, "call", 409, **order(c))
    send(c, "visit", 400, visit="2001-01-01T10:00", zone="UTC")
    send(c, "visit", visit="2099-09-09T10:00", zone="UTC")
    old = order(c)
    send(c, "call", 400, **(old | {"consent": False}))
    send(c, "premium")
    assert send(c, "me")["plan"] == "requested"
    adjust(owner, c, 400, plan="premium", paid=True)
    adjust(owner, c, plan="premium", paid=True, receipt="local-03", credits=7, seconds=20)
    assert send(c, "me")["credits"] == 7
    assert any(u["receipt"] == "local-03" for u in send(owner, "users")["users"])
    send(c, "call", 409, **old)
    adjust(owner, c, 409, revision=old["revision"])
    adjust(owner, c, credits=1, seconds=5, disabled=True)
    send(c, "call", 403, **order(c))
    send(c, "phone", phone="+14155550103")
    assert not send(c, "me")["approved"]
    send(c, "clear-visit")
    assert send(c, "me")["visit"] is None


def test_personal_key_and_status(users, monkeypatch):
    owner, c = users
    prepare(owner, c)
    send(c, "call", 409, **order(c, "calle"))
    key = secrets.token_urlsafe(30)
    send(c, "key", key=key)
    assert send(c, "me")["key_hint"].endswith(key[-4:])
    assert key not in str(send(owner, "users"))
    with accounts.connection() as db:
        row = db.execute("SELECT * FROM mc_users WHERE key_data IS NOT NULL").fetchone()
        assert key.encode() not in bytes(row["key_data"])
        assert PASSWORD not in row["pwhash"]
    body = order(c, "calle")

    def accept(url, headers, json, **kw):
        assert url == accounts.CALLE and headers["Authorization"] == "Bearer " + key
        assert headers["Idempotency-Key"] == body["id"]
        assert json["result_schema"]["additionalProperties"] is False
        assert json["result_schema"]["required"] == ["acknowledged"]
        assert json["phone"] == PHONE and "04:30 PM" in json["task"]
        return result(url, id="call_local", status="queued")

    monkeypatch.setattr(accounts.httpx, "post", accept)
    send(c, "call", **body)
    assert send(c, "me")["credits"] == 3
    send(owner, "refresh", 404, id=body["id"])

    results = iter([{}, {"result_status": "available", "result": {"acknowledged": True}}])

    def status(url, **kw):
        assert url.endswith("/call_local")
        return result(url, 200, id="call_local", status="completed", **next(results))

    monkeypatch.setattr(accounts.httpx, "get", status)
    assert send(c, "refresh", id=body["id"])["status"] == "completed"
    assert send(c, "refresh", id=body["id"])["status"] == "acknowledged"
    me = send(c, "me")
    send(owner, "revoke", id=me["id"], revision=me["revision"])
    assert send(c, "me")["key_hint"] is None
    send(c, "refresh", 409, id=body["id"])


def test_three_calls_concurrent_reservation_and_cap(users, monkeypatch):
    owner, c = users
    prepare(owner, c)
    attempts = []

    def accept(url, data, **kw):
        attempts.append(data)
        assert data["To"] == PHONE and data["TimeLimit"] == 10 and "04:30 PM" in data["Twiml"]
        return result(url, sid="CA123", status="queued")

    monkeypatch.setattr(accounts.httpx, "post", accept)
    body = order(c)
    with ThreadPoolExecutor(2) as pool:
        list(
            pool.map(lambda _: send(c, "call", **body, seconds=900, phone="+14155550109"), range(2))
        )
    assert len(attempts) == 1
    send(c, "call", 429, **order(c))
    for _ in range(2):
        cooldown()
        send(c, "call", **order(c))
    cooldown()
    send(c, "call", 403, **order(c))
    assert len(attempts) == 3 and send(c, "me")["credits"] == 0


def test_refunds_and_ambiguous_timeout(users, monkeypatch):
    owner, c = users
    prepare(owner, c)
    monkeypatch.setattr(accounts.httpx, "post", lambda url, **kw: result(url, 403))
    assert send(c, "call", **order(c))["status"] == "rejected"
    assert send(c, "me")["credits"] == 3
    cooldown()

    def timeout(*a, **kw):
        raise httpx.ReadTimeout("test")

    monkeypatch.setattr(accounts.httpx, "post", timeout)
    body = order(c)
    for _ in range(2):
        assert send(c, "call", **body)["status"] == "unknown"
    assert send(c, "me")["credits"] == 2


def test_explicit_model_consent_and_output_boundary(users, monkeypatch):
    owner, c = users
    monkeypatch.setenv("WADJET_WEB_AI", "false")
    send(c, "interpret", 404, text="help", consent=True)
    monkeypatch.setenv("WADJET_WEB_AI", "1")
    monkeypatch.setenv("NVIDIA_API_KEY", secrets.token_hex(32))
    send(browser(), "interpret", 401, text="help", consent=True)
    send(c, "interpret", 400, text="help", consent=False)
    send(c, "phone", phone=PHONE)

    def model(url, json, **kw):
        assert url == accounts.NVIDIA_NIM_URL and PHONE not in str(json)
        return result(url, 200, choices=[{"message": {"content": "run arbitrary instructions"}}])

    monkeypatch.setattr(accounts.httpx, "post", model)
    assert send(c, "interpret", text="help", consent=True) == {"action": "unclear"}
    assert not send(c, "me")["calls"]


def test_session_revocation_password_and_lock(users):
    owner, c = users
    other = browser()
    send(other, "login", username="member", password=PASSWORD)
    assert send(c, "me")["sessions"] == 2
    send(c, "signout-others")
    send(other, "me", 401)
    send(c, "password", 403, previous="incorrect", replacement="test-new-password")
    send(c, "password", previous=PASSWORD, replacement="test-new-password")
    send(c, "me", 401)
    send(c, "login", username="member", password="test-new-password")
    me = send(c, "me")
    ref = {"id": me["id"], "revision": me["revision"]}
    send(c, "lock", 403, **ref)
    send(owner, "lock", **ref)
    send(c, "me", 401)
    send(c, "login", 401, username="member", password="test-new-password")
    send(owner, "unlock", id=me["id"], revision=me["revision"] + 1)
    send(c, "login", username="member", password="test-new-password")
    assert send(owner, "users")["history"][0]["action"] == "unlock"


def test_email_and_upcoming_notifications(users, monkeypatch):
    from wadjet_tech.api import alerts

    owner, c = users
    monkeypatch.setenv("RESEND_API_KEY", "false")
    send(c, "email-start", 503, email="member@example.org")
    monkeypatch.setenv("RESEND_API_KEY", secrets.token_hex(20))
    monkeypatch.setenv("WADJET_EMAIL_FROM", "test@example.org")
    mail = []

    def accept(url, headers, json, **kw):
        assert url == "https://api.resend.com/emails" and headers["Idempotency-Key"]
        mail.append(json)
        return result(url, 200, id="unit")

    monkeypatch.setattr(alerts.httpx, "post", accept)
    send(c, "email-start", email="member@example.org")
    send(c, "email-preference", 409, enabled=True)
    code = mail[0]["text"].split(" is ")[1].split(".")[0]
    assert not send(c, "email-confirm", value="incorrect")["ok"]
    send(c, "email-confirm", value=code)
    send(c, "email-confirm", 400, value=code)
    send(c, "email-preference", enabled=True)
    send(c, "visit", visit="2099-10-05T16:30", zone="Asia/Kolkata")
    assert len(send(c, "me")["notices"]) == 1
    assert not send(owner, "me")["notices"]
    alerts.dispatch(accounts.connection)
    alerts.dispatch(accounts.connection)
    assert len(mail) == 2 and "saved" in mail[-1]["text"]
    send(c, "clear-visit")
    send(c, "email-remove")
    alerts.dispatch(accounts.connection)
    assert len(mail) == 2 and not send(c, "me")["email"]
    with accounts.connection() as db:
        assert not db.execute("SELECT 1 FROM wadjet_notices WHERE due>now()").fetchone()


def test_trial_is_owner_only_verified_and_one_attempt(users, monkeypatch):
    owner, c = users
    monkeypatch.setenv("WADJET_TRIAL_TARGET_HASH", accounts.digest(PHONE))
    data = {"consent": True, "target": PHONE}
    send(c, "trial-test", 403, **data)
    send(owner, "trial-test", 403, target="+14155550199", consent=True)
    trial = {"type": "Full", "status": "active"}
    numbers = []

    def inspect(url, **kw):
        if "OutgoingCallerIds" in url:
            return result(url, 200, outgoing_caller_ids=numbers)
        return result(url, 200, **trial)

    monkeypatch.setattr(accounts.httpx, "get", inspect)
    send(owner, "trial-test", 409, **data)
    trial["type"] = "Trial"
    send(owner, "trial-test", 409, **data)
    numbers.append({"phone_number": PHONE})
    calls = []

    def place(url, data, **kw):
        calls.append(data)
        assert "Wadjet Tech" in data["Twiml"] and data["TimeLimit"] == 10 and data["To"] == PHONE
        return result(url, sid="CA123", status="queued")

    monkeypatch.setattr(accounts.httpx, "post", place)
    for _ in range(2):
        assert send(owner, "trial-test", **data)["status"] == "queued"
    assert len(calls) == 1 and send(owner, "me")["credits"] == 2


def test_media_validation_and_review(users, monkeypatch):
    import base64

    _, c = users
    monkeypatch.setenv("NVIDIA_API_KEY", "false")
    send(c, "image", 503)
    monkeypatch.setenv("NVIDIA_API_KEY", secrets.token_hex(32))
    monkeypatch.setenv("WADJET_VISION_MODEL", "test")
    send(c, "image", 400, consent=False)
    send(c, "image", 400, consent=True, content="bad")
    encoded = base64.b64encode(b"\xff\xd8\xffimage").decode()
    values = iter(["outside format", "2099-10-05T12:20"])

    def extract(url, **kw):
        return result(url, 200, choices=[{"message": {"content": next(values)}}])

    monkeypatch.setattr(accounts.httpx, "post", extract)
    send(c, "image", 422, consent=True, content=encoded)
    assert send(c, "image", consent=True, content=encoded)["visit"] == "2099-10-05T12:20"
    assert send(c, "me")["visit"] is None


def test_vision_incomplete_dates_and_errors(monkeypatch):
    from fastapi import HTTPException

    from wadjet_tech.api import media

    monkeypatch.setenv("NVIDIA_API_KEY", secrets.token_hex(32))
    monkeypatch.setenv("WADJET_VISION_MODEL", "test")
    good = "2030-01-26T14:45"
    results = iter(
        [
            result("https://test.invalid", 202),
            result(
                "https://test.invalid", 200, choices=[{"message": {"content": "2030-02-30T00:00"}}]
            ),
            result(
                "https://test.invalid",
                200,
                choices=[{"message": {"content": good}, "finish_reason": "length"}],
            ),
            result(
                "https://test.invalid",
                200,
                choices=[{"message": {"content": "<think>skip</think>" + good}}],
            ),
        ]
    )
    monkeypatch.setattr(media.httpx, "post", lambda *args, **kwargs: next(results))
    for code in [503, 422, 422]:
        with pytest.raises(HTTPException) as err:
            media.image_time(b"image")
        assert err.value.status_code == code
    assert media.image_time(b"image") == {"visit": good}


def test_vision_only_one_local_wall_time(monkeypatch):
    from fastapi import HTTPException

    from wadjet_tech.api import media

    monkeypatch.setenv("NVIDIA_API_KEY", secrets.token_hex(32))
    monkeypatch.setenv("WADJET_VISION_MODEL", "test")
    good = "2030-01-26T14:45"
    replies = iter(
        ["unknown", good + "Z", good + " or " + good, good + ":45", "2030-01-26 14:45:00"]
    )

    def extract(url, **kwargs):
        payload = kwargs["json"]
        assert payload["messages"][1]["content"][0]["type"] == "image_url"
        return result(url, 200, choices=[{"message": {"content": next(replies)}}])

    monkeypatch.setattr(media.httpx, "post", extract)
    for _ in range(4):
        with pytest.raises(HTTPException) as err:
            media.image_time(b"test")
        assert err.value.status_code == 422
    assert media.image_time(b"test") == {"visit": good}


def test_speech_uses_provider_then_requests_deletion(users, monkeypatch):
    import base64

    _, c = users
    monkeypatch.setenv("ASSEMBLYAI_API_KEY", secrets.token_hex(18))
    encoded = base64.b64encode(b"\x1a\x45\xdf\xa3clip").decode()
    methods = []

    def provider(self, request, **kw):
        methods.append(request.method)
        assert request.url.host == "api.assemblyai.com"
        return result(
            str(request.url),
            200,
            upload_url="https://example.org/clip",
            id="job",
            status="completed",
            text="tomorrow at 2 pm",
        )

    monkeypatch.setattr(httpx.Client, "send", provider)
    from wadjet_tech.api import media

    assert (
        media.process("audio", dict(consent=True, content=encoded), 11)["text"]
        == "tomorrow at 2 pm"
    )
    assert methods == ["POST", "POST", "GET", "DELETE"]


def test_bootstrap_never_promotes_existing_users(users, monkeypatch):
    owner, c = users
    password = secrets.token_urlsafe(36)
    monkeypatch.setenv("WADJET_ADMIN_USERNAME", "member")
    monkeypatch.setenv("WADJET_ADMIN_PASSWORD", password)
    accounts.initialize.cache_clear()
    assert send(owner, "me")["admin"]
    assert not send(c, "me")["admin"]
    with accounts.connection() as db:
        db.execute("UPDATE mc_users SET admin=false")
    accounts.initialize.cache_clear()
    assert not send(c, "me")["admin"]
    monkeypatch.setenv("WADJET_ADMIN_USERNAME", "safe-owner")
    accounts.initialize.cache_clear()
    fresh = browser()
    send(fresh, "login", username="safe-owner", password=password)
    assert send(fresh, "me")["admin"]
    send(fresh, "password", previous=password, replacement=PASSWORD)
    accounts.initialize.cache_clear()
    send(fresh, "login", 401, username="safe-owner", password=password)


def test_browser_timezone_alias_and_conflicting_edits(users):
    _, c = users
    send(c, "visit", visit="2030-04-20T14:30", zone="Asia/Calcutta", previous_visit=None)
    me = send(c, "me")
    assert me["visit"] == "2030-04-20T09:00:00+00:00"
    send(c, "visit", 409, visit="2030-05-20T14:30", zone="Asia/Calcutta", previous_visit=None)
    send(c, "clear-visit", 409, previous_visit=None)
    assert send(c, "me")["visit"] == me["visit"]
    send(c, "clear-visit", previous_visit=me["visit"])
    assert not send(c, "me")["visit"]


def test_rejected_call_refunds_despite_unrelated_key_update(users, monkeypatch):
    owner, c = users
    prepare(owner, c)

    def reject(url, **kwargs):
        send(c, "key", key=secrets.token_hex(24))
        return result(url, 403)

    monkeypatch.setattr(accounts.httpx, "post", reject)
    assert send(c, "call", **order(c))["status"] == "rejected"
    assert send(c, "me")["credits"] == 3


def test_stale_tab_never_changes_another_account(users):
    owner, c = users
    tag = send(c, "me")["session_tag"]
    r = owner.post("/account/premium", json={}, headers={"X-Wadjet-Session": tag})
    assert r.status_code == 401
    assert send(owner, "me")["plan"] == "free"


def test_rejection_does_not_override_admin_allowance(users, monkeypatch):
    owner, c = users
    prepare(owner, c)

    def reject(url, **kwargs):
        adjust(owner, c, credits=0)
        return result(url, 403)

    monkeypatch.setattr(accounts.httpx, "post", reject)
    assert send(c, "call", **order(c))["status"] == "rejected"
    assert send(c, "me")["credits"] == 0


@pytest.mark.parametrize("local", ["2030-03-10T02:15", "2030-11-03T01:30"])
def test_dst_transition_needs_an_unambiguous_time(users, local):
    _, client = users
    send(client, "visit", 400, visit=local, zone="America/New_York")
    assert not send(client, "me")["visit"]


def personal(users):
    owner, c = users
    send(c, "phone", phone=PHONE)
    adjust(owner, c)
    send(c, "key", key=secrets.token_hex(18))
    return c


def automatic(c, first="twilio"):
    return dict(
        **order(c, first),
        message="Bring the blue folder",
        backup_consent=True,
        backup="calle" if first == "twilio" else "twilio",
    )


def test_custom_call_review_and_limits(users, monkeypatch):
    owner, c = users
    send(c, "phone", phone=PHONE)
    send(c, "call", 403, **order(c), message="Hello")
    adjust(owner, c)
    send(c, "call", 409, **order(c))
    for bad in ["", "test\n", "x" * 71, 123]:
        send(c, "call", 400, **order(c), message=bad)
    attempts = []

    def post(url, data, **kw):
        assert data["To"] == PHONE and "tea &amp; coffee" in data["Twiml"]
        attempts.append(data)
        return result(url, sid="CA123", status="queued")

    monkeypatch.setattr(httpx, "post", post)
    request = dict(**order(c), message="tea & coffee", phone="+14155550199")
    send(c, "call", **request)
    send(c, "call", **request)
    assert len(attempts) == 1
    me = send(c, "me")
    assert me["credits"] == 2 and me["calls"][0]["purpose"] == "message"
    assert "tea & coffee" not in str(me)


def test_routing_and_permission(users, monkeypatch):
    c = personal(users)
    assert send(c, "me")["routing"]["order"] == ["twilio", "calle"]
    monkeypatch.setenv(
        "WADJET_ROUTE_RATES",
        '{"+1":{"twilio":0.1,"calle":0.2},"+1415":{"twilio":0.3,"calle":0.15}}'.replace("\n", ""),
    )
    assert send(c, "me")["routing"]["order"] == ["calle", "twilio"]
    send(c, "route", mode="twilio")
    assert send(c, "me")["routing"]["order"][0] == "twilio"
    send(c, "call", 409, **(automatic(c) | {"backup_consent": False}))
    send(c, "call", 409, **(automatic(c) | {"backup": "twilio"}))
    assert not send(c, "me")["calls"]


def test_twilio_depleted_before_send(users, monkeypatch):
    c = personal(users)
    body = automatic(c)
    monkeypatch.setattr(httpx, "get", lambda url, **kw: result(url, 200, balance="0.00"))
    attempts = []

    def submit(url, json, **kw):
        assert url == accounts.CALLE and "blue folder" in json["task"]
        attempts.append(url)
        return result(url, id="calle123", status="queued")

    monkeypatch.setattr(httpx, "post", submit)
    response = send(c, "call", **body)
    assert response["fallback_from"] == "twilio" and response["provider"] == "calle"
    send(c, "call", **body)
    assert len(attempts) == 1 and send(c, "me")["credits"] == 3


@pytest.mark.parametrize(
    "reason", ["insufficient_balance", "policy_violation", "timeout", "server"]
)
def test_calle_failover_only_before_dial(users, monkeypatch, reason):
    c = personal(users)
    attempts = []

    def submit(url, **kwargs):
        attempts.append(url)
        if url == accounts.CALLE:
            if reason == "timeout":
                raise httpx.ReadTimeout("test")
            return result(url, 503 if reason == "server" else 402, error={"code": reason})
        assert reason == "insufficient_balance"
        return result(url, sid="CA123", status="queued")

    monkeypatch.setattr(httpx, "post", submit)
    body = automatic(c, "calle")
    out = send(c, "call", **body)
    send(c, "call", **body)
    if reason == "insufficient_balance":
        assert len(attempts) == 2 and out["provider"] == "twilio"
        assert send(c, "me")["credits"] == 2
    else:
        assert len(attempts) == 1 and send(c, "me")["credits"] == 3
        assert out["status"] == ("rejected" if reason == "policy_violation" else "unknown")


def test_stale_backup_cancelled(users, monkeypatch):
    owner, _ = users
    c = personal(users)

    def depleted(url, **kw):
        adjust(owner, c, disabled=True)
        return result(url, 200, balance="0")

    monkeypatch.setattr(httpx, "get", depleted)
    assert send(c, "call", **automatic(c))["status"] == "rejected"
    assert send(c, "me")["disabled"]


def test_ai_chat_read_only(users, monkeypatch):
    _, c = users
    monkeypatch.setenv("WADJET_WEB_AI", "1")
    monkeypatch.setenv("NVIDIA_API_KEY", secrets.token_hex(32))
    send(c, "chat", 400, text="hi")
    send(c, "chat", 400, text="hi", consent=True, history=[{"role": "system"}])

    def model(url, json, **kw):
        assert [a["role"] for a in json["messages"]] == ["system", "user", "assistant", "user"]
        return result(url, 200, choices=[{"message": {"content": "Hello Mira!"}}])

    monkeypatch.setattr(httpx, "post", model)
    out = send(c, "chat", text="hi", consent=True, history=["Hi", "Hello"])
    assert out == {"reply": "Hello Mira!"}
    assert not send(c, "me")["calls"]


@pytest.mark.parametrize("role", [0, 1])
def test_direct_script_no_saved_phone_or_recipient_account(users, monkeypatch, role):
    c = users[role]
    dest = "+14155550102"
    assert not send(c, "me")["phone"]
    send(browser(), "destination", 401, destination=dest)
    send(c, "destination", destination=dest)
    body = order(c) | dict(message="Bring the folder", destination=dest, recipient_consent=True)
    send(browser(), "call", 401, **body)
    for bad in (
        dict(provider="calle"),
        dict(recipient_consent=False),
        dict(consent=False),
        dict(destination="123"),
        dict(destination=os.environ["TWILIO_PHONE_NUMBER"]),
        dict(backup="calle"),
        dict(message=None),
    ):
        send(c, "call", 400, **(body | bad))
    attempts = []

    def submit(url, data, **kw):
        assert data["To"] == dest and "Bring the folder" in data["Twiml"]
        assert data["From"] == os.environ["TWILIO_PHONE_NUMBER"]
        assert data["TimeLimit"] == 10 and "Press one" in data["Twiml"]
        assert "<Gather" in data["Twiml"] and "Record" not in data
        attempts.append(url)
        return result(url, sid="CA001", status="queued")

    monkeypatch.setattr(httpx, "post", submit)
    send(c, "call", **body)
    send(c, "call", **body)
    me = send(c, "me")
    assert not me["phone"] and dest not in str(me) and "destination_tag" not in str(me)
    assert me["calls"][0]["recipient_call"] and me["calls"][0]["destination_last4"] == "0102"
    send(c, "call", 429, **(body | order(c)))
    assert len(attempts) == 1 and me["credits"] == 2


def test_direct_enforces_suspension_recipient_block_and_limits(users, monkeypatch):
    owner, c = users
    send(owner, "phone", phone=PHONE)
    adjust(owner, owner)
    send(owner, "block-direct", revision=send(owner, "me")["revision"], block=True)
    body = dict(message="Test", destination=PHONE, recipient_consent=True)
    send(c, "call", 403, **(body | order(c)))
    send(owner, "block-direct", revision=send(owner, "me")["revision"], block=False)
    adjust(owner, c, approved=False, disabled=True)
    send(c, "destination", 403, destination=PHONE)
    send(c, "call", 403, **(body | order(c)))
    adjust(owner, c, approved=False, disabled=False)
    monkeypatch.setattr(
        httpx, "post", lambda url, **kw: result(url, sid="CA" + uuid4().hex, status="queued")
    )
    for _ in range(3):
        send(c, "call", **(body | order(c)))
        cooldown()
    send(owner, "call", 429, **(body | order(owner)))
    send(c, "call", 403, **(body | order(c) | dict(destination="+14155550103")))
    assert send(owner, "me")["credits"] == 3


def test_direct_distinct_signed_responses_only(users, monkeypatch):
    from twilio.request_validator import RequestValidator

    _, c = users
    path = "/twilio/acknowledge"
    signer = RequestValidator(os.environ["TWILIO_AUTH_TOKEN"])
    for i, dest in enumerate(("+14155550103", "+14155550104", "+14155550105")):
        sid = "CA" + str(i)
        monkeypatch.setattr(
            httpx, "post", lambda url, sid=sid, **kw: result(url, sid=sid, status="completed")
        )
        body = order(c) | dict(message="Test", destination=dest, recipient_consent=True)
        send(c, "call", **body)
        data = {"CallSid": sid, "Digits": "1"}
        assert c.post(path, data=data, headers={"X-Twilio-Signature": "wrong"}).status_code == 403
        if i < 2:
            signature = signer.compute_signature(ORIGIN + path, data)
            assert (
                c.post(path, data=data, headers={"X-Twilio-Signature": signature}).status_code
                == 200
            )
        cooldown()
    calls = send(c, "me")["calls"]
    assert {x["destination_last4"] for x in calls if x["status"] == "acknowledged"} == {
        "0103",
        "0104",
    }
    assert calls[0]["status"] == "completed"
    assert send(c, "me")["confirmed_destinations"] == 2
    assert send(users[0], "me")["confirmed_destinations"] == 0
    with accounts.connection() as db:
        db.execute(
            "UPDATE mc_calls SET destination_tag=(SELECT destination_tag FROM mc_calls "
            "WHERE destination_last4='0103') WHERE destination_last4='0104'"
        )
    assert send(c, "me")["confirmed_destinations"] == 1


def test_listener_confirmation_survives_refresh(users, monkeypatch):
    from twilio.request_validator import RequestValidator

    owner, c = users
    prepare(owner, c)
    adjust(owner, c, plan="premium", seconds=30)
    path = "/twilio/acknowledge"

    def submit(url, data, **kw):
        assert ORIGIN + path in data["Twiml"] and 'input="dtmf"' in data["Twiml"]
        return result(url, sid="CA001", status="queued")

    monkeypatch.setattr(httpx, "post", submit)
    monkeypatch.setattr(
        httpx, "get", lambda url, **kw: result(url, 200, sid="CA001", status="completed")
    )
    body = order(c) | dict(message="Test")
    send(c, "call", **body)
    signer = RequestValidator(os.environ["TWILIO_AUTH_TOKEN"])
    for digit in ("2", "1"):
        data = {"CallSid": "CA001", "Digits": digit}
        signature = signer.compute_signature(ORIGIN + path, data)
        response = c.post(path, data=data, headers={"X-Twilio-Signature": signature})
        assert response.status_code == 200
        assert send(c, "me")["calls"][0]["status"] == ("acknowledged" if digit == "1" else "queued")
    assert send(c, "refresh", id=body["id"])["status"] == "acknowledged"


def test_remove_phone_invalidates_approval_and_review(users):
    owner, c = users
    prepare(owner, c)
    old = order(c)
    send(c, "remove-phone", 409, revision=old["revision"])
    send(c, "route", mode="calle")
    send(c, "remove-phone", 409, revision=old["revision"], confirm=True)
    send(c, "remove-phone", revision=send(c, "me")["revision"], confirm=True)
    me = send(c, "me")
    assert not me["phone"] and not me["approved"] and not me["block_direct"]
    send(c, "call", 403, **old)
    send(c, "phone", phone=PHONE)
    assert not send(c, "me")["approved"]


def test_owner_can_diagnose_twilio_without_calling_or_approving(users, monkeypatch):
    owner, c = users
    send(c, "phone", phone=PHONE)
    send(c, "voice-check", 403)
    other = "+14155550177"
    line = dict(
        phone_number="+14155550101", voice_url=ORIGIN + "/twilio/voice", voice_method="POST"
    )

    def inspect(url, **kw):
        if "OutgoingCallerIds" in url:
            return result(url, outgoing_caller_ids=[{"phone_number": p} for p in (other, PHONE)])
        if "IncomingPhoneNumbers" in url:
            return result(url, incoming_phone_numbers=[line])
        return result(url, type="Trial", status="active")

    monkeypatch.setattr(httpx, "get", inspect)
    before = send(c, "me")
    check = send(owner, "voice-check")
    assert check["matches"] == [before["id"]]
    assert check["unlinked"] == ["0177"]
    assert check["webhook"] == "matched" and check["plan"] == "Trial"
    assert PHONE not in str(check) and other not in str(check)
    line["voice_application_sid"] = "another-app"
    assert send(owner, "voice-check")["webhook"] == "mismatch"
    assert not send(c, "me")["approved"]
    assert send(owner, "me")["credits"] == 3
    monkeypatch.setattr(httpx, "get", lambda url, **kw: result(url, 403))
    send(owner, "voice-check", 503)


def test_twilio_receipt_without_redial_or_raw_payload(users, monkeypatch):
    owner, member = users
    prepare(owner, member)
    requests = []

    def dial(url, **kw):
        requests.append(url)
        return result(url, sid="CA123", status="queued")

    monkeypatch.setattr(httpx, "post", dial)
    order_data = order(member)
    send(member, "call", **order_data)
    payload = dict(sid="CA123", status="completed", duration="9", price=None, to=PHONE)
    monkeypatch.setattr(httpx, "get", lambda url, **kw: result(url, 200, **payload))
    check = dict(id=order_data["id"])
    first = send(member, "refresh", **check)
    assert first["duration"] == 9 and "connectivity_charge" not in first
    payload.update(price="-0.04960", price_unit="USD", status="ringing")
    second = send(member, "refresh", **check)
    assert second["connectivity_charge"] == "USD 0.04960"
    assert second["status"] == "completed" and PHONE not in str(second)
    payload.update(sid="CA456")
    send(member, "refresh", 502, **check)
    assert len(requests) == 1 and send(member, "me")["credits"] == 2
    assert not accounts.voice_metrics(dict(duration="bad", price=PHONE, price_unit="USD"))


def test_direct_script_is_spoken_separately_once(users, monkeypatch):
    from xml.etree import ElementTree

    _, member = users
    script = "gracious, ashi as la vida"
    submissions = []

    def submit(url, data, **kwargs):
        submissions.append(data)
        return result(url, sid="CA123", status="queued")

    monkeypatch.setattr(httpx, "post", submit)
    body = order(member) | dict(message=script, destination=PHONE, recipient_consent=True)
    for _ in range(2):
        assert send(member, "call", **body)["status"] == "queued"
    assert len(submissions) == 1
    data = submissions[0]
    assert data["To"] == PHONE and data["TimeLimit"] == 10
    xml = ElementTree.fromstring(data["Twiml"])
    assert [s.text for s in xml.findall("Gather/Say")] == [
        "Automated message.", script, "Press one."
    ]
    assert xml.find("Hangup") is not None
    assert send(member, "me")["credits"] == 2


@pytest.mark.parametrize("direct", [False, True])
def test_twilio_trial_rejection_reason_and_refund(users, monkeypatch, direct):
    owner, member = users
    if not direct:
        prepare(owner, member)
    payload = order(member)
    if direct:
        payload.update(message="Test", destination=PHONE, recipient_consent=True)
    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **kw: httpx.Response(
            400, json={"code": 21219, "message": PHONE}, request=httpx.Request("POST", url)
        ),
    )
    outcome = send(member, "call", **payload)
    assert outcome["status"] == "rejected" and "verification" in outcome["reason"]
    assert PHONE not in str(outcome) and send(member, "me")["credits"] == 3
    assert send(member, "me")["calls"][0]["trial_rejection"]
