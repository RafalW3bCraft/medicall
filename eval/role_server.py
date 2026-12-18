"""Isolated browser-test listener. Requires a disposable loopback WADJET_TEST_DSN."""

import os
import re
import secrets
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import uvicorn
from cryptography.fernet import Fernet
from fastapi import Response

from wadjet_tech.api import alerts, public


def main():
    dsn = os.environ["WADJET_TEST_DSN"]
    if urlsplit(dsn).hostname != "127.0.0.1" or "?" in dsn:
        raise SystemExit("Use disposable loopback PostgreSQL only")
    os.environ.update(
        WADJET_DATABASE_URL=dsn,
        WADJET_ACCOUNTS="1",
        WADJET_PUBLIC_PAGE="1",
        WADJET_WEB_AI="0",
        WADJET_OUTBOUND="1",
        WADJET_VAULT_KEY=Fernet.generate_key().decode(),
        WADJET_ADMIN_USERNAME="",
        WADJET_ADMIN_PASSWORD="",
        WADJET_ADMIN_SETUP=os.environ["WADJET_TEST_SETUP"],
        TWILIO_PUBLIC_ORIGIN="http://127.0.0.1:8181",
        TWILIO_PHONE_NUMBER="+14155550101",
        TWILIO_ACCOUNT_SID="AC" + "0" * 32,
        TWILIO_AUTH_TOKEN=secrets.token_hex(32),
        NVIDIA_API_KEY="false",
        ASSEMBLYAI_API_KEY="false",
        RESEND_API_KEY="false",
    )

    def local_send(self, request, **kwargs):
        host = request.url.host
        if host == "api.twilio.com":
            if request.method == "POST":
                assert b"TimeLimit=10" in request.content
                fields = parse_qs(request.content.decode())
                if fields["To"] == ["+918123456789"]:
                    assert "gracious, ashi as la vida" in fields["Twiml"][0]
                    return httpx.Response(400, json={"code": 21219}, request=request)
                result = {"sid": "CA" + uuid4().hex, "status": "queued"}
            elif request.url.path.endswith("/OutgoingCallerIds.json"):
                result = {
                    "outgoing_caller_ids": [
                        {"phone_number": "+14155550100"},
                        {"phone_number": "+14155550199"},
                    ]
                }
            elif request.url.path.endswith("/IncomingPhoneNumbers.json"):
                result = {"incoming_phone_numbers": []}
            elif "/Calls/" not in request.url.path:
                result = {"type": "Trial", "status": "active"}
            else:
                result = {
                    "duration": "9",
                    "price": "-0.05000",
                    "price_unit": "USD",
                    "sid": request.url.path.split("/")[-1].split(".")[0],
                    "status": "completed",
                }
        elif host == "api.heycall-e.com":
            result = {
                "id": "local",
                "status": "completed",
                "result_status": "available",
                "result": {"acknowledged": True},
            }
        else:
            raise AssertionError("Unexpected network request")
        return httpx.Response(200, json=result, request=request)

    def mail(target, subject, body, key):
        assert target.endswith("@example.invalid")
        if subject == "Verify your email":
            digits = re.search(r"code is ([0-9a-f]+)", body)
            assert digits
            with open(os.environ["WADJET_TEST_MAILBOX"], "w") as out:
                out.write(digits.group(1))
        return True

    httpx.Client.send = local_send
    alerts.mail = mail
    alerts.ready = lambda: True

    @public.app.get("/isolated-check")
    def isolated_check():
        return Response(status_code=204)

    uvicorn.run(public.app, host="127.0.0.1", port=8181, access_log=False)


if __name__ == "__main__":
    main()
