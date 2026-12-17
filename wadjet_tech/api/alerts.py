"""Durable account notices and opt-in transactional email. No raw credentials in reports."""

import asyncio
import hashlib
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
from fastapi import HTTPException

from wadjet_tech.voice.config import configured, credential

EMAIL = re.compile(r"[A-Za-z0-9_+.-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
logger = logging.getLogger(__name__)


def ready():
    return bool(
        configured(os.getenv("RESEND_API_KEY"))
        and EMAIL.fullmatch(os.getenv("WADJET_EMAIL_FROM", ""))
    )


def mail(target, subject, body, key):
    if not ready():
        return False
    try:
        r = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": "Bearer " + credential("RESEND_API_KEY"),
                "Idempotency-Key": key,
            },
            json={
                "from": os.environ["WADJET_EMAIL_FROM"],
                "to": [target],
                "subject": "Wadjet Tech · " + subject,
                "text": body,
            },
            timeout=8,
        )
        return r.is_success and bool(r.json().get("id"))
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def notice(db, uid, message, due=None):
    db.execute(
        """INSERT INTO wadjet_notices(uid,message,delivery,due)
       SELECT id,%s,CASE WHEN email_alert AND email IS NOT NULL AND NOT locked
         THEN 'pending' ELSE 'dashboard' END,coalesce(%s,now()) FROM mc_users WHERE id=%s""",
        (message, due, uid),
    )


def cancel(db, uid):
    db.execute(
        "DELETE FROM wadjet_notices WHERE uid=%s AND due>now() "
        "AND delivery IN ('pending','dashboard')",
        (uid,),
    )


def schedule(db, uid):
    cancel(db, uid)
    row = db.execute("SELECT visit FROM mc_users WHERE id=%s", (uid,)).fetchone()
    if row["visit"] and row["visit"] > datetime.now(UTC):
        notice(db, uid, "Your saved reminder is due.", row["visit"])


def settings(db, u, action, data):
    uid = u["id"]
    if action == "email-start":
        email = data.get("email")
        if not ready():
            raise HTTPException(503, "Email delivery is not configured.")
        if not isinstance(email, str) or len(email) > 254 or not EMAIL.fullmatch(email):
            raise HTTPException(400, "Enter a valid email address.")
        email = email.lower()
        db.execute("SELECT pg_advisory_xact_lock(779384205)")
        counts = db.execute(
            """SELECT count(*) AS total,
        count(*) FILTER(WHERE uid=%s OR destination=%s) AS personal
        FROM wadjet_email_requests WHERE created>now()-interval '1 hour'""",
            (uid, hashlib.sha256(email.encode()).hexdigest()),
        ).fetchone()
        if counts["personal"] >= 3 or counts["total"] >= 24:
            raise HTTPException(429, "Email request limit reached. Try later.")
        db.execute("DELETE FROM wadjet_email_requests WHERE created<now()-interval '1 hour'")
        db.execute(
            "INSERT INTO wadjet_email_requests(uid,destination) VALUES(%s,%s)",
            (uid, hashlib.sha256(email.encode()).hexdigest()),
        )
        code = secrets.token_hex(5)
        if not mail(
            email,
            "Verify your email",
            f"Your verification code is {code}. Expires in 10 minutes. Ignore if unrequested.",
            "verify-" + secrets.token_hex(16),
        ):
            return {"ok": False, "message": "Verification could not be sent."}
        db.execute(
            """UPDATE mc_users SET pending_email=%s,verification=%s,attempts=0,
          verify_until=now()+interval '10 minutes' WHERE id=%s""",
            (email, hashlib.sha256(code.encode()).hexdigest(), uid),
        )
    elif action == "email-confirm":
        hashed = hashlib.sha256(str(data.get("value", "")).strip().lower().encode()).hexdigest()
        if not u["verification"] or u["verify_until"] <= datetime.now(UTC) or u["attempts"] >= 5:
            raise HTTPException(400, "Request a new verification code.")
        if not secrets.compare_digest(u["verification"], hashed):
            db.execute("UPDATE mc_users SET attempts=attempts+1 WHERE id=%s", (uid,))
            return {"ok": False, "message": "Invalid code. Check your email."}
        db.execute(
            "UPDATE wadjet_notices SET delivery='dashboard' WHERE uid=%s AND delivery='pending'",
            (uid,),
        )
        db.execute(
            """UPDATE mc_users SET email=pending_email,pending_email=null,verification=null,
                   email_alert=false WHERE id=%s""",
            (uid,),
        )
    elif action in ("email-preference", "email-remove"):
        enabled = action == "email-preference" and data.get("enabled") is True
        if enabled and (not u["email"] or not ready()):
            raise HTTPException(409, "Verify an address and enable delivery first.")
        if not enabled:
            db.execute(
                "UPDATE wadjet_notices SET delivery='dashboard' WHERE uid=%s "
                "AND delivery='pending'",
                (uid,),
            )
        if action == "email-remove":
            db.execute(
                "UPDATE mc_users SET email=null,pending_email=null,verification=null WHERE id=%s",
                (uid,),
            )
        db.execute("UPDATE mc_users SET email_alert=%s WHERE id=%s", (enabled, uid))
        schedule(db, uid)
    else:
        raise HTTPException(404, "Unknown email setting.")
    return {"ok": True}


def dispatch(connection):
    if not ready():
        return
    with connection() as db:
        db.execute("""UPDATE wadjet_notices SET delivery='expired' WHERE delivery='pending'
                    AND due<now()-interval '15 minutes'""")
        row = db.execute("""SELECT n.id,n.message,u.email FROM wadjet_notices n JOIN mc_users u
          ON u.id=n.uid WHERE n.delivery='pending' AND n.due<=now() AND u.email_alert
          AND u.email IS NOT NULL AND NOT u.locked ORDER BY n.due LIMIT 1
          FOR UPDATE OF n,u SKIP LOCKED""").fetchone()
        if not row:
            return
        db.execute("UPDATE wadjet_notices SET delivery='submitting' WHERE id=%s", (row["id"],))
    ok = mail(
        row["email"],
        "Account notification",
        row["message"] + " Open https://wadjet.tech/ for details. Manage email in Dashboard.",
        "wadjet-notice-" + str(row["id"]),
    )
    with connection() as db:
        db.execute(
            "UPDATE wadjet_notices SET delivery=%s WHERE id=%s",
            ("accepted" if ok else "unconfirmed", row["id"]),
        )


async def worker():
    from wadjet_tech.api import accounts

    while True:
        try:
            if ready() and os.getenv("WADJET_ACCOUNTS") == "1":
                await asyncio.to_thread(
                    accounts.initialize, accounts.digest(os.getenv("WADJET_DATABASE_URL", ""))
                )
                await asyncio.to_thread(dispatch, accounts.connection)
        except Exception:
            logger.warning("Notification dispatch unavailable")
        await asyncio.sleep(10)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(worker())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
