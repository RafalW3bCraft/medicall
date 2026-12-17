"""Check hosted NVIDIA NIM with fictional turns and redact provider errors."""

import asyncio
import os

import httpx

from wadjet_tech.voice.agent import classify

CASES = (
    ("attendance", "Can you make Monday at ten?", "Can I move it to Wednesday?", "reschedule"),
    ("slot", "Can you make Wednesday at two?", "Yes, Wednesday works.", "take_slot"),
    ("changes", "Is there a concern to pass on?", "No changes to report.", "no_changes"),
    ("changes", "Is there a concern to pass on?", "My fictional wrist is sore.", "concern"),
)


async def check() -> int:
    if not os.getenv("NVIDIA_API_KEY", "").strip():
        print("Set NVIDIA_API_KEY in .env and run with --env-file .env.")
        return 1

    async with httpx.AsyncClient(timeout=8) as client:
        for stage, question, speech, expected in CASES:
            try:
                intent = await classify(client, stage, question, speech)
            except httpx.HTTPStatusError as error:
                print(f"NVIDIA NIM returned HTTP {error.response.status_code}.")
                return 1
            except httpx.RequestError:
                print("NVIDIA NIM was unreachable or timed out.")
                return 1
            except (ValueError, KeyError, IndexError, TypeError):
                print("NVIDIA NIM returned an unexpected response format.")
                return 1
            if intent != expected:
                print(f"NVIDIA NIM did not classify the {expected} example as expected.")
                return 1

    print("NVIDIA NIM passed all four fictional intent checks.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))
