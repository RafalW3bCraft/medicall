"""One definition of an unset provider credential for all listeners."""

import os


def configured(value: str | None) -> bool:
    return (value or "").strip().casefold() not in {
        "",
        "false",
        "off",
        "none",
        "null",
        "0",
        "placeholder",
        "replace_me",
        "changeme",
    }


def credential(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not configured(value):
        raise ValueError(f"Missing {name}")
    return value
