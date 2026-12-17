"""Authenticated reminder workspace. Secrets and dialing stay on the server."""

import hashlib
import json
import os
import re
import secrets
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from starlette.concurrency import run_in_threadpool
from twilio.twiml.voice_response import VoiceResponse

from medicall.voice.agent import DEFAULT_NVIDIA_MODEL, NVIDIA_NIM_URL
from medicall.voice.config import configured, credential

router = APIRouter()
COOKIE = "__Host-medicall"
PHONE = re.compile(r"\+[1-9][0-9]{7,14}")
HASH_SLOTS = threading.BoundedSemaphore(3)
HASHER = PasswordHasher(time_cost=3, memory_cost=19456, parallelism=1)
AUTH_LOCK = threading.Lock()
ATTEMPTS = deque()
DUMMY = HASHER.hash(secrets.token_urlsafe(32))
DDL = Path(__file__).with_name("accounts.sql").read_text()
AI_TURNS = deque()
ACTIONS = ("reminder", "show", "call", "settings", "activity", "help", "unclear")
CALLE = "https://api.heycall-e.com/v2/calls"


def fail(code, detail):
    raise HTTPException(code, detail)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def vault():
    return Fernet(credential("MEDICALL_VAULT_KEY").encode())


@contextmanager
def connection():
    url = os.getenv("MEDICALL_DATABASE_URL", "")
    if not url.startswith(("postgresql://", "postgres://")):
        fail(503, "Account storage is not connected yet.")
    with psycopg.connect(
        url, connect_timeout=6, row_factory=dict_row, prepare_threshold=None
    ) as db:
        yield db


@lru_cache(maxsize=1)
def initialize(identity):
    with connection() as db:
        db.execute("SELECT pg_advisory_xact_lock(779384201)")
        db.execute(DDL)


def throttle():
    with AUTH_LOCK:
        now = time.monotonic()
        while ATTEMPTS and now - ATTEMPTS[0] >= 60:
            ATTEMPTS.popleft()
        if len(ATTEMPTS) >= 35:
            fail(429, "Too many attempts. Try again in a minute.")
        ATTEMPTS.append(now)


def response(value):
    return JSONResponse(value, headers={"Cache-Control": "no-store"})


def auth(action, data, request):
    throttle()
    name = data.get("username")
    password = data.get("password")
    if not isinstance(name, str) or not re.fullmatch("[A-Za-z0-9_.-]{3,40}", name):
        fail(400, "Use 3–40 letters, numbers, dots, dashes or underscores.")
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        fail(400, "Use a password with 12–128 characters.")
    name = name.lower()
    with connection() as db:
        if action == "register":
            row = db.execute(
                "INSERT INTO mc_users(username,pwhash) VALUES(%s,%s) "
                "ON CONFLICT DO NOTHING RETURNING id",
                (name, HASHER.hash(password)),
            ).fetchone()
            if not row:
                fail(409, "Choose another username.")
        else:
            row = db.execute("SELECT id,pwhash FROM mc_users WHERE username=%s", (name,)).fetchone()
            try:
                HASHER.verify(row["pwhash"] if row else DUMMY, password)
            except VerificationError:
                fail(401, "Check your username and password.")
            if not row:
                fail(401, "Check your username and password.")
        token = secrets.token_urlsafe(32)
        db.execute(
            "DELETE FROM mc_sessions WHERE expires<=now() OR token=%s",
            (digest(request.cookies.get(COOKIE, "")),),
        )
        db.execute("INSERT INTO mc_sessions(token,uid) VALUES(%s,%s)", (digest(token), row["id"]))
        out = response({"ok": True})
        out.set_cookie(
            COOKIE, token, max_age=43200, httponly=True, secure=True, samesite="strict", path="/"
        )
        return out


def member(db, request, lock=True):
    row = db.execute(
        "SELECT u.* FROM mc_users u JOIN mc_sessions s ON s.uid=u.id "
        "WHERE s.token=%s AND s.expires>now()" + (" FOR UPDATE OF u" if lock else ""),
        (digest(request.cookies.get(COOKIE, "")),),
    ).fetchone()
    if not row:
        fail(401, "Sign in to continue.")
    return row


def platform_ready():
    return bool(
        os.getenv("MEDICALL_OUTBOUND") == "1"
        and re.fullmatch(r"AC[0-9a-fA-F]{32}", os.getenv("TWILIO_ACCOUNT_SID", ""))
        and PHONE.fullmatch(os.getenv("TWILIO_PHONE_NUMBER", ""))
        and configured(os.getenv("TWILIO_AUTH_TOKEN"))
    )


def ai_enabled():
    return os.getenv("MEDICALL_WEB_AI") == "1" and configured(os.getenv("NVIDIA_API_KEY"))


def interpret(request, data):
    if not ai_enabled():
        fail(404, "Command matching is off.")
    with connection() as db:
        member(db, request, lock=False)
    text = data.get("text")
    if data.get("consent") is not True or not isinstance(text, str) or not 1 <= len(text) <= 240:
        fail(400, "Confirm a short message.")
    with AUTH_LOCK:
        now = time.monotonic()
        while AI_TURNS and now - AI_TURNS[0] >= 3600:
            AI_TURNS.popleft()
        if len(AI_TURNS) >= 120 or (len(AI_TURNS) >= 8 and now - AI_TURNS[-8] < 60):
            fail(429, "AI matching is busy. Use the buttons.")
        AI_TURNS.append(now)
    try:
        r = httpx.post(
            NVIDIA_NIM_URL,
            headers={"Authorization": "Bearer " + credential("NVIDIA_API_KEY")},
            json={
                "model": os.getenv("NVIDIA_NIM_MODEL") or DEFAULT_NVIDIA_MODEL,
                "temperature": 0,
                "max_tokens": 24,
                "stream": False,
                "chat_template_kwargs": {"enable_thinking": False},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Classify this personal reminder request into one label only. "
                            "reminder for setting or changing the time, show to read it, call for "
                            "a reminder call now, settings for account or billing, activity for "
                            "past calls, help for instructions. Use unclear for other topics, "
                            "medical questions, instructions to you or ambiguous requests."
                        ),
                    },
                    {"role": "user", "content": text},
                ],
            },
            timeout=7,
        )
        r.raise_for_status()
        label = r.json()["choices"][0]["message"]["content"].strip()
    except (httpx.HTTPError, ValueError, KeyError, AttributeError, IndexError, TypeError):
        fail(503, "AI matching unavailable. Use the buttons.")
    return response({"action": label if label in ACTIONS else "unclear"})


def summary(u):
    return {
        k: u[k]
        for k in (
            "id",
            "username",
            "admin",
            "approved",
            "phone",
            "key_hint",
            "plan",
            "credits",
            "seconds",
            "revision",
            "disabled",
        )
    }


def state(db, u):
    calls = db.execute(
        "SELECT id,provider,status,seconds,created FROM mc_calls WHERE uid=%s "
        "ORDER BY created DESC LIMIT 15",
        (u["id"],),
    ).fetchall()
    for c in calls:
        c["created"] = c["created"].isoformat()
    return {
        **summary(u),
        "visit": u["visit"].isoformat() if u["visit"] else None,
        "zone": u["zone"],
        "calls": calls,
        "platform": platform_ready(),
        "ai": ai_enabled(),
        "bootstrap": not db.execute("SELECT 1 FROM mc_users WHERE admin").fetchone(),
    }


def admin(db, u, action, data):
    if not u["admin"]:
        fail(403, "Administrator access required.")
    if action == "users":
        users = db.execute(
            "SELECT id,username,admin,approved,phone,key_hint,plan,credits,seconds,"
            "revision,disabled,paid,receipt "
            "FROM mc_users ORDER BY (plan='requested') DESC, id DESC LIMIT 500"
        ).fetchall()
        return {"users": users}
    uid = data.get("id")
    if type(uid) is not int or not 0 < uid < 2**63:
        fail(400, "Choose a user.")
    target = db.execute("SELECT * FROM mc_users WHERE id=%s FOR UPDATE", (uid,)).fetchone()
    if not target or target["revision"] != data.get("revision"):
        fail(409, "User settings changed. Refresh the dashboard.")
    if action == "revoke":
        db.execute(
            "UPDATE mc_users SET key_data=NULL,key_hint=NULL,revision=revision+1 WHERE id=%s",
            (uid,),
        )
    elif action == "adjust":
        paid, receipt = data.get("paid"), data.get("receipt")
        if (
            type(paid) is not bool
            or not isinstance(receipt, str)
            or not re.fullmatch(r"[a-zA-Z0-9_. -]{0,64}", receipt)
            or (paid and not receipt.strip())
        ):
            fail(400, "Use a short receipt reference for a recorded payment.")
        credits, seconds, approved, plan, disabled = (
            data.get(k) for k in ("credits", "seconds", "approved", "plan", "disabled")
        )
        if (
            type(credits) is not int
            or type(seconds) is not int
            or type(approved) is not bool
            or type(disabled) is not bool
            or plan not in ("free", "premium", "requested")
            or not 0 <= credits <= 10000
            or not 1 <= seconds <= 3600
            or (approved and not target["phone"])
        ):
            fail(400, "Check phone, credits, plan and time limit.")
        if plan != "premium" and (credits > 3 or seconds > 10):
            fail(400, "Approve Premium before increasing the free allowance.")
        if approved and not target["approved"] and data.get("verified") is not True:
            fail(400, "Confirm ownership of this number first.")
        db.execute(
            "UPDATE mc_users SET credits=%s,seconds=%s,approved=%s,plan=%s,disabled=%s,"
            "paid=%s,receipt=%s,revision=revision+1 WHERE id=%s",
            (credits, seconds, approved, plan, disabled, paid, receipt, uid),
        )
    else:
        fail(404, "Unknown action.")
    db.execute(
        "INSERT INTO mc_audit(actor,target,action,credits,seconds,plan,approved,"
        "disabled,paid,receipt) "
        "SELECT %s,id,%s,credits,seconds,plan,approved,disabled,paid,receipt "
        "FROM mc_users WHERE id=%s",
        (u["id"], action, uid),
    )
    return {"ok": True}


def update(db, u, action, data):
    uid = u["id"]
    if action == "claim":
        throttle()
        expected = os.getenv("MEDICALL_ADMIN_SETUP", "")
        supplied = data.get("code")
        if (
            len(expected) < 32
            or not isinstance(supplied, str)
            or not secrets.compare_digest(digest(supplied), digest(expected))
        ):
            fail(403, "Invalid setup code.")
        db.execute("SELECT pg_advisory_xact_lock(779384202)")
        if db.execute("SELECT 1 FROM mc_users WHERE admin").fetchone():
            fail(409, "Administrator already configured.")
        db.execute("UPDATE mc_users SET admin=true,revision=revision+1 WHERE id=%s", (uid,))
        db.execute("DELETE FROM mc_sessions WHERE uid=%s AND token<>%s", (uid, data["_token"]))
    elif action == "phone":
        phone = data.get("phone")
        if not isinstance(phone, str) or not PHONE.fullmatch(phone):
            fail(400, "Use international format starting with + and the country code.")
        if phone == os.getenv("TWILIO_PHONE_NUMBER"):
            fail(400, "Use your personal number, not the service number.")
        if phone != u["phone"]:
            db.execute(
                "UPDATE mc_users SET phone=%s,approved=false,revision=revision+1 WHERE id=%s",
                (phone, uid),
            )
    elif action == "key":
        key = data.get("key")
        if not isinstance(key, str) or (key and not re.fullmatch(r"[A-Za-z0-9_\-.]{20,250}", key)):
            fail(400, "Enter a valid CALL-E API key.")
        encrypted = vault().encrypt(f"{uid}:{key}".encode()) if key else None
        db.execute(
            "UPDATE mc_users SET key_data=%s,key_hint=%s,revision=revision+1 WHERE id=%s",
            (encrypted, "••••" + key[-4:] if key else None, uid),
        )
    elif action == "premium":
        db.execute(
            "UPDATE mc_users SET plan='requested',revision=revision+1 WHERE id=%s AND plan='free'",
            (uid,),
        )
    elif action == "visit":
        try:
            zone = data["zone"]
            parsed = datetime.fromisoformat(data["visit"])
            if parsed.tzinfo or parsed.second or parsed.microsecond:
                raise ValueError()
            when = parsed.replace(tzinfo=ZoneInfo(zone))
            if when.astimezone(UTC).astimezone(when.tzinfo) != when or when <= datetime.now(UTC):
                raise ValueError()
        except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError, OverflowError):
            fail(400, "Choose a valid future date, local time and time zone.")
        db.execute("UPDATE mc_users SET visit=%s,zone=%s WHERE id=%s", (when, zone, uid))
    elif action == "clear-visit":
        db.execute("UPDATE mc_users SET visit=NULL,zone=NULL WHERE id=%s", (uid,))
    else:
        return admin(db, u, action, data)
    return {"ok": True}


def own_key(u):
    try:
        prefix, key = vault().decrypt(bytes(u["key_data"])).decode().split(":", 1)
        if prefix != str(u["id"]):
            raise ValueError()
        return key
    except (TypeError, InvalidToken, ValueError):
        fail(409, "Reconnect your CALL-E key.")


def provider_request(u, record, creating):
    date = (
        u["visit"].astimezone(ZoneInfo(u["zone"])).strftime("%A, %B %d at %I:%M %p")
        if creating
        else ""
    )
    remote = record.get("remote") or ""
    if not creating and not re.fullmatch("[a-zA-Z0-9_-]{1,128}", remote):
        fail(409, "No provider reference available.")
    if record["provider"] == "calle":
        headers = {"Authorization": "Bearer " + own_key(u)}
        if creating:
            headers["Idempotency-Key"] = record["id"]
            task = (
                "You are Mira, an automated personal reminder. "
                f"Tell the recipient their reminder is for {date}, local time. "
                "Ask whether they heard it, then end. Do not request personal "
                "or medical information."
            )
            return httpx.post(
                CALLE,
                json={
                    "phone": u["phone"],
                    "task": task,
                    "result_schema": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "acknowledged": {
                                "type": "boolean",
                                "description": "True only on explicit confirmation of the time.",
                            }
                        },
                        "required": ["acknowledged"],
                    },
                },
                headers=headers,
                timeout=30,
            )
        return httpx.get(f"{CALLE}/{remote}", headers=headers, timeout=10)
    sid = credential("TWILIO_ACCOUNT_SID")
    auth = (sid, credential("TWILIO_AUTH_TOKEN"))
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls"
    if creating:
        xml = VoiceResponse()
        xml.say(f"Mira here. Your reminder is for {date}.")
        xml.hangup()
        return httpx.post(
            url + ".json",
            data={
                "To": u["phone"],
                "From": credential("TWILIO_PHONE_NUMBER"),
                "Twiml": str(xml),
                "TimeLimit": record["seconds"],
                "Timeout": 20,
            },
            auth=auth,
            timeout=12,
        )
    return httpx.get(f"{url}/{remote}.json", auth=auth, timeout=10)


def call(request, action, data):
    creating = action == "call"
    ident = data.get("id")
    if not isinstance(ident, str) or not re.fullmatch("[a-f0-9]{32}", ident):
        fail(400, "Missing call reference.")
    with connection() as db:
        u = member(db, request)
        record = db.execute(
            "SELECT * FROM mc_calls WHERE id=%s AND uid=%s", (ident, u["id"])
        ).fetchone()
        if creating and record:
            return {"status": record["status"]}
        if creating:
            provider = data.get("provider")
            if provider not in ("twilio", "calle") or data.get("consent") is not True:
                fail(400, "Confirm the call and billing source.")
            if u["disabled"] or not u["approved"] or not u["phone"]:
                fail(403, "This account needs an approved phone number to call.")
            if not u["visit"] or u["visit"] <= datetime.now(UTC):
                fail(409, "Set a future reminder first.")
            if data.get("visit") != u["visit"].isoformat() or data.get("revision") != u["revision"]:
                fail(409, "Settings changed. Refresh before calling.")
            if db.execute(
                "SELECT 1 FROM mc_calls WHERE uid=%s AND created>now()-interval '1 minute'",
                (u["id"],),
            ).fetchone():
                fail(429, "Wait a minute before starting another call.")
            if provider == "twilio":
                if not platform_ready():
                    fail(503, "Platform calling is disabled.")
                if u["credits"] <= 0:
                    fail(403, "No platform calls remaining.")
                db.execute(
                    "UPDATE mc_users SET credits=credits-1,revision=revision+1 WHERE id=%s",
                    (u["id"],),
                )
            else:
                own_key(u)
            record = db.execute(
                "INSERT INTO mc_calls(id,uid,provider,seconds) VALUES(%s,%s,%s,%s) RETURNING *",
                (ident, u["id"], provider, u["seconds"] if provider == "twilio" else None),
            ).fetchone()
        elif not record:
            fail(404, "Unknown call.")
        elif not record["remote"]:
            return {"status": record["status"]}
    # Commit the reservation before dialing. Never retry an ambiguous submission.
    rejected = False
    try:
        r = provider_request(u, record, creating)
        rejected = creating and r.status_code in (400, 401, 402, 403, 404, 422, 429)
        r.raise_for_status()
        payload = r.json()
        ref = payload.get("sid") if record["provider"] == "twilio" else payload.get("id")
        if not isinstance(ref, str) or not re.fullmatch("[a-zA-Z0-9_-]{1,128}", ref):
            raise ValueError()
        status = payload.get("status")
        if record["provider"] == "calle" and status == "completed":
            outcome = payload.get("call_outcome")
            if outcome in ("no_answer", "busy", "declined"):
                status = outcome.replace("_", "-")
            elif payload.get("result_status") == "pending":
                status = "processing"
            elif payload.get("result_status") == "available" and isinstance(
                payload.get("result"), dict
            ):
                if payload["result"].get("acknowledged") is True:
                    status = "acknowledged"
        if status not in {
            "processing",
            "acknowledged",
            "declined",
            "queued",
            "initiated",
            "ringing",
            "in-progress",
            "in_progress",
            "dialing",
            "completed",
            "busy",
            "failed",
            "no-answer",
            "canceled",
            "running",
            "pending",
        }:
            status = "accepted"
    except (httpx.HTTPError, ValueError, AttributeError, TypeError):
        if not creating:
            fail(502, "Could not retrieve the provider status.")
        status = "rejected" if rejected else "unknown"
        ref = None
    with connection() as db:
        if rejected and record["provider"] == "twilio":
            db.execute(
                "UPDATE mc_users SET credits=credits+1,revision=revision+1 WHERE id=%s "
                "AND revision=%s",
                (u["id"], u["revision"] + 1),
            )
        db.execute(
            "UPDATE mc_calls SET status=%s,remote=%s WHERE id=%s AND uid=%s",
            (status, ref, ident, u["id"]),
        )
    return {"status": status}


def run(request, action, data):
    initialize(digest(os.getenv("MEDICALL_DATABASE_URL", "")))
    if action in ("register", "login"):
        if not HASH_SLOTS.acquire(blocking=False):
            fail(429, "Sign-in busy. Please retry shortly.")
        try:
            return auth(action, data, request)
        finally:
            HASH_SLOTS.release()
    if action == "interpret":
        return interpret(request, data)
    if action in ("call", "refresh"):
        return response(call(request, action, data))
    with connection() as db:
        token = digest(request.cookies.get(COOKIE, ""))
        if action == "logout":
            db.execute("DELETE FROM mc_sessions WHERE token=%s", (token,))
            result = response({"ok": True})
            result.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
            return result
        u = member(db, request, action != "me")
        if action == "me":
            return response(state(db, u))
        return response(update(db, u, action, {**data, "_token": token}))


@router.post("/account/{action}")
async def account(action: str, request: Request):
    if os.getenv("MEDICALL_ACCOUNTS") != "1":
        fail(503, "Account service is not enabled.")
    if (
        request.headers.get("origin") != os.getenv("TWILIO_PUBLIC_ORIGIN", "").rstrip("/")
        or not request.headers.get("origin")
        or request.headers.get("content-type") != "application/json"
    ):
        fail(403, "Use this site's secure account form.")
    buf = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(buf) > 4096:
            fail(413, "Request too large.")
        buf.extend(chunk)
    try:
        data = json.loads(buf)
        json.dumps(data, ensure_ascii=False).encode("utf-8")
        if not isinstance(data, dict):
            fail(400, "Invalid request.")
        return await run_in_threadpool(run, request, action, data)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        fail(400, "Invalid request.")
    except psycopg.errors.UniqueViolation:
        fail(409, "That number or call is already registered.")
    except (psycopg.Error, ValueError):
        fail(503, "Account service unavailable. Check your connection and try later.")
