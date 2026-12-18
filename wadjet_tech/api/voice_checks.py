"""Owner-only provider checks. No dialing, account changes or outbound verification."""

import os
import re

import httpx
from fastapi import HTTPException

from wadjet_tech.voice.config import configured, credential


def inspect_voice():
    try:
        sid = credential("TWILIO_ACCOUNT_SID")
        auth = (sid, credential("TWILIO_AUTH_TOKEN"))
        sender = credential("TWILIO_PHONE_NUMBER")
    except ValueError:
        raise HTTPException(503, "Configure the Twilio number and account first.") from None
    if not re.fullmatch(r"AC[0-9a-fA-F]{32}", sid) or not re.fullmatch(r"\+[1-9]\d{7,14}", sender):
        raise HTTPException(503, "Check the Twilio number and account format.")
    base = f"https://api.twilio.com/2010-04-01/Accounts/{sid}"

    def get(path, **params):
        try:
            r = httpx.get(base + path, auth=auth, params=params, timeout=5)
            data = r.raise_for_status().json()
            if isinstance(data, dict):
                return data
        except (httpx.HTTPError, ValueError):
            pass
        return {}

    account = get(".json")
    plan = account.get("type")
    active = account.get("status") == "active"
    if not active or plan not in ("Trial", "Full"):
        raise HTTPException(503, "Could not confirm an active Twilio account. Check the Console.")
    numbers = get("/IncomingPhoneNumbers.json", PhoneNumber=sender)
    ids = get("/OutgoingCallerIds.json", PageSize=1000)
    origin = os.getenv("TWILIO_PUBLIC_ORIGIN", "").rstrip("/")
    hook = "unknown"
    for line in numbers.get("incoming_phone_numbers") or []:
        if not isinstance(line, dict) or line.get("phone_number") != sender:
            continue
        matches = (
            origin.startswith("https://")
            and line.get("voice_url") == origin + "/twilio/voice"
            and line.get("voice_method") == "POST"
            and not line.get("voice_application_sid")
            and not line.get("trunk_sid")
        )
        hook = "matched" if matches else "mismatch"
    verified = {
        item["phone_number"]
        for item in ids.get("outgoing_caller_ids") or []
        if isinstance(item, dict) and isinstance(item.get("phone_number"), str)
    }
    return {
        "plan": plan,
        "webhook": hook,
        "lookup": isinstance(ids.get("outgoing_caller_ids"), list),
        "demo": sender == os.getenv("WADJET_DEMO_NUMBER"),
        "model": configured(os.getenv("NVIDIA_API_KEY")),
    }, verified
