"""Twilio-signed voice entry, Conversation Relay socket and spoken call outcome."""

import asyncio
import logging
import os
import time
from datetime import datetime
from urllib.parse import parse_qsl, urlsplit

from fastapi import APIRouter, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from starlette.datastructures import ImmutableMultiDict
from starlette.websockets import WebSocketState
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Connect, VoiceResponse

from wadjet_tech.api import store
from wadjet_tech.engine.coordinator import CoordinationEngine
from wadjet_tech.engine.handoff import HandoffGenerator
from wadjet_tech.voice.agent import GREETING, RelayCall, demo_appointment
from wadjet_tech.voice.config import configured, credential

MAX_FORM_BYTES = 64 * 1024
router = APIRouter(prefix="/twilio")
logger = logging.getLogger(__name__)
CLOSINGS = {
    "routine_complete": "Your demo visit is confirmed.",
    "route_to_reception_queue": "I've added your rescheduling request to the demo reception queue.",
    "route_to_nurse_queue": (
        "I've sent this demo call for staff review. A clinician can answer medical questions."
    ),
    "document_consent_decline": "We'll stop here. No intake answers were saved.",
}
FALLBACK = "We couldn't finish the demo check-in."


def origin() -> str:
    value = (os.getenv("TWILIO_PUBLIC_ORIGIN") or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/")
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.path or parts.query or parts.fragment:
        raise ValueError("Set TWILIO_PUBLIC_ORIGIN to the public HTTPS origin")
    return value


def validator() -> RequestValidator:
    return RequestValidator(credential("TWILIO_AUTH_TOKEN"))


async def signed_call_sid(request: Request) -> str:
    signature = request.headers.get("x-twilio-signature")
    if not signature or request.url.query:
        raise HTTPException(403, "Invalid Twilio request")
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Expected a URL-encoded form")

    # Bound chunked requests too, before collecting or decoding form fields.
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_FORM_BYTES:
            raise HTTPException(413, "Twilio form too large")
        body.extend(chunk)
    try:
        form = ImmutableMultiDict(
            parse_qsl(body.decode(), keep_blank_values=True, max_num_fields=256)
        )
    except ValueError:
        raise HTTPException(400, "Invalid form") from None
    try:
        valid = validator().validate(origin() + request.url.path, form, signature)
    except (KeyError, ValueError):
        raise HTTPException(503, "Twilio configuration is incomplete") from None
    if not valid:
        raise HTTPException(403, "Invalid Twilio request")
    ids = form.getlist("CallSid")
    if len(ids) != 1 or not isinstance(ids[0], str) or not ids[0] or ids[0].strip() != ids[0]:
        raise HTTPException(400, "Expected one CallSid")
    request.state.confirmed = form.getlist("Digits") == ["1"]
    return ids[0]


def acknowledge_message(sid: str):
    from wadjet_tech.api.accounts import connection

    with connection() as db:
        db.execute(
            "UPDATE mc_calls SET status='acknowledged' WHERE remote=%s "
            "AND provider='twilio' AND purpose='message' AND seconds>=20",
            (sid,),
        )


@router.post("/acknowledge")
async def acknowledge(request: Request):
    sid = await signed_call_sid(request)
    if request.state.confirmed and os.getenv("WADJET_ACCOUNTS") == "1":
        await asyncio.to_thread(acknowledge_message, sid)
    response = VoiceResponse()
    response.hangup()
    return Response(str(response), media_type="application/xml")


@router.post("/voice")
async def answer(request: Request):
    await signed_call_sid(request)
    response = VoiceResponse()
    if configured(os.getenv("NVIDIA_API_KEY")):
        connect = Connect(action=origin() + "/twilio/complete", method="POST")
        response.nest(connect)
        connect.conversation_relay(
            url=origin().replace("https://", "wss://", 1) + "/twilio/relay",
            welcome_greeting=GREETING,
            welcome_greeting_interruptible="speech",
            interruptible="speech",
            report_input_during_agent_speech="speech",
        )
    else:
        response.say("The Wadjet Tech demo is temporarily unavailable.")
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
        try:
            async with asyncio.timeout(10):
                setup = await socket.receive_json()
        except (TimeoutError, ValueError, KeyError, TypeError):
            await socket.close(code=1008)
            return
        sid = setup.get("callSid") if isinstance(setup, dict) else None
        if not isinstance(sid, str) or not sid or setup.get("type") != "setup":
            await socket.close(code=1008)
            return
        if sid in store.appointments:
            await socket.close(code=1008)
            return

        appointment = demo_appointment(sid)
        store.appointments[sid] = appointment
        call = RelayCall(socket, appointment)
        engine = CoordinationEngine(
            call,
            store.event_store,
            handoff_generator=HandoffGenerator(store.handoffs),
        )
        record = await engine.run(appointment)
        # Apply only a completed, validated routine reschedule to the shared appointment.
        # Completion TwiML and the private staff API read this same saved date/time.
        if (
            not record.error
            and record.policy_decision
            and record.policy_decision.workflow_action == "update_appointment_slot"
            and record.call_result
            and record.call_result.calle_status == "COMPLETED"
            and record.call_result.intake
            and record.call_result.intake.consent_given
            and record.call_result.intake.call_completed
            and (slot := record.call_result.intake.rescheduled_to)
        ):
            appointment.appointment_date = slot.date
            appointment.appointment_time = slot.time
        store.workflows[record.id] = record
        if socket.client_state == WebSocketState.CONNECTED:
            await socket.send_json({"type": "end"})
            if call.last_prompt_at is not None:
                logger.info(
                    "Relay completion final_prompt_to_end_ms=%d",
                    (time.monotonic() - call.last_prompt_at) * 1000,
                )
    except WebSocketDisconnect:
        pass


@router.post("/complete")
async def complete(request: Request):
    sid = await signed_call_sid(request)
    record = next((r for r in store.workflows.values() if r.appointment_id == sid), None)
    response = VoiceResponse()
    message = FALLBACK
    if (
        record
        and not record.error
        and record.policy_decision
        and not (
            record.call_result
            and record.call_result.calle_status == "FAILED"
            and not record.call_result.transcript
        )
        and (record.handoff_id or record.policy_decision.disposition == "ROUTINE")
    ):
        message = CLOSINGS.get(record.policy_decision.workflow_action, FALLBACK)
        if record.policy_decision.workflow_action == "update_appointment_slot":
            appointment = store.appointments.get(sid)
            if appointment:
                saved = datetime.fromisoformat(
                    f"{appointment.appointment_date}T{appointment.appointment_time}"
                )
                day = f"{saved:%A}, {saved:%B} {saved.day}"
                time = saved.strftime("%I:%M %p").lstrip("0")
                message = f"I've recorded {day} at {time} as your new demo appointment time."
    response.say(message + " Goodbye.")
    response.hangup()
    return Response(str(response), media_type="application/xml")
