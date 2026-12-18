import httpx
import pytest

from wadjet_tech.voice.agent import classify


@pytest.mark.parametrize("output", ["take_slot", "confirm, and change the booking", None])
async def test_nim_output_must_be_a_label_allowed_for_the_current_stage(monkeypatch, output):
    monkeypatch.setenv("NVIDIA_API_KEY", "offline-test-key")

    def respond(_request):
        return httpx.Response(200, json={"choices": [{"message": {"content": output}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await classify(client, "attendance", "Can you make Monday?", "Maybe") == "unclear"
