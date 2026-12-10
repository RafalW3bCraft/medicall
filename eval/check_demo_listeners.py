"""Offline TCP/WebSocket smoke check of the hosted one-process entrypoint.

Uses explicitly fake credentials, declines consent, and contacts no provider.
Run from the repository root: uv run python -m eval.check_demo_listeners
Ports 8000 and 8001 must be free.
"""

import json
import os
import re
import subprocess
import sys
import time
from uuid import uuid4
from xml.etree import ElementTree

import httpx
from twilio.request_validator import RequestValidator
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

ORIGIN = "https://voice.example.org"
TOKEN = "offline-smoke-signing-token"


def signed(path, fields=None):
    return {
        "X-Twilio-Signature": RequestValidator(TOKEN).compute_signature(ORIGIN + path, fields or {})
    }


def main():
    environment = dict(os.environ)
    environment.update(
        TWILIO_PUBLIC_ORIGIN=ORIGIN,
        TWILIO_AUTH_TOKEN=TOKEN,
        OPENAI_API_KEY="offline-smoke-key-never-sent",
        WEB_CONCURRENCY="8",  # Must still start only one process.
    )
    process = subprocess.Popen(
        [sys.executable, "-m", "medicall.demo_server"],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        with (
            httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as public,
            httpx.Client(base_url="http://127.0.0.1:8001", trust_env=False) as staff,
        ):
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Demo server exited during startup")
                try:
                    if staff.get("/health").status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(0.05)
            else:
                raise RuntimeError("Private listener did not become ready")

            for path in ("/health", "/docs", "/openapi.json", "/appointments/", "/handoffs/"):
                assert public.get(path).status_code == 404, path
            assert public.post("/twilio/voice").status_code == 403
            try:
                with connect("ws://127.0.0.1:8000/twilio/relay", proxy=None):
                    raise AssertionError("Unsigned WebSocket accepted")
            except InvalidStatus as error:
                assert error.response.status_code == 403

            sid = "CA" + uuid4().hex
            fields = {"CallSid": sid}
            response = public.post(
                "/twilio/voice", data=fields, headers=signed("/twilio/voice", fields)
            )
            assert response.status_code == 200
            relay = ElementTree.fromstring(response.content).find("./Connect/ConversationRelay")
            assert relay.attrib["url"] == ORIGIN.replace("https://", "wss://") + "/twilio/relay"
            with connect(
                "ws://127.0.0.1:8000/twilio/relay",
                additional_headers=signed("/twilio/relay"),
                proxy=None,
            ) as socket:
                socket.send(json.dumps({"type": "setup", "callSid": sid}))
                socket.send(json.dumps({"type": "prompt", "voicePrompt": "no", "last": True}))
                assert json.loads(socket.recv()) == {"type": "end"}
            status = staff.get("/appointments/" + sid).json()
            assert status["workflow_action"] == "document_consent_decline"
            assert status["handoff_id"] is None
            closing = public.post(
                "/twilio/complete", data=fields, headers=signed("/twilio/complete", fields)
            )
            assert "No intake answers were saved" in ElementTree.fromstring(
                closing.content
            ).findtext("Say")
            print(
                "PASS: shared TCP state; isolated public routes; signed WS decline."
            )
    finally:
        if process.poll() is None:
            process.terminate()
        stdout, stderr = process.communicate(timeout=15)
    assert process.returncode == 0, "Demo server did not shut down cleanly"
    pids = re.findall(r"Started server process \[(\d+)\]", stderr)
    assert len(pids) == 2 and set(pids) == {str(process.pid)}, "Expected one worker process"
    assert TOKEN not in stdout + stderr
    assert environment["OPENAI_API_KEY"] not in stdout + stderr
    print(
        "PASS: one process with WEB_CONCURRENCY=8; clean shutdown; keys absent from logs."
    )


if __name__ == "__main__":
    main()
