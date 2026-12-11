"""One process, public Twilio listener and private loopback staff listener."""

import asyncio
import os
import signal
from contextlib import nullcontext
from pathlib import Path

import uvicorn
from dotenv import dotenv_values

from medicall.api.main import app as staff_app
from medicall.api.public import app as public_app
from medicall.api.routers.twilio_voice import origin

RENDER_SECRET_FILE = Path("/etc/secrets/medicall.env")
REQUIRED_SECRETS = ("TWILIO_AUTH_TOKEN", "NVIDIA_API_KEY")


def validate_environment() -> None:
    origin()
    missing = [name for name in REQUIRED_SECRETS if not os.getenv(name, "").strip()]
    if not missing:
        return
    try:
        mounted = dotenv_values(RENDER_SECRET_FILE, interpolate=False)
    except OSError:
        raise ValueError("Cannot read the Render runtime secret file") from None
    for name in missing:
        value = (mounted.get(name) or "").strip()
        if not value:
            raise ValueError(f"Set {name} through the hosting provider's secret store")
        os.environ[name] = value


def server_configs() -> tuple[uvicorn.Config, uvicorn.Config]:
    options = {
        "workers": 1,
        "proxy_headers": False,
        "access_log": False,
        "log_level": os.getenv("LOG_LEVEL", "info").lower(),
        "timeout_graceful_shutdown": 10,
    }
    return (
        uvicorn.Config(public_app, host="0.0.0.0", port=8000, **options),
        uvicorn.Config(staff_app, host="127.0.0.1", port=8001, **options),
    )


class DemoServer(uvicorn.Server):
    def capture_signals(self):
        # The process handles signals once and shuts down both listeners together.
        return nullcontext()


async def serve() -> None:
    validate_environment()
    servers = [DemoServer(config) for config in server_configs()]
    loop = asyncio.get_running_loop()

    def shutdown():
        for server in servers:
            server.should_exit = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, shutdown)
    tasks = [asyncio.create_task(server.serve()) for server in servers]
    try:
        # If either listener stops, stop its sibling rather than leaving a partial service.
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        shutdown()
        await asyncio.gather(*tasks)
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.remove_signal_handler(sig)


if __name__ == "__main__":
    asyncio.run(serve())
