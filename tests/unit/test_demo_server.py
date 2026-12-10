"""Hosting must share one store without publishing staff routes."""

import tomllib
from pathlib import Path

import pytest


def test_listener_configuration(monkeypatch):
    from medicall.demo_server import server_configs

    monkeypatch.setenv("WEB_CONCURRENCY", "8")
    public, staff = server_configs()
    assert (public.host, public.port, public.workers) == ("0.0.0.0", 8000, 1)
    assert (staff.host, staff.port, staff.workers) == ("127.0.0.1", 8001, 1)
    assert public.proxy_headers is False and staff.proxy_headers is False
    assert public.access_log is False and staff.access_log is False


@pytest.mark.parametrize("missing", ["TWILIO_AUTH_TOKEN", "OPENAI_API_KEY", "TWILIO_PUBLIC_ORIGIN"])
def test_hosted_startup_requires_configuration(monkeypatch, missing):
    from medicall.demo_server import validate_environment

    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "offline-signing-token")
    monkeypatch.setenv("OPENAI_API_KEY", "offline-model-key")
    monkeypatch.setenv("TWILIO_PUBLIC_ORIGIN", "https://voice.example.org")
    monkeypatch.delenv(missing)
    with pytest.raises(ValueError) as failure:
        validate_environment()
    assert "offline-signing-token" not in str(failure.value)
    assert "offline-model-key" not in str(failure.value)


def test_provider_exposes_only_tls_on_public_listener():
    config = tomllib.loads((Path(__file__).parents[2] / "fly.toml").read_text())
    assert len(config["services"]) == 1
    service = config["services"][0]
    assert service["internal_port"] == 8000
    assert service["ports"] == [{"port": 443, "handlers": ["tls", "http"]}]
    assert service["auto_stop_machines"] == "off"
    assert service["auto_start_machines"] is False
    assert config["deploy"]["strategy"] == "immediate"
    assert "TWILIO_AUTH_TOKEN" not in config["env"]
    assert "OPENAI_API_KEY" not in config["env"]
