"""Server-side routing for a single approved personal destination."""

import json
import math
import os
import re

import httpx

from wadjet_tech.voice.config import credential

PROVIDERS = ("twilio", "calle")


def prices(phone):
    """Operator-supplied all-in USD comparison per 60s, matched by longest prefix."""
    try:
        table = json.loads(os.getenv("WADJET_ROUTE_RATES", "{}"))
        if not phone or not isinstance(table, dict):
            return {}
        prefix = max(
            (k for k in table if re.fullmatch(r"\+[1-9]\d{0,14}", k) and phone.startswith(k)),
            key=len,
            default=None,
        )
        row = table[prefix]
        if all(
            type(row[p]) in (int, float) and math.isfinite(row[p]) and 0 < row[p] < 100
            for p in PROVIDERS
        ):
            return {p: row[p] for p in PROVIDERS}
    except (KeyError, ValueError, TypeError, OverflowError):
        pass
    return {}


def plan(user, platform):
    rates = prices(user["phone"])
    available = []
    if platform and user["credits"] > 0:
        available.append("twilio")
    if user["key_data"]:
        available.append("calle")
    mode = user["route_mode"]
    if mode == "auto" and rates:
        available.sort(key=rates.get)
    elif mode in available:
        available.sort(key=lambda p: p != mode)
    return {"mode": mode, "order": available, "rates": rates}


def empty_platform_balance():
    """Only a confirmed nonpositive balance qualifies. No request sent to Calls."""
    sid = credential("TWILIO_ACCOUNT_SID")
    try:
        res = (
            httpx.get(
                f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Balance.json",
                auth=(sid, credential("TWILIO_AUTH_TOKEN")),
                timeout=4,
            )
            .raise_for_status()
            .json()
        )
        raw = res["balance"]
        if type(raw) not in (str, float, int):
            return False
        value = float(raw)
        return math.isfinite(value) and value <= 0
    except (httpx.HTTPError, KeyError, ValueError, TypeError, OverflowError):
        return False


def insufficient_balance(response):
    if response.status_code not in (400, 402, 403):
        return False
    try:
        return response.json()["error"]["code"] == "insufficient_balance"
    except (KeyError, TypeError, ValueError):
        return False
