"""Hosting must share one store without publishing staff routes."""

from pathlib import Path

import pytest
import yaml


def test_listener_configuration(monkeypatch):
    from medicall.demo_server import server_configs

    monkeypatch.setenv("WEB_CONCURRENCY", "8")
    public, staff = server_configs()
    assert (public.host, public.port, public.workers) == ("0.0.0.0", 8000, 1)
    assert (staff.host, staff.port, staff.workers) == ("127.0.0.1", 8001, 1)
    assert public.proxy_headers is False and staff.proxy_headers is False
    assert public.access_log is False and staff.access_log is False


@pytest.mark.parametrize("missing", ["TWILIO_AUTH_TOKEN", "NVIDIA_API_KEY", "TWILIO_PUBLIC_ORIGIN"])
def test_hosted_startup_requires_configuration(monkeypatch, missing):
    from medicall.demo_server import validate_environment

    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "offline-signing-token")
    monkeypatch.setenv("NVIDIA_API_KEY", "offline-model-key")
    monkeypatch.setenv("OPENAI_API_KEY", "legacy-key-ignored")
    monkeypatch.setenv("TWILIO_PUBLIC_ORIGIN", "https://voice.example.org")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    monkeypatch.delenv(missing)
    with pytest.raises(ValueError) as failure:
        validate_environment()
    assert "offline-signing-token" not in str(failure.value)
    assert "offline-model-key" not in str(failure.value)


def test_render_blueprint_keeps_one_public_service_and_prompts_for_secrets():
    from medicall.demo_server import server_configs

    config = yaml.safe_load((Path(__file__).parents[2] / "render.yaml").read_text())
    assert len(config["services"]) == 1
    (service,) = config["services"]
    env = {entry["key"]: entry for entry in service["envVars"]}
    public, _ = server_configs()
    assert service["type"] == "web" and service["runtime"] == "docker"
    assert service["branch"] == "twilio-conversation-relay"
    assert service["numInstances"] == 1 and "scaling" not in service
    assert service["autoDeployTrigger"] == "off"
    assert env["PORT"]["value"] == str(public.port)
    assert "OPENAI_API_KEY" not in env
    for name in ("TWILIO_AUTH_TOKEN", "NVIDIA_API_KEY"):
        assert env[name] == {"key": name, "sync": False}


def test_render_secret_file_supplies_only_missing_runtime_keys(tmp_path, monkeypatch):
    from medicall import demo_server

    secrets = tmp_path / "medicall.env"
    secrets.write_text(
        "NVIDIA_API_KEY=offline-nim\nTWILIO_AUTH_TOKEN=offline-fallback\nPORT=1234\n"
    )
    monkeypatch.setattr(demo_server, "RENDER_SECRET_FILE", secrets)
    monkeypatch.setenv("TWILIO_PUBLIC_ORIGIN", "https://voice.example.org")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "explicit-environment-token")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    # Register a restoration for the missing key before the loader sets it.
    monkeypatch.setenv("NVIDIA_API_KEY", "")
    demo_server.validate_environment()
    assert demo_server.os.environ["NVIDIA_API_KEY"] == "offline-nim"
    assert demo_server.os.environ["TWILIO_AUTH_TOKEN"] == "explicit-environment-token"
    assert "PORT" not in demo_server.os.environ
