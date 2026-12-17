"""Internet-facing voice endpoints and optional public demo page."""

import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from medicall.api.routers import twilio_voice

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(twilio_voice.router)
PAGE = Path(__file__).with_name("welcome.html").read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
async def welcome() -> HTMLResponse:
    if os.getenv("MEDICALL_PUBLIC_PAGE") != "1":
        raise HTTPException(404)
    # Publish only a number explicitly designated for the public demo.
    number = os.getenv("MEDICALL_DEMO_NUMBER", "").strip()
    contact = '<p class="status">Phone demo currently offline</p>'
    if (
        re.fullmatch(r"\+[1-9][0-9]{6,14}", number)
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        and os.getenv("NVIDIA_API_KEY", "").strip()
    ):
        contact = f'<a class="call" href="tel:{number}">Call {number}</a>'
    return HTMLResponse(
        PAGE.replace("<!-- contact -->", contact),
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'",
        },
    )
