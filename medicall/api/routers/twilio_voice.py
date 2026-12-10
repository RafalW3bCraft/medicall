"""Twilio-signed voice entry, Conversation Relay socket and spoken call outcome."""

import os
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import VoiceResponse

from medicall.api import store
from medicall.engine.coordinator import CoordinationEngine
from medicall.engine.handoff import HandoffGenerator
from medicall.voice.agent import GREETING, RelayCall, demo_appointment

router = APIRouter(prefix="/twilio")
CLOSINGS = {
    "routine_complete": "Your demo visit is confirmed.",
    "update_appointment_slot": "I've recorded Wednesday at two as your new demo appointment time.",
    "route_to_reception_queue": "I've added your rescheduling request to the demo reception queue.",
    "route_to_nurse_queue": (
        "I've sent this demo call for staff review. A clinician can answer medical questions."
    ),
    "document_consent_decline": "We'll stop here. No intake answers were saved.",
}
FALLBACK = "We couldn't finish the demo check-in."


def origin() -> str:
    value = os.getenv("TWILIO_PUBLIC_ORIGIN", "").rstrip("/")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.path or parts.query or parts.fragment:
        raise ValueError("Set TWILIO_PUBLIC_ORIGIN to the public HTTPS origin")
    return value


def validator() -> RequestValidator:
    token = os.environ["TWILIO_AUTH_TOKEN"]
    if not token:
        raise ValueError("Missing Twilio token")
    return RequestValidator(token)


async def signed_form(request: Request):
    form = await request.form()
    try:
        valid = validator().validate(
            origin() + request.url.path, form, request.headers.get("x-twilio-signature", "")
        )
    except (KeyError, ValueError):
        raise HTTPException(503, "Twilio configuration is incomplete") from None
    if not valid or request.url.query:
        raise HTTPException(403, "Invalid Twilio request")
    return form


@router.post("/voice")
async def answer(request: Request):
    await signed_form(request)
    response = VoiceResponse()
    if os.getenv("OPENAI_API_KEY"):
        connect = response.connect(action=origin() + "/twilio/complete", method="POST")
        connect.conversation_relay(
            url=origin().replace("https://", "wss://", 1) + "/twilio/relay",
            welcome_greeting=GREETING,
            interruptible="speech",
        )
    else:
        response.say("The MediCall demo is temporarily unavailable.")
        response.hangup()
    return Response(str(response), media_type="application/xml")


@router.websocket("/relay")
async def relay(socket: WebSocket):
    try:
        url = origin() + socket.url.path
        signature = socket.headers.get("x-twilio-signature", "")
        check = validator()
        valid = any(
            check.validate(u, {}, signature) for u in (url, url.replace("https://", "wss://", 1))
        )
    except (KeyError, ValueError):
        valid = False
    if not valid or socket.url.query:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        setup = await socket.receive_json()
        sid = setup.get("callSid")
        if setup.get("type") != "setup" or not sid or sid in store.appointments:
            await socket.close(code=1008)
            return

        appointment = demo_appointment(sid)
        store.appointments[sid] = appointment
        engine = CoordinationEngine(
            RelayCall(socket, appointment),
            store.event_store,
            handoff_generator=HandoffGenerator(store.handoffs),
        )
        record = await engine.run(appointment)
        store.workflows[record.id] = record
        if socket.client_state == WebSocketState.CONNECTED:
            await socket.send_json({"type": "end"})
    except WebSocketDisconnect:
        pass


@router.post("/complete")
async def complete(request: Request):
    form = await signed_form(request)
    sid = form.get("CallSid")
    record = next((r for r in store.workflows.values() if r.appointment_id == sid), None)
    response = VoiceResponse()
    message = FALLBACK
    if (
        record
        and record.policy_decision
        and (record.handoff_id or record.policy_decision.disposition == "ROUTINE")
    ):
        message = CLOSINGS.get(record.policy_decision.workflow_action, FALLBACK)
    response.say(message + " Goodbye.")
    response.hangup()
    return Response(str(response), media_type="application/xml")
