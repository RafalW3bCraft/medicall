"""Personal reminders, optional practice and signed Twilio sessions."""

import os
import re
import time
from collections import deque
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from wadjet_tech.api import accounts, alerts
from wadjet_tech.api.routers import twilio_voice
from wadjet_tech.voice.agent import classify, demo_appointment
from wadjet_tech.voice.config import configured

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=alerts.lifespan)
app.include_router(twilio_voice.router)
app.include_router(accounts.router)
ROOT = Path(__file__).parent
PAGE = (ROOT / "welcome.html").read_text(encoding="utf-8")
ASSETS = {
    name: (ROOT / name).read_bytes()
    for name in ("assistant.css", "assistant.js", "orb.js", "workspace.css", "workspace.js")
}
QUESTIONS = {
    "attendance": "Can you attend Monday at ten AM?",
    "slot": "Would Wednesday at two PM work?",
    "changes": "Any changes or concerns for this demo visit?",
}
# A shared cap on this single-worker demo, independent of spoofable forwarded IPs.
recent: deque[float] = deque()


def require_page() -> None:
    if os.getenv("WADJET_PUBLIC_PAGE") != "1":
        raise HTTPException(404)


web_ai = accounts.ai_enabled


@app.get("/", response_class=HTMLResponse)
@app.get("/practice", response_class=HTMLResponse)
async def welcome(request: Request) -> HTMLResponse:
    require_page()
    number = os.getenv("WADJET_DEMO_NUMBER", "").strip()
    contact = '<p id="offline">Phone demo currently offline. Try browser voice or chat.</p>'
    if (
        re.fullmatch(r"\+[1-9][0-9]{6,14}", number)
        and configured(os.getenv("TWILIO_AUTH_TOKEN"))
        and configured(os.getenv("NVIDIA_API_KEY"))
    ):
        try:
            twilio_voice.origin()
        except ValueError:
            pass
        else:
            contact = f'<a class="primary" href="tel:{number}">Dial {number}</a>'
    visit = demo_appointment("web")
    page = (
        PAGE.replace("<!-- contact -->", contact)
        .replace("__MONDAY__", str(visit.appointment_date))
        .replace("__AI__", "on" if web_ai() else "off")
    )
    if os.getenv("WADJET_ACCOUNTS") == "1" and request.url.path == "/":
        page = (ROOT / "workspace.html").read_text(encoding="utf-8")
    return HTMLResponse(
        page,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; img-src 'self' data:; media-src blob:; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "Referrer-Policy": "no-referrer",
            "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/assets/{name}")
async def asset(name: str) -> Response:
    require_page()
    if name not in ASSETS:
        raise HTTPException(404)
    return Response(
        ASSETS[name],
        media_type="text/css" if name.endswith(".css") else "text/javascript",
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
    )


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    stage: Literal["attendance", "slot", "changes"]
    answer: str = Field(min_length=1, max_length=320)
    consent: Literal[True]


@app.post("/demo/intent")
async def intent(request: Request):
    """Optional bounded classification. Never returns model prose or writes staff records."""
    require_page()
    if not web_ai():
        raise HTTPException(404)
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415)
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 2048:
            raise HTTPException(413)
        body.extend(chunk)
    try:
        turn = Turn.model_validate_json(body)
    except ValidationError:
        raise HTTPException(400, "Invalid turn") from None
    now = time.monotonic()
    while recent and now - recent[0] >= 3600:
        recent.popleft()
    if len(recent) >= 120 or (len(recent) >= 8 and now - recent[-8] < 60):
        raise HTTPException(429)
    recent.append(now)
    try:
        async with httpx.AsyncClient(timeout=6) as client:
            label = await classify(client, turn.stage, QUESTIONS[turn.stage], turn.answer)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
        raise HTTPException(503, "Use the guided replies") from None
    return {"intent": label}
