# Host the fictional Twilio check-in demo

Status: deployment configuration prepared. Confirm the assigned URL and number
in the verification evidence after rollout.
Do not mark PR #1 ready until a real inbound call succeeds.

## Account connections needed

- A billing-enabled Render workspace with permission to create web services
  and a GitHub connection that can read `RafalW3bCraft/medicall`.
- The Twilio account/subaccount that owns a voice-capable number, permission to
  edit its incoming Voice webhook, and completed Conversation Relay onboarding.
- An NVIDIA Build key with access to hosted Nemotron 3.5 Lightning or the
  model set by `NVIDIA_NIM_MODEL`. Store this key and the owning Twilio
  account's auth token in Render. Keep secret values
  out of chat, GitHub, shell arguments, build arguments, and committed files.

The app needs TWILIO_AUTH_TOKEN at runtime for signature checking; it does not
need the account SID or a number to answer calls. Account access is needed to
configure the number and perform real acceptance tests.

Twilio Voice trials restrict calls to verified numbers and block
`<ConversationRelay>`. Use an upgraded account and a dedicated voice-capable
number for both real-phone acceptance and judge access. Verify the chosen number
after upgrading, because Twilio can replace shared trial numbers on upgrade.
See [Twilio Voice trial limits](https://www.twilio.com/docs/usage/trials/try-out-voice#blocked-verbs) and [Twilio trial numbers](https://www.twilio.com/docs/usage/trials#twilio-trial-numbers).

## One process, two listeners

`python -m medicall.demo_server` starts two ASGI listeners in one event loop and
one worker process, sharing `medicall.api.store`:

| Listener | Bind | Surface |
|---|---|---|
| Public | `0.0.0.0:8000` | `/twilio/voice`, `/twilio/relay`, `/twilio/complete` |
| Staff | `127.0.0.1:8001` | Full API, including `/appointments/` and `/handoffs/` |

The public FastAPI app has no docs, OpenAPI, staff, outbound-call or health
routes. Forwarded headers do not grant staff access. The provider publishes only
port 8000, terminating TLS and supporting WebSocket upgrades. It must never
publish or proxy port 8001. Open the service’s authenticated Render Shell to
reach loopback on the running instance. A separate service would have its own
empty store.

Twilio signatures are required for both POST callbacks and the WebSocket
handshake. The app takes its canonical origin from Render’s `RENDER_EXTERNAL_URL`
and ignores forwarded host headers. For a custom domain connected to this same
Render service, set `TWILIO_PUBLIC_ORIGIN` to the exact HTTPS origin Twilio calls.
Supply an origin without a path or query. Keep the webhook URLs query-free.

## Deploy to Render

Use the [official Render CLI](https://render.com/docs/cli). Run `render login`,
authorize in the browser, and select the billing-enabled workspace. Then run:

```bash
render blueprints validate render.yaml
render services --output json
```

Reuse the existing MediCall service if it matches the repo, branch, and Docker
runtime. Confirm one Starter instance, `PORT=8000`, and automatic deploys off.
On an existing service, add missing secrets in **Environment** before deploying.
For a new service, use the following command from the repository root. It
uses the ignored local `.env` and passes only a private file path to the CLI.

```bash
uv run python - <<'PY'
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import dotenv_values

keys = ("TWILIO_AUTH_TOKEN", "NVIDIA_API_KEY")
local = dotenv_values(".env", interpolate=False)
values = {key: (local.get(key) or "").strip() for key in keys}
if any(not re.fullmatch(r"[A-Za-z0-9_-]+", value) for value in values.values()):
    raise SystemExit("Check both credentials in the ignored .env file.")
with TemporaryDirectory(prefix="medicall-render-") as folder:
    path = Path(folder) / "medicall.env"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as secret:
        secret.writelines(f"{key}={value}\n" for key, value in values.items())
    result = subprocess.run(
        ["render", "services", "create", "--name", "medicall-rafalw3bcraft-demo",
         "--type", "web_service", "--runtime", "docker", "--plan", "starter",
         "--num-instances", "1", "--auto-deploy=false", "--env-var", "PORT=8000",
         "--repo", "https://github.com/RafalW3bCraft/medicall",
         "--branch", "twilio-conversation-relay", "--secret-file", f"medicall.env:{path}",
         "--output", "json"],
        capture_output=True, text=True,
    )
if result.returncode != 0:
    raise SystemExit("Render CLI creation failed. Check the workspace and Render Dashboard.")
print("Render accepted creation. Verify the service ID and hostname with render services.")
PY
```

Render mounts `medicall.env` at `/etc/secrets/medicall.env`. The app only reads
the two expected keys and prefers nonempty environment settings. Keep the secret
file out of the image build context. For either provisioning method, deploy the
tested branch SHA and check the running service:

```bash
render deploys create <service-id> --commit <tested-sha> --wait --output text
render services instances <service-id> --output json
render ssh <service-id>
```

Use the SSH connection to the actual service instance. Render Shell in the
dashboard is an alternative if SSH access is unavailable.

### Dashboard alternative

1. In the [Render Dashboard](https://dashboard.render.com/), choose **New →
   Blueprint**, connect GitHub, and select `RafalW3bCraft/medicall`. Choose
   `twilio-conversation-relay` and the root `render.yaml`.
2. In the Blueprint setup, enter `TWILIO_AUTH_TOKEN` and `NVIDIA_API_KEY` in the
   fields marked as secrets. For an existing service, add `NVIDIA_API_KEY` in
   **Environment** before deploying this revision and remove the old OpenAI
   variables from the service. The Dockerfile installs locked dependencies
   without using either credential.
3. Review the plan and deploy. The Blueprint specifies one Starter Docker web
   service named `medicall-rafalw3bcraft-demo`, and routes public HTTPS and WSS
   to port 8000. Starter provides the Shell access needed for private staff
   verification. Render's default TCP health check uses port 8000.
4. Confirm the deploy is **Live**, the linked branch is correct, and there is one
   instance in **Scaling**. Copy the actual HTTPS service URL from the dashboard.
   Render supplies that URL at runtime, so the app can use it even if the
   assigned hostname differs from the service name.

Auto-deploy is disabled for code pushes. Deploy and change settings between
calls, because Render can start a replacement instance during deploy and the
in-memory store clears on restart. Keep manual scaling at one instance.

## Configure the number

Complete [Conversation Relay onboarding](https://www.twilio.com/docs/voice/conversationrelay/onboarding).
For CLI/API configuration, set `TWILIO_ACCOUNT_SID` and `TWILIO_PHONE_NUMBER`
in the ignored local `.env`. Use the owning account's Auth Token and verify
ownership, voice capability, and routing for that exact dedicated number before
applying updates. Save its previous voice URL and method privately for rollback.
An attached TwiML application or SIP trunk can override the number's webhook.

In Twilio Console, select the intended number under Active Numbers. Set **A call
comes in** to **Webhook**, method **HTTP POST**:

```text
https://medicall-rafalw3bcraft-demo.onrender.com/twilio/voice
```

That is the planned webhook for the Blueprint service name. Append
`/twilio/voice` to the actual dashboard URL before saving the Twilio setting.
For this hostname, the app generates these endpoints:

```text
wss://medicall-rafalw3bcraft-demo.onrender.com/twilio/relay
https://medicall-rafalw3bcraft-demo.onrender.com/twilio/complete
```

Use the actual deployed hostname consistently if it differs. Record the actual
E.164 demo number after configuration; no number was accessible during setup.

## Verify isolation and readiness

Before deployment, run the repeatable offline listener check:

```bash
uv run python -m eval.check_demo_listeners
```

It uses fake credentials and a consent-declined call over real local TCP/WS
connections to check isolation, shared state, one process, and clean shutdown.
It does not contact Twilio or NVIDIA. Ports 8000 and 8001 must be free.

To check NVIDIA account access separately, generate an API key from the
[NVIDIA Build page](https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b/build)
and save it as `NVIDIA_API_KEY` in your ignored `.env`. Then run:

```bash
uv run --env-file .env python -m eval.check_nim
```

This sends four fictional examples to the configured NVIDIA model. It checks
reschedule, slot acceptance, no changes, and a fictional concern. A 401 or 403
points to a key or model access issue. A 429 points to a rate or quota limit.
The check requires neither a Twilio token nor a public origin.

After deployment, an unsigned public POST to `/twilio/voice` must return 403;
`/handoffs/`, `/appointments/`, `/health`, `/docs` and `/openapi.json` must return
404. Unauthenticated WSS to `/twilio/relay` must be denied before acceptance.
These checks test public routing; do not disable signatures to obtain TwiML.

```bash
curl -i -X POST https://medicall-rafalw3bcraft-demo.onrender.com/twilio/voice
curl -i https://medicall-rafalw3bcraft-demo.onrender.com/handoffs/
```

In the deployed web service, open **Shell** to reach its running instance:

```bash
python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/health').read().decode())"
```

Check queues privately from that same Render Shell session using Python's standard
library; `curl` is not required in the slim image:

```python
import json
from urllib.request import urlopen
base = 'http://127.0.0.1:8001'
queue = json.load(urlopen(base + '/handoffs/?pending_only=true'))
print(json.dumps(queue, indent=2))
# Pick the fictional call's card, then:
# print(urlopen(base + '/handoffs/' + queue[0]['id']).read().decode())
# print(urlopen(base + '/appointments/' + queue[0]['appointment_id']).read().decode())
```

Use fictional details only. Do not copy real caller data into artifacts or PRs.

## Real phone acceptance (still required)

1. Dial the configured number from a real phone. Accept consent, ask to move
   Monday's visit, accept Wednesday, and say there are no changes. Listen for the
   full closing. Retrieve `/appointments/{CallSid}` through the private listener
   and compare its saved date/time to the spoken Wednesday slot. Locate CallSid
   in Twilio's call record; never publish account tokens or real caller numbers.
2. Dial again, accept consent and say a fictional concern, for example:
   “For this fictional demo, my left wrist has been sore since yesterday.”
   Verify the private queue detail contains exactly these words and the staff
   review closing is spoken. The queue list is compact; open the card detail.
3. During an assistant question, start speaking. Check that audio immediately
   stops and the resulting final turn is processed once. Protocol simulations
   check interruption settings and event handling, not actual acoustic cutoff.
4. On an additional call, decline consent. No appointment answers, transcript or
   staff handoff should exist. A minimal consent-declined workflow and fictional
   appointment metadata remain. NVIDIA NIM must not receive declined speech.
5. Add dated, redacted evidence and the actual public number to the verification
   artifact and PR. Keep the PR a draft until a real call succeeds.

## Rollback

In the Render service’s **Events** page, use **Rollback** on a previously verified
release. Keep one instance and repeat the isolation probes and a fictional call.
The workflow store resets. Only select releases with the public/private listener
split.

## References

- [Render Blueprint setup](https://render.com/docs/infrastructure-as-code)
- [Render environment variables and secrets](https://render.com/docs/configure-environment-variables)
- [Render Shell access](https://render.com/docs/ssh)
- [Render WebSocket support](https://render.com/docs/websocket)
- [Twilio ConversationRelay TwiML](https://www.twilio.com/docs/voice/twiml/connect/conversationrelay)
- [Twilio WebSocket messages and interruption](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages)
