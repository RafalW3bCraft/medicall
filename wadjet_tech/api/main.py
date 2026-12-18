"""
FastAPI application for Wadjet Tech.
"""

from __future__ import annotations

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from wadjet_tech.api.routers import appointments, handoffs, twilio_voice

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))

app = FastAPI(
    title="Wadjet Tech",
    description="Pre-arrival care coordination powered by CALL-E",
    version="0.1.0",
)

if staff_origin := os.getenv("WADJET_STAFF_ORIGIN"):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[staff_origin],
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Authorization"],
    )

app.include_router(twilio_voice.router, tags=["Twilio Voice"])
app.include_router(appointments.router, prefix="/appointments", tags=["appointments"])
app.include_router(handoffs.router, prefix="/handoffs", tags=["handoffs"])


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "wadjet-tech"}
