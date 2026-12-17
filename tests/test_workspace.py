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

from medicall.api import accounts, public

ORIGIN = "https://medicall.test"
DSN = os.getenv("MEDICALL_TEST_DSN", "")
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
        pytest.skip("Supply MEDICALL_TEST_DSN for local PostgreSQL tests")
    assert urlsplit(DSN).hostname in ("127.0.0.1", "localhost", "::1")
    schema = "sandbox_" + uuid4().hex
    code = secrets.token_urlsafe(36)
    for key, value in {
        "MEDICALL_ACCOUNTS": "1",
        "MEDICALL_PUBLIC_PAGE": "1",
        "MEDICALL_OUTBOUND": "1",
        "MEDICALL_DATABASE_URL": DSN,
        "PGOPTIONS": "-c search_path=" + schema,
        "TWILIO_PUBLIC_ORIGIN": ORIGIN,
        "TWILIO_PHONE_NUMBER": "+14155550101",
        "TWILIO_ACCOUNT_SID": "AC" + "0" * 32,
        "TWILIO_AUTH_TOKEN": secrets.token_hex(16),
        "MEDICALL_VAULT_KEY": Fernet.generate_key().decode(),
        "MEDICALL_ADMIN_SETUP": code,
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
        c.post("/account/claim", json={"code": os.environ["MEDICALL_ADMIN_SETUP"]}).status_code
        == 409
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
    monkeypatch.setenv("MEDICALL_WEB_AI", "false")
    send(c, "interpret", 404, text="help", consent=True)
    monkeypatch.setenv("MEDICALL_WEB_AI", "1")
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
