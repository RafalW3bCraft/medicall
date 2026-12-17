# ECC verification and acceptance evidence

## Release decision · December 17, 2026

**Hold public launch and patient use.** The local fictional check-in passes the
checks below. A judge still needs a working number. Prior notes below describe
earlier revisions and account observations.

### Changes verified against PR #1

The starting Git tree matched GitHub commit `19f77df`. The initial suite
passed 84 tests and all 11 recorded scenarios. The separate TCP smoke failed
during refusal because HTTPX constructed a SOCKS client before consent.
The test fixture had masked the missing transport dependency.

- Three new failing checks reproduced provider-dependent refusal, a stop request
  forwarded during an outage, and silence recorded as explicit refusal. The
  client now opens only for a turn requiring inference. Exact withdrawal
  phrases are handled locally. Other phrasing can still use model classification.
  Unanswered consent closes as `incomplete_check_in` without a staff card.
- Five further failures reproduced missing call IDs on both callback routes,
  a binary setup error, browser wildcard access to staff data and an oversized
  form. Both listeners now bound message sizes. The staff app defaults to
  same-origin browser access. Use `MEDICALL_STAFF_ORIGIN` only for a trusted
  separate web client.
- The dependency audit flagged certifi 2026.7.22. The lock now selects
  2026.11.20 and includes HTTPX SOCKS support. The final runtime audit was clean.

### Final local checks

| Check | Result |
| --- | --- |
| Python 3.13, frozen sync, lock check, uv pip check | Passed |
| Source distribution, wheel and clean frozen non-editable runtime without dev dependencies | Passed |
| `pytest -q --cov=medicall --cov-fail-under=80` | 98 passed, 3 optional live CALL-E tests skipped. 84.07% statement coverage, 98% voice agent and 91% Twilio router. One Starlette TestClient deprecation warning |
| `python -m eval.run_eval` | 11 of 11 recorded scenarios |
| `python -m eval.check_demo_listeners` from clean runtime | Real loopback HTTP and WS, signed decline, unsigned denial, private routes, one worker, clean shutdown |
| `pytest -q tests/integration/test_twilio_voice.py -k overlapping` | Six simultaneous ASGI calls synchronized at the same question. Each closing and concern matched its caller |
| Additional local TCP rehearsal | 36 calls in three groups of 12 using a stub classifier. Confirm, reschedule, decline, withdrawal, nurse and reception cases. 12 distinct review cards and 36 identical completion retries |
| Ruff check, targeted formatting, ty check on medicall and git diff check | Passed |
| pip-audit of frozen runtime export | No known vulnerabilities reported after update |
| detect-secrets on tracked source excluding lockfile and video | Three findings reviewed, all synthetic test strings. History outside this snapshot was outside the scan |

### Remaining integration and production work

| Priority | Gate | Acceptance evidence required |
| --- | --- | --- |
| Demo | Render workspace | Recheck billing and GitHub access. Rebuild Docker at this revision, deploy one instance and verify the assigned HTTPS and WSS origin, public route isolation, private Shell and rollback |
| Demo | Twilio | Confirm upgraded owning account, AI/ML addendum and dedicated voice number. Configure POST to the assigned host at `/twilio/voice`. The previous account check found Trial |
| Demo | NVIDIA NIM | Configure the hosted keys and rerun `python -m eval.check_nim` with the configured model. Earlier live inference evidence predates this pass |
| Demo | Telephone acceptance | Run the [call matrix](../../docs/twilio-deployment.md) and compare actual spoken times and private handoffs. Verify audible interruption, refusal and caller silence |
| Production | Storage and delivery | Replace in-memory workflows, events, acknowledgments and deduplication with durable, transactional storage. Exercise restart, restore, repeated callbacks and cross-worker delivery |
| Production | Clinic integration | Verify caller identity before linking a real appointment. Integrate the authoritative scheduling system, slot conflict handling, staff authentication and authorization, and acknowledged routing to a staffed queue |
| Production | Operations and data handling | Define retention, access auditing and log redaction, including legacy CALL-E output. Validate service limits, abuse controls, metrics, alerts, load, failover and recovery. Establish CI for the checks above |

This environment had no deployment credentials, live number configuration,
NIM key or container engine. The service and account status could not be
reconfirmed. Local TCP tests simulated the carrier and inference. They measure
neither public availability nor telephone audio quality. The single-process
store loses its state on restart and grows with call volume.

---


Date: 2026-12-10, America/New_York.
Repo: RafalW3bCraft/medicall. Branch: twilio-conversation-relay. PR: #1 (draft).
Fetched starting head: 5a2abfb5c20d48c915dbeba49cd6803443e06eee; no newer origin
or PR commits existed at fetch. Initial working tree was clean.

## Result

Local verification and live NVIDIA NIM inference PASS. Public hosting and real-phone acceptance NOT PERFORMED.
No deployed webhook or configured demo number was accessible in this session.
Render CLI and Twilio REST authentication passed. The selected Render workspace
has no services, and Blueprint validation returned `need_payment_info` for the
Starter instance. Twilio confirmed the selected number is owned and voice-capable,
but its account is active on a Trial, which blocks Conversation Relay. The current
number routing is a webhook and was left unchanged.
Do not infer live acceptance from passing protocol simulations.

## Implementation and TDD evidence

- Render CLI rollout: the RED checkpoint `d1c288c` produced 10 expected failures
  for missing runtime secret-file support, explicit speech input during playback,
  and the bounded consent reprompt. GREEN includes 84 tests passing and 3 opt-in
  skips. All 11 evals, local TCP/WS isolation, and the live NVIDIA check pass.
  The container starts as UID 10001 with a group-1000 read-only mounted secret
  file. The public handoff path returned 404 and private health returned 200.
  Local checks do not establish Render provisioning, Twilio routing or audible cutoff.
- NVIDIA NIM migration: the original credential and provider contract failed
  ten targeted assertions after the tests were switched to NVIDIA credentials.
  With NIM configured, the full suite passed 80 tests with 3 opt-in live skips.
  Request tests cover the NVIDIA endpoint, Bearer key, model and non-streaming
  request. Invalid intent labels are discarded before policy evaluation.
  Render schema validation and the rebuilt image passed. Image ID
  `1c35cb19242ee83d2f95e16de5e67b467f8b60f952a1c5da17a6a3f9d9038422`.
  `uv run --env-file .env python -m eval.check_nim` is the separate live provider
  check. It passed with the local NVIDIA credential. Real phone checks are pending.
- RED checkpoint `0556c1d` (local evidence commit `8d196cf`, identical tree): new regression tests added before production changes.
  `uv run pytest -q`: **16 failed, 60 passed, 3 skipped**. All 58 pre-existing
  tests passed; two new consent cases also passed. Intended failures covered
  missing hosting isolation/configuration and explicit interruption settings.
  The slot regression showed saved `2026-12-14 10:00` after the caller selected
  `2026-12-16 15:30`, proving the appointment was not updated.
- GREEN checkpoint `6ba21c2` (local evidence commit `f743264`, identical tree): selected routine reschedules update the shared
  appointment; completion TwiML reads its saved date/time. Private appointment
  status exposes those fields. Hosted startup runs public-only Twilio and
  loopback staff apps in the same process with explicit one-worker configs.
  The same `uv run pytest -q` target passed **76 tests, 3 skipped**.
- Final assertion strengthening also checks the default Wednesday 14:00 closing,
  alongside the changed-offer 15:30 regression. Targeted Twilio suite: **23 passed**.
- No dependency changes or lockfile regeneration. No clinical policy changes.
- Render change: the two targeted tests initially failed because `render.yaml`
  was missing and the webhook returned 503 with only `RENDER_EXTERNAL_URL` set.
  Both passed after the Blueprint and assigned-origin support were added.

## Executed verification

| Phase | Exact command or check | Result |
|---|---|---|
| Dependencies | `uv sync --frozen --extra dev` | PASS, 48 packages, uv 0.13.13 / local Python 3.13.5 |
| Full tests | `uv run pytest -q` | PASS, 84 passed, 3 opt-in live CALL-E tests skipped |
| Coverage | `uv run pytest -q --cov=medicall` | PASS, 83% overall (943 statements, 158 missed) |
| Render Blueprint | Validate `render.yaml` using Render's published JSON schema | PASS |
| Render image | Rebuild locked Docker image and run with `RENDER_EXTERNAL_URL` and dummy credentials | PASS, signed POST generates assigned WSS URL and callback, public staff path returns 404, private health responds |
| Twilio protocol | TestClient and local TCP/WS smoke | PASS, including Render-assigned URL signature validation |
| Recorded eval | `uv run python -m eval.run_eval` | PASS before and after changes, 11 passed, 0 failed |
| Lint | `uv run ruff check .` | PASS |
| Formatting | `uv run ruff format --check` on the changed Python files | PASS |
| Syntax | `uv run python -m compileall -q medicall eval` | PASS |
| Static types | No type checker configured in pyproject dev tools | NOT CONFIGURED; syntax is not a type check |
| Package | `uv build --offline` | PASS, sdist and wheel built |
| TCP/WS runtime | `uv run python -m eval.check_demo_listeners` | PASS, real local sockets, one process even with WEB_CONCURRENCY=8, shared store and clean SIGTERM shutdown |
| Container | `docker build --volume /home/victim/.cache/uv:/root/.cache/uv -t medicall-twilio-demo:verified .` | PASS using Docker-compatible Podman 5.4.2; dependency cache reused |
| Container runtime | Run built image with only 127.0.0.1:18000 mapped to public port 8000 and explicitly fake credentials | PASS, Python 3.13.18; UID 10001; private health accessible only inside container |
| Container boundary | HTTP/WS probes against the built image plus `docker exec` private status lookup | PASS, public staff/docs/health 404, unsigned voice 403, signed consent-decline WS completes and private status sees it |
| Container context | Image inspection of /app | PASS, no .env or .git; allowlist build context |
| Secret hygiene | Scoped API key and private-key pattern scan and credential-file check across working-tree files | PASS, no matched values; dummy runtime keys absent from captured server/container logs |
| Diff | `git diff --check`, manual changed-file review | PASS |

One existing dependency warning remains: Starlette deprecates httpx use with its
TestClient in favor of httpx2. The pinned test suite passes; dependency migration
was not required for this demo fix. The three skipped tests deliberately require
CALL-E credentials/phone access and do not verify inbound Twilio calls.
Coverage gaps are primarily the original live CALL-E adapter; the new process
runner is additionally exercised by the separate TCP smoke check and container.

The container base image and uv image are pinned by verified digests in the
Dockerfile. Image built during verification:
`9e3bffcd7911d63c54e319be5878d80ac9e3c5c0f7737f99f52773e482e7bbf3`.

## Live NVIDIA NIM verification

On December 10, 2026 (America/New_York), `uv run --env-file .env python -m eval.check_nim` passed all four fictional prompts with the saved NVIDIA credential and the default Nemotron 3.5 Lightning model.

A second check used local signed HTTP and WebSocket Relay simulation with live NVIDIA inference:

| Check | Observed result |
|---|---|
| Accept consent and reschedule Monday to Wednesday | The private appointment saved Wednesday at 14:00. The closing TwiML said Wednesday at 2:00 PM. |
| Report a fictional concern | The private handoff preserved the exact caller statement. The same public path returned 404. |
| Interrupt a question | The reply advertised interruption. A synthetic interrupt and partial speech event did not advance the turn or cause an extra model request. |
| Decline consent | The workflow finished without intake answers, transcript, handoff, or a model request. |

The NVIDIA API requests were live. Twilio signatures used a local test secret, and WebSocket events came from an ASGI test client. Public Render HTTPS/WSS, the Twilio account token, real phone calls, and audible playback cutoff still need live acceptance.

## Test specification and phone/simulation distinction

| Guarantee | Evidence | Medium | Result |
|---|---|---|---|
| Consent -> move Monday -> accept Wednesday -> no changes saves Wednesday 14:00 and closing says 2:00 PM | `test_call_to_disposition[...update_appointment_slot]` | Signed ASGI/WebSocket simulation with a stubbed model response | PASS |
| Changing the offer to Wednesday 15:30 changes both saved metadata and closing to 3:30 PM | `test_reschedule_closing_matches_saved_slot` | Signed ASGI/WebSocket simulation with a stubbed model response | PASS |
| Fictional concern remains verbatim in private queue detail, evidence and transcript | `test_public_call_creates_private_verbatim_staff_handoff` | Public-app simulation and separate private-app TestClient sharing state | PASS |
| Interruption settings permit cutoff, partial prompt never grants consent, interrupt does not replay a question | `test_interruptions_preserve_turn_and_enable_playback_cutoff` | TwiML and WebSocket event simulation | PASS |
| Initial decline or withdrawal clears all intake answers, no transcript/handoff; no declined consent speech goes to model | `test_decline_or_withdrawal_saves_no_answers` | Signed ASGI/WebSocket simulation | PASS |
| Forged, missing or tampered signatures and altered queries fail | `test_invalid_signatures` and public-app test | HTTP/WebSocket simulation plus real local socket denial | PASS |
| Staff, outbound, docs, health and unrelated WebSockets are unavailable publicly, including with spoofed forwarding headers | `test_public_listener_hides_private_routes` | Public ASGI app plus built-container HTTP probes | PASS |
| Hosted listener configs force workers=1 and bind staff to loopback | `test_listener_configuration`, TCP smoke | Config checks and real local process | PASS |
| Render config selects port 8000 for one service and prompts for runtime credentials | `test_render_blueprint_keeps_one_public_service_and_prompts_for_secrets` | Local Blueprint test | PASS |
| Public TLS/WSS proxy and actual telephone conversation | No deployed account/number connected | Real phone | NOT PERFORMED |
| Audible interruption stops TTS immediately | Needs a real phone and Twilio media service | Real phone | NOT PERFORMED |
| Two real fictional calls match private saved state/queue | Needs hosting, keys and configured number | Real phone | NOT PERFORMED |

Minimal fictional appointment metadata and a consent-declined workflow remain
after refusal; no intake answers are saved. This is distinct from deleting every
workflow record.

## Deployment acceptance and next account steps

Configuration: [render.yaml](../../render.yaml).
Operator runbook: [docs/twilio-deployment.md](../../docs/twilio-deployment.md).

Candidate POST webhook (not reserved or live):
`https://medicall-rafalw3bcraft-demo.onrender.com/twilio/voice`.
Candidate relay: `wss://medicall-rafalw3bcraft-demo.onrender.com/twilio/relay`.
Demo number: **not configured / not available**.

1. Sign in to Render, connect GitHub for this repository, and select the branch
   `twilio-conversation-relay` in the Blueprint creation flow.
2. Enter `TWILIO_AUTH_TOKEN` and `NVIDIA_API_KEY` in the Render Dashboard.
3. Deploy one Starter instance, copy its assigned HTTPS URL, and verify public
   routing and private Shell access. Keep automatic deploys disabled for the demo.
4. Complete Twilio Conversation Relay onboarding and configure the owning
   account's voice number to POST the actual `/twilio/voice` URL. For arbitrary
   judges, remove trial caller restrictions through account upgrade.
5. Make the scripted real calls and interruption/refusal checks in the runbook;
   compare private state, record redacted evidence and the actual public number.
   Leave PR #1 as a draft until a real call succeeds.

The live NVIDIA check used the ignored local `.env`. No credential values were committed or printed. ECC Chrome DevTools could not start because Google Chrome was absent;
no browser-based account changes were made. This does not block local verification.

## Publishing evidence

Native Git push had no GitHub credentials. The connected GitHub app published
the four local commits as an ordered, fast-forward chain on the same branch.
Every uploaded blob and every commit tree was verified against the local Git
object SHA before updating the branch with an expected-head check. The app
assigns commit metadata, so commit IDs differ while their source trees match:

| Local evidence commit | Published counterpart | Stage |
|---|---|---|
| 8d196cf | 0556c1d | RED |
| f743264 | 6ba21c2 | GREEN |
| 0af367e | a76d70c | Hosting and evidence |
| 53728d1 | 10272e3 | Smoke-check formatting |

Original local checkpoints are preserved on the local backup branch
`twilio-demo-ecc-local-checkpoints`. The working branch is synchronized to the
published head after fetching. This publishing note is a subsequent docs-only
commit. PR #1 remains a draft.
