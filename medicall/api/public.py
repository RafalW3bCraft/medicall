"""Internet-facing app: only signed Twilio endpoints, with no staff API or docs."""

from fastapi import FastAPI

from medicall.api.routers import twilio_voice

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(twilio_voice.router)
