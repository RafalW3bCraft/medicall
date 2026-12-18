"""Exercise the real ASGI/Twilio protocol and workflow with an offline model endpoint."""

import json
from uuid import uuid4
from xml.etree import ElementTree

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from wadjet_tech.api import store
from wadjet_tech.api.main import app

ORIGIN = "https://voice.example.org"
RELAY = "wss://voice.example.org/twilio/relay"
TOKEN = "test-signing-secret"


def signed(url, params=None):
    return {"X-Twilio-Signature": RequestValidator(TOKEN).compute_signature(url, params or {})}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("TWILIO_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("NVIDIA_API_KEY", "offline-test-key")
    monkeypatch.delenv("NVIDIA_NIM_MODEL", raising=False)
    with TestClient(app) as client:
        yield client


def callback(client, path, fields):
    return client.post(path, data=fields, headers=signed(ORIGIN + path, fields))


@pytest.mark.parametrize(
    "turns,action",
    [
        ([], "document_consent_decline"),
        ([("I can make Monday", "confirm"), ("Nothing new", "no_changes")], "routine_complete"),
        (
            [
                ("Can't do Monday", "reschedule"),
                ("Two works", "take_slot"),
                ("No changes", "no_changes"),
            ],
            "update_appointment_slot",
        ),
        (
            [("Can I move it?", "reschedule"), ("Neither time works", "reception")],
            "route_to_reception_queue",
        ),
        ([("My arm hurts", "concern")], "route_to_nurse_queue"),
        ([("Do I need a prescription?", "concern")], "route_to_nurse_queue"),
        (
            [("Monday works", "confirm"), ("I am done with this demo", "stop")],
            "document_consent_decline",
        ),
        ([("Monday works", "model outage")], "route_to_nurse_queue"),
    ],
)
def test_call_to_disposition(client, monkeypatch, turns, action):
    sid = "CA" + uuid4().hex
    fields = {"CallSid": sid}
    xml = ElementTree.fromstring(callback(client, "/twilio/voice", fields).content)
    relay = xml.find("./Connect/ConversationRelay")
    assert relay.attrib["url"] == RELAY
    assert relay.attrib["reportInputDuringAgentSpeech"] == "speech"
    assert "Say yes or no" in relay.attrib["welcomeGreeting"]
    assert xml.find("Connect").attrib["action"] == ORIGIN + "/twilio/complete"
    model_inputs = []

    async def post(_client, url, **kwargs):
        body = kwargs["json"]
        assert url == "https://integrate.api.nvidia.com/v1/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer offline-test-key"
        assert body["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
        assert body["stream"] is False
        assert body["chat_template_kwargs"]["enable_thinking"] is False
        speech = json.loads(body["messages"][-1]["content"])["answer"]
        model_inputs.append(speech)
        intent = dict(turns)[speech]
        request = httpx.Request("POST", url)
        if intent == "model outage":
            return httpx.Response(503, request=request)
        return httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": {"content": intent}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        ws.send_json({"type": "prompt", "voicePrompt": "yes", "last": False})
        ws.send_json({"type": "interrupt", "utteranceUntilInterrupt": "Welcome"})
        ws.send_json({"type": "prompt", "voicePrompt": "maybe", "last": True})
        assert "Say yes or no" in ws.receive_json()["token"]
        ws.send_json({"type": "prompt", "voicePrompt": "yes" if turns else "no", "last": True})
        for speech, _ in turns:
            assert ws.receive_json()["type"] == "text"
            ws.send_json({"type": "prompt", "last": True, "voicePrompt": speech})
        assert ws.receive_json() == {"type": "end"}

    assert model_inputs == [text for text, _ in turns]
    outcome = client.get("/appointments/" + sid).json()
    assert outcome["state"] == "COMPLETED"
    assert outcome["workflow_action"] == action
    if outcome["disposition"] == "HUMAN_REVIEW":
        handoff = client.get("/handoffs/" + outcome["handoff_id"]).json()
        assert handoff["workflow_action"] == action
        if turns[-1][1] == "concern":
            assert handoff["transcript_excerpt"] == turns[-1][0]
    intake = store.workflows[outcome["workflow_id"]].call_result.intake
    if action == "document_consent_decline":
        assert not intake.consent_given and not intake.patient_reports
        assert not intake.appointment_confirmed
    if action == "update_appointment_slot":
        assert intake.rescheduled_to == store.appointments[sid].alternative_slots[0]
        assert store.appointments[sid].appointment_date == intake.rescheduled_to.date
        assert store.appointments[sid].appointment_time == intake.rescheduled_to.time
    closing = ElementTree.fromstring(callback(client, "/twilio/complete", fields).content)
    assert closing.find("Hangup") is not None
    if turns and turns[-1][1] == "model outage":
        assert "couldn't finish" in closing.findtext("Say")
    else:
        assert "couldn't finish" not in closing.findtext("Say")
    if action == "update_appointment_slot":
        assert "Wednesday" in closing.findtext("Say")
        assert "2:00 PM" in closing.findtext("Say")


def test_invalid_signatures(client):
    fields = {"CallSid": "CA-original"}
    assert client.post("/twilio/voice", data=fields).status_code == 403
    assert (
        client.post(
            "/twilio/complete",
            data={"CallSid": "CA-tampered"},
            headers=signed(ORIGIN + "/twilio/complete", fields),
        ).status_code
        == 403
    )
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/twilio/relay"):
            pass
    for path in ("/twilio/voice", "/twilio/complete"):
        assert (
            client.post(
                path + "?changed=1", data=fields, headers=signed(ORIGIN + path, fields)
            ).status_code
            == 403
        )
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/twilio/relay?changed=1", headers=signed(RELAY)):
            pass


def test_unclear_consent_prompt_repeats_once_and_closes(client):
    sid = "CA" + uuid4().hex
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        ws.send_json({"type": "prompt", "voicePrompt": "Maybe", "last": True})
        assert "Say yes or no" in ws.receive_json()["token"]
        ws.send_json({"type": "prompt", "voicePrompt": "Maybe", "last": True})
        assert ws.receive_json() == {"type": "end"}
    workflow = next(w for w in store.workflows.values() if w.appointment_id == sid)
    assert workflow.handoff_id is None
    assert not workflow.call_result.intake.consent_given


def test_silence_before_consent_reprompts_once_without_intake(client, monkeypatch):
    from wadjet_tech.voice import agent

    async def classify(*_args):
        pytest.fail("A silent caller has not consented to model processing")

    monkeypatch.setattr(agent, "classify", classify)
    monkeypatch.setattr(agent, "PROMPT_TIMEOUT_SECONDS", 0.05)
    sid = "CA" + uuid4().hex
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        assert "Say yes or no" in ws.receive_json()["token"]
        ws.send_json({"type": "prompt", "voicePrompt": "yes", "last": False})
        assert ws.receive_json() == {"type": "end"}
    workflow = next(w for w in store.workflows.values() if w.appointment_id == sid)
    assert workflow.handoff_id is None
    assert not workflow.call_result.intake.consent_given
    assert not workflow.call_result.intake.patient_reports


def test_ambiguous_reschedule_does_not_change_slot_or_claim_completion(client, monkeypatch):
    sid, _ = rehearse_call(
        client,
        monkeypatch,
        [("Move Monday", "reschedule"), ("Maybe", "unclear"), ("Still unsure", "unclear")],
    )
    status = client.get("/appointments/" + sid).json()
    assert status["appointment_time"] == "10:00"
    closing = ElementTree.fromstring(callback(client, "/twilio/complete", {"CallSid": sid}).content)
    assert "couldn't finish" in closing.findtext("Say")


def test_render_assigned_url_drives_signatures_and_twiml(client, monkeypatch):
    render_origin = "https://wadjet-tech-with-assigned-suffix.onrender.com"
    monkeypatch.delenv("TWILIO_PUBLIC_ORIGIN")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", render_origin)
    path = "/twilio/voice"
    fields = {"CallSid": "CA-test"}
    response = client.post(path, data=fields, headers=signed(render_origin + path, fields))
    assert response.status_code == 200
    connect = ElementTree.fromstring(response.content).find("Connect")
    assert connect.attrib["action"] == f"{render_origin}/twilio/complete"
    assert connect.find("ConversationRelay").attrib["url"] == (
        "wss://wadjet-tech-with-assigned-suffix.onrender.com/twilio/relay"
    )
    assert client.post(path, data=fields, headers=signed(ORIGIN + path, fields)).status_code == 403


def test_hangup_and_duplicate_setup(client):
    sid = "CA" + uuid4().hex
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        ws.send_json({"type": "prompt", "voicePrompt": "yes", "last": True})
        assert ws.receive_json()["type"] == "text"
        ws.close()
    assert client.get("/appointments/" + sid).json()["workflow_action"] == "route_to_nurse_queue"
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert sum(r.appointment_id == sid for r in store.workflows.values()) == 1


def rehearse_call(client, monkeypatch, turns, consent="yes"):
    """Fictional inbound call; only the model and telephone media are simulated."""
    sid = "CA" + uuid4().hex
    model_inputs = []

    async def post(_client, url, **kwargs):
        speech = json.loads(kwargs["json"]["messages"][-1]["content"])["answer"]
        model_inputs.append(speech)
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": dict(turns)[speech]}}]},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        ws.send_json({"type": "prompt", "voicePrompt": consent, "last": True})
        for speech, _ in turns:
            reply = ws.receive_json()
            assert reply["type"] == "text"
            ws.send_json({"type": "prompt", "voicePrompt": speech, "last": True})
        assert ws.receive_json() == {"type": "end"}
    return sid, model_inputs


def test_reschedule_closing_matches_saved_slot(client, monkeypatch):
    from wadjet_tech.api.routers import twilio_voice

    make_appointment = twilio_voice.demo_appointment

    def appointment_with_different_offer(sid):
        appointment = make_appointment(sid)
        appointment.alternative_slots[0].time = "15:30"
        appointment.alternative_slots[0].label = "Wednesday at three thirty in the afternoon"
        return appointment

    monkeypatch.setattr(twilio_voice, "demo_appointment", appointment_with_different_offer)
    sid, _ = rehearse_call(
        client,
        monkeypatch,
        [
            ("I can't make Monday", "reschedule"),
            ("Wednesday works", "take_slot"),
            ("No changes", "no_changes"),
        ],
    )
    appointment = store.appointments[sid]
    slot = appointment.alternative_slots[0]
    assert (appointment.appointment_date, appointment.appointment_time) == (slot.date, slot.time)
    status = client.get("/appointments/" + sid).json()
    assert (status["appointment_date"], status["appointment_time"]) == (slot.date, slot.time)
    closing = ElementTree.fromstring(callback(client, "/twilio/complete", {"CallSid": sid}).content)
    assert "Wednesday" in closing.findtext("Say")
    assert "3:30 PM" in closing.findtext("Say")
    assert "two" not in closing.findtext("Say")


def test_interruptions_preserve_turn_and_enable_playback_cutoff(client):
    sid = "CA" + uuid4().hex
    xml = ElementTree.fromstring(callback(client, "/twilio/voice", {"CallSid": sid}).content)
    relay = xml.find("./Connect/ConversationRelay")
    assert relay.attrib["interruptible"] == "speech"
    assert relay.attrib["welcomeGreetingInterruptible"] == "speech"
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        ws.send_json({"type": "prompt", "voicePrompt": "maybe", "last": True})
        reply = ws.receive_json()
        assert reply["interruptible"] is True
        ws.send_json(
            {
                "type": "interrupt",
                "utteranceUntilInterrupt": "May I",
                "durationUntilInterruptMs": 200,
            }
        )
        ws.send_json({"type": "prompt", "voicePrompt": "yes", "last": False})
        ws.send_json({"type": "prompt", "voicePrompt": "no", "last": True})
        # No replay of the interrupted question, nor consent from a partial prompt.
        assert ws.receive_json() == {"type": "end"}
    record = next(r for r in store.workflows.values() if r.appointment_id == sid)
    assert record.policy_decision.workflow_action == "document_consent_decline"


@pytest.mark.parametrize("withdraw", [False, True])
def test_decline_or_withdrawal_saves_no_answers(client, monkeypatch, withdraw):
    turns = [("Move Monday please", "reschedule"), ("Stop", "stop")] if withdraw else []
    sid, model_inputs = rehearse_call(client, monkeypatch, turns, "yes" if withdraw else "no")
    record = next(r for r in store.workflows.values() if r.appointment_id == sid)
    intake = record.call_result.intake
    assert intake.model_dump() == {
        "appointment_confirmed": False,
        "reschedule_requested": False,
        "rescheduled_to": None,
        "patient_reports": [],
        "consent_given": False,
        "call_completed": False,
    }
    assert record.call_result.transcript is None
    assert record.handoff_id is None
    assert not any(h.appointment_id == sid for h in store.handoffs.values())
    assert model_inputs == [speech for speech, intent in turns if intent != "stop"]


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/health",
        "/docs",
        "/openapi.json",
        "/appointments/",
        "/handoffs/",
        "/handoffs/?pending_only=true",
        "/twilio/../handoffs/",
    ],
)
def test_public_listener_hides_private_routes(client, path):
    from wadjet_tech.api.public import app as public_app

    with TestClient(public_app) as public:
        response = public.get(path, headers={"X-Forwarded-For": "127.0.0.1"})
        assert response.status_code == 404
        assert public.post("/appointments/", json={}).status_code == 404
        with pytest.raises(WebSocketDisconnect):
            with public.websocket_connect("/handoffs/", headers=signed(RELAY)):
                pass


def test_public_call_creates_private_verbatim_staff_handoff(client, monkeypatch):
    from wadjet_tech.api.public import app as public_app

    statement = "For this fictional demo, my left wrist has been sore since yesterday."
    with TestClient(public_app) as public:
        assert public.post("/twilio/voice", data={"CallSid": "unsigned"}).status_code == 403
        assert callback(public, "/twilio/voice", {"CallSid": "demo"}).status_code == 200
        sid, _ = rehearse_call(public, monkeypatch, [(statement, "concern")])
        closing = callback(public, "/twilio/complete", {"CallSid": sid})
        assert "staff review" in ElementTree.fromstring(closing.content).findtext("Say")
        assert public.get("/handoffs/?pending_only=true").status_code == 404
    queue = client.get("/handoffs/?pending_only=true").json()
    card = next(item for item in queue if item["appointment_id"] == sid)
    detail = client.get("/handoffs/" + card["id"]).json()
    assert detail["patient_reports"][0]["patient_statement"] == statement
    assert detail["evidence"][0]["patient_statement"] == statement
    assert detail["transcript_excerpt"] == statement


def test_decline_without_provider_client(client, monkeypatch):
    def unavailable(*args, **kwargs):
        raise ImportError("Provider transport unavailable")

    monkeypatch.setattr(httpx, "AsyncClient", unavailable)
    sid = "CA" + uuid4().hex
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        ws.send_json({"type": "prompt", "voicePrompt": "No thanks", "last": True})
        assert ws.receive_json() == {"type": "end"}
    assert (
        client.get("/appointments/" + sid).json()["workflow_action"] == "document_consent_decline"
    )


def test_withdraw_during_outage(client, monkeypatch):
    from wadjet_tech.voice import agent

    inputs = []

    async def offline(_client, _stage, _question, speech):
        inputs.append(speech)
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(agent, "classify", offline)
    sid = "CA" + uuid4().hex
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        ws.send_json({"type": "prompt", "voicePrompt": "yes", "last": True})
        assert ws.receive_json()["type"] == "text"
        ws.send_json({"type": "prompt", "voicePrompt": "Please, stop!", "last": True})
        assert ws.receive_json() == {"type": "end"}
    outcome = client.get("/appointments/" + sid).json()
    assert inputs == []
    assert outcome["workflow_action"] == "document_consent_decline"
    assert outcome["handoff_id"] is None


def test_silence_is_not_an_explicit_refusal(client, monkeypatch):
    from wadjet_tech.voice import agent

    monkeypatch.setattr(agent, "PROMPT_TIMEOUT_SECONDS", 0.05)
    sid = "CA" + uuid4().hex
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        ws.send_json({"type": "setup", "callSid": sid})
        assert ws.receive_json()["type"] == "text"
        assert ws.receive_json()["type"] == "end"
    status = client.get("/appointments/" + sid).json()
    assert status["workflow_action"] == "incomplete_check_in"
    assert status["handoff_id"] is None
    xml = callback(client, "/twilio/complete", {"CallSid": sid})
    assert "couldn't finish" in ElementTree.fromstring(xml.content).findtext("Say")


def test_reject_ambiguous_call_id(client):
    for path in ["/twilio/voice", "/twilio/complete"]:
        fields = {"CallSid": ["CA-first", "CA-second"]}
        signature = signed(ORIGIN + path, {"CallSid": "CA-first"})
        response = client.post(path, data=fields, headers=signature)
        assert response.status_code in {400, 403}


def test_duplicate_relay_while_first_call_is_active(client):
    sid = "CA" + uuid4().hex
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as first:
        first.send_json({"type": "setup", "callSid": sid})
        first.send_json({"type": "prompt", "voicePrompt": "maybe", "last": True})
        assert first.receive_json()["type"] == "text"
        with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as second:
            second.send_json({"type": "setup", "callSid": sid})
            with pytest.raises(WebSocketDisconnect) as closed:
                second.receive_json()
            assert closed.value.code == 1008
        first.send_json({"type": "prompt", "voicePrompt": "no", "last": True})
        assert first.receive_json()["type"] == "end"
    assert sum(w.appointment_id == sid for w in store.workflows.values()) == 1


@pytest.mark.parametrize("path", ["/twilio/voice", "/twilio/complete"])
def test_signed_form_requires_one_call_id(client, path):
    from starlette.datastructures import FormData

    for fields in ({"From": "demo"}, {"CallSid": ""}, {"CallSid": " CA-invalid "}):
        assert callback(client, path, fields).status_code == 400
    repeated = FormData([("CallSid", "CA-first"), ("CallSid", "CA-second")])
    response = client.post(
        path, data={"CallSid": ["CA-first", "CA-second"]}, headers=signed(ORIGIN + path, repeated)
    )
    assert response.status_code == 400


@pytest.mark.parametrize("kind", ["binary", "malformed", "missing"])
def test_malformed_setup_closes_cleanly(client, kind):
    with client.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
        if kind == "binary":
            ws.send_bytes(b"invalid")
        elif kind == "malformed":
            ws.send_text("{")
        else:
            ws.send_json({"type": "setup"})
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 1008


def test_mounted_staff_api_denies_untrusted_browser_origins(client):
    response = client.get("/handoffs/", headers={"Origin": "https://unrelated.example.org"})
    assert "access-control-allow-origin" not in response.headers


def test_signed_callback_has_a_body_limit(client):
    fields = {"CallSid": "CA-test", "extra": "x" * 65536}
    assert callback(client, "/twilio/voice", fields).status_code == 413


def test_unknown_model_label_cannot_change_appointment(client, monkeypatch):
    sid, _ = rehearse_call(
        client, monkeypatch, [("Monday", "take_slot"), ("Wednesday", "update_appointment_slot")]
    )
    status = client.get("/appointments/" + sid).json()
    assert status["appointment_time"] == "10:00"
    assert status["disposition"] == "HUMAN_REVIEW"
    xml = callback(client, "/twilio/complete", {"CallSid": sid})
    assert "couldn't finish" in ElementTree.fromstring(xml.content).findtext("Say")


def test_overlapping_calls_keep_concerns_and_closings_separate(client, monkeypatch):
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    from wadjet_tech.api.public import app as public_app
    from wadjet_tech.voice import agent

    # Hold inference until every call has reached the same question.
    barrier = asyncio.Barrier(6)

    async def classify(_client, stage, _question, speech):
        if stage == "attendance":
            await asyncio.wait_for(barrier.wait(), timeout=5)
            return "concern" if speech.startswith("Concern") else "confirm"
        assert stage == "changes"
        return "no_changes"

    monkeypatch.setattr(agent, "classify", classify)

    def call(index):
        sid = "CA" + uuid4().hex
        fields = {"CallSid": sid}
        concern = f"Concern number {index}" if index % 2 else None
        turns = ["yes", concern] if concern else ["yes", "Monday works", "no changes"]
        assert callback(public, "/twilio/voice", fields).status_code == 200
        with public.websocket_connect("/twilio/relay", headers=signed(RELAY)) as ws:
            ws.send_json({"type": "setup", "callSid": sid})
            for i, speech in enumerate(turns):
                ws.send_json({"type": "prompt", "voicePrompt": speech, "last": True})
                assert ws.receive_json()["type"] == ("end" if i == len(turns) - 1 else "text")
        closing = callback(public, "/twilio/complete", fields)
        assert closing.content == callback(public, "/twilio/complete", fields).content
        assert ("staff review" if concern else "confirmed") in closing.text
        outcome = client.get("/appointments/" + sid).json()
        if concern:
            card = client.get("/handoffs/" + outcome["handoff_id"]).json()
            assert card["appointment_id"] == sid
            assert card["evidence"][0]["patient_statement"] == concern
        else:
            assert outcome["handoff_id"] is None

    with TestClient(public_app) as public, ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(call, range(6)))


def test_public_demo_page_has_an_explicit_public_number(client, monkeypatch):
    from wadjet_tech.api.public import app as public_app

    monkeypatch.setenv("WADJET_PUBLIC_PAGE", "1")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+15550100001")
    monkeypatch.delenv("WADJET_DEMO_NUMBER", raising=False)
    with TestClient(public_app) as public:
        page = public.get("/")
        assert page.status_code == 200
        assert "offline" in page.text
        assert "+15550100001" not in page.text
        assert "offline-test-key" not in page.text
        assert TOKEN not in page.text
        monkeypatch.setenv("WADJET_DEMO_NUMBER", "+15550100002")
        assert "tel:+15550100002" in public.get("/").text
        monkeypatch.delenv("NVIDIA_API_KEY")
        assert "tel:" not in public.get("/").text
        assert public.get("/handoffs/").status_code == 404
        assert public.post("/twilio/voice").status_code == 403


@pytest.mark.parametrize("correction", ["Actually, keep Monday.", "I need a different day"])
def test_correction_discards_the_offer_and_asks_again(client, monkeypatch, correction):
    sid, sent = rehearse_call(
        client,
        monkeypatch,
        [
            ("Move my visit", "reschedule"),
            ("Wednesday is fine", "take_slot"),
            (correction, "reconsider"),
            ("Yes, Monday", "confirm"),
            ("No changes", "no_changes"),
        ],
    )
    if correction.startswith("Actually"):
        assert correction not in sent
    saved = store.appointments[sid]
    assert saved.appointment_time == "10:00"
    assert client.get("/appointments/" + sid).json()["workflow_action"] == "routine_complete"
    closing = callback(client, "/twilio/complete", {"CallSid": sid}).text
    assert "confirmed" in closing and "Wednesday" not in closing


def test_correction_then_withdrawal_never_saves_time(client, monkeypatch):
    sid, sent = rehearse_call(
        client,
        monkeypatch,
        [
            ("Move it", "reschedule"),
            ("Wednesday", "take_slot"),
            ("Go back", "reconsider"),
            ("Please end the call.", "stop"),
        ],
    )
    assert sent == ["Move it", "Wednesday"]
    assert store.appointments[sid].appointment_time == "10:00"
    assert (
        client.get("/appointments/" + sid).json()["workflow_action"] == "document_consent_decline"
    )
