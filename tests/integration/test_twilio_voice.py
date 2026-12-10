"""Exercise the real ASGI/Twilio protocol and workflow with an offline model endpoint."""

import json
from uuid import uuid4
from xml.etree import ElementTree

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from twilio.request_validator import RequestValidator

from medicall.api import store
from medicall.api.main import app

ORIGIN = "https://voice.example.org"
RELAY = "wss://voice.example.org/twilio/relay"
TOKEN = "test-signing-secret"


def signed(url, params=None):
    return {"X-Twilio-Signature": RequestValidator(TOKEN).compute_signature(url, params or {})}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("no_proxy", "*")  # The provider is stubbed entirely in process.
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setenv("TWILIO_PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test-key")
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
        ([("Monday works", "confirm"), ("Please stop", "stop")], "document_consent_decline"),
        ([("Monday works", "model outage")], "route_to_nurse_queue"),
    ],
)
def test_call_to_disposition(client, monkeypatch, turns, action):
    sid = "CA" + uuid4().hex
    fields = {"CallSid": sid}
    xml = ElementTree.fromstring(callback(client, "/twilio/voice", fields).content)
    relay = xml.find("./Connect/ConversationRelay")
    assert relay.attrib["url"] == RELAY
    assert "Say yes or no" in relay.attrib["welcomeGreeting"]
    assert xml.find("Connect").attrib["action"] == ORIGIN + "/twilio/complete"
    model_inputs = []

    async def post(_client, url, **kwargs):
        body = kwargs["json"]
        assert url.endswith("/chat/completions")
        speech = json.loads(body["messages"][-1]["content"])["answer"]
        model_inputs.append(speech)
        intent = dict(turns)[speech]
        request = httpx.Request("POST", url)
        if intent == "model outage":
            return httpx.Response(503, request=request)
        schema = body["response_format"]["json_schema"]["schema"]
        assert intent in schema["properties"]["intent"]["enum"]
        return httpx.Response(
            200,
            request=request,
            json={"choices": [{"message": {"content": json.dumps({"intent": intent})}}]},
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
    closing = ElementTree.fromstring(callback(client, "/twilio/complete", fields).content)
    assert closing.find("Hangup") is not None
    assert "couldn't finish" not in closing.findtext("Say")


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
