# Host the fictional Twilio check-in demo

Status: deployment configuration prepared; no live host or phone number verified.
Do not mark PR #1 ready until a real inbound call succeeds.

## Account connections needed

- A Fly.io account/organization with billing enabled, permission to create an app,
  and an authenticated `fly` CLI (`fly auth login`) in the deployment environment.
  No Fly login or hosting connection was available during preparation.
- The Twilio account/subaccount that owns a voice-capable number, permission to
  edit its incoming Voice webhook, and completed Conversation Relay onboarding.
- An OpenAI project with billing/model access for `gpt-4o-mini` (or the model set
  by `OPENAI_MODEL`). Store its key and the owning Twilio account's auth token
  directly in Fly's secret store. Never put secret values in chat, GitHub, build
  arguments, shell command arguments/history, or committed files.

The app needs TWILIO_AUTH_TOKEN at runtime for signature checking; it does not
need the account SID or a number to answer calls. Account access is needed to
configure the number and perform real acceptance tests.

Twilio Voice trial accounts restrict inbound and outbound calls to verified
numbers. Use a verified personal phone for initial testing; upgrade the account
and provision the intended voice number before giving it to arbitrary judges.
See [Twilio Voice trial limits](https://www.twilio.com/docs/usage/trials/try-out-voice).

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
publish or proxy port 8001. Staff access is through authenticated Fly SSH and
loopback HTTP on the running Machine. Do not start a separate staff application
process: it would have an empty, different store.

Twilio signatures are required for both POST webhooks and the WebSocket
handshake. Validation uses the explicitly configured HTTPS origin, not forwarded
host headers. `TWILIO_PUBLIC_ORIGIN` must exactly match the hostname Twilio calls,
without a path, query or trailing slash. There are no query parameters on the
webhook URLs.

## Create the host

The suggested app name `medicall-rafalw3bcraft-demo` in `fly.toml` is a candidate,
not a reserved app or a working hostname. If taken, choose a unique name and edit
both `app` and `TWILIO_PUBLIC_ORIGIN` in `fly.toml` before deploying.

From this branch, after installing the Fly CLI using its official instructions:

```bash
fly auth login
fly apps create medicall-rafalw3bcraft-demo
fly config validate
```

Enter the two secrets in the Fly dashboard's app secret store. Alternatively,
use a local interactive terminal with shell tracing disabled and hidden input;
the values pass through standard input rather than command arguments:

```bash
set +x
read -rsp 'Twilio auth token: ' demo_twilio_token
printf '\n'
read -rsp 'OpenAI API key: ' demo_openai_key
printf '\n'
printf 'TWILIO_AUTH_TOKEN=%s\nOPENAI_API_KEY=%s\n' \
  "$demo_twilio_token" "$demo_openai_key" | fly secrets import --stage
unset demo_twilio_token demo_openai_key
```

Do not run that block in a chat tool or capture the terminal input. Secret names
and presence may be inspected; never print values. No `.env` is copied into the
image. `uv sync --frozen --no-dev --no-editable` installs the lockfile for Python
3.13. The container runs as a non-root user.

```bash
fly deploy --ha=false --strategy immediate
fly scale count 1
fly status
fly machines list
fly secrets list
```

`--ha=false` prevents a spare Machine on first deploy. Confirm exactly one app
Machine exists; keep auto-stop and auto-start disabled. Do not add autoscaling,
extra workers, or a second region. Immediate replacement avoids overlap between
stores but interrupts active calls. Deploy only between calls. Every restart,
secret change, deploy or rollback loses all appointments, workflows and handoffs.

The service offers only TLS port 443. Its TCP health check is internal and needs
no public `/health` endpoint. Confirm a public IPv4/IPv6 address is allocated with
`fly ips list`; if none exists, allocate an IPv6 and shared IPv4 address via
`fly ips allocate-v6` and `fly ips allocate-v4 --shared`.

## Configure the number

Complete [Conversation Relay onboarding](https://www.twilio.com/docs/voice/conversationrelay/onboarding).
In Twilio Console, select the intended number under Active Numbers. Set **A call
comes in** to **Webhook**, method **HTTP POST**:

```text
https://medicall-rafalw3bcraft-demo.fly.dev/twilio/voice
```

That is the exact candidate webhook for the supplied app name. It is not a live
URL until the app is created and deployed. The app generates these endpoints:

```text
wss://medicall-rafalw3bcraft-demo.fly.dev/twilio/relay
https://medicall-rafalw3bcraft-demo.fly.dev/twilio/complete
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
It does not contact Twilio or OpenAI. Ports 8000 and 8001 must be free.

After deployment, an unsigned public POST to `/twilio/voice` must return 403;
`/handoffs/`, `/appointments/`, `/health`, `/docs` and `/openapi.json` must return
404. Unauthenticated WSS to `/twilio/relay` must be denied before acceptance.
These checks test public routing; do not disable signatures to obtain TwiML.

```bash
curl -i -X POST https://medicall-rafalw3bcraft-demo.fly.dev/twilio/voice
curl -i https://medicall-rafalw3bcraft-demo.fly.dev/handoffs/
fly ssh console
```

Inside the running app Machine (not `fly console`, which starts another one):

```bash
python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/health').read().decode())"
```

Check queues privately from that same SSH session using Python's standard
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
   appointment metadata remain. OpenAI must not receive declined speech.
5. Add dated, redacted evidence and the actual public number to the verification
   artifact and PR. Keep the PR a draft until a real call succeeds.

## Rollback

Use `fly releases` to identify the last working image, then
`fly deploy --image <verified-image-reference> --ha=false --strategy immediate`.
Keep one Machine; verify isolation and repeat a fictional phone call after
rollback. Memory resets. Never roll back to an image without public/private
listener isolation. The pre-hosting commit is suitable only for local use.

## References

- [Fly configuration](https://fly.io/docs/reference/configuration/)
- [Fly deploy options](https://fly.io/docs/flyctl/deploy/)
- [Fly app secrets](https://fly.io/docs/apps/secrets/)
- [Twilio ConversationRelay TwiML](https://www.twilio.com/docs/voice/twiml/connect/conversationrelay)
- [Twilio WebSocket messages and interruption](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages)
