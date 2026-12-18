# Personal reminders

Wadjet Tech stores one upcoming date and time per account. It does not book appointments, place background calls or deliver clinical messages. Keep medical information out of this service. The public Twilio check-in and private clinic workflow have separate storage and do not use personal accounts.

## Configure a single public listener

Use the Twilio branch, Python 3.13 and `uv sync --frozen`. Serve `wadjet_tech.api.public:app` with one worker behind HTTPS. Set the following in your host's private environment. Never put values in source control, browser JavaScript, issue reports or command history.

| Setting | Purpose |
| --- | --- |
| WADJET_PUBLIC_PAGE and WADJET_ACCOUNTS | Set both to 1 to serve the workspace at / and isolated rehearsal at /practice. |
| TWILIO_PUBLIC_ORIGIN | Exact public HTTPS origin, without a path. Only that origin can use account forms. |
| WADJET_DATABASE_URL | Private PostgreSQL URL. Give this app its own database. The first account request initializes tables under a transaction lock. |
| WADJET_VAULT_KEY | Generate once using `cryptography.fernet.Fernet.generate_key()`. Preserve this key separately from the database. |
| WADJET_ADMIN_SETUP | Generate with `secrets.token_urlsafe(36)`. Claim once through Settings → Owner setup, then remove from hosting. |
| WADJET_OUTBOUND | Set to 1 for platform calls with TWILIO_ACCOUNT_SID, TWILIO_PHONE_NUMBER and TWILIO_AUTH_TOKEN configured. Setting 0 leaves personal CALL-E billing independent. |
| NVIDIA_API_KEY and WADJET_WEB_AI | Optional AI drafting and intent matching require a real key and flag 1. Only send a message after opting in. The telephone classifier has its own switch through the key. |

On Render use the Docker command below for the public listener. The default Docker command instead starts both listeners for a local voice rehearsal with credentials.

```sh
python -m uvicorn wadjet_tech.api.public:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log --no-proxy-headers
```

## Chat and calling

Type “hi” for local help, “balance” for remaining platform attempts or “my calls” for status. Free-form questions can use NVIDIA after opt-in. Up to two previous AI exchanges accompany each question. AI replies have no access to dial or edit data. Clear chat or turn AI off to discard this context. Keep secrets and sensitive information out of prompts.

For a call to another member, both phones must be verified. The recipient opens Settings → Calls from other members, types the caller’s username and grants one call within 24 hours. They can revoke it there. The caller enters the full international number and a message under Voice message or types “Call +14155550123 and say bring the folder”. Only the fixed Twilio script is available for this flow. Reservation consumes permission even if the provider later rejects the call. Changing the recipient’s number clears permission.

Twilio uses the configured service number. A script reads the approved message and ends. When the time allowance is at least 20 seconds and the message is short enough, it also asks the listener to press 1. The signed POST callback at `/twilio/acknowledge` records this separately from completion. Speech duration is estimated. The live provider may cut off playback. The inbound ConversationRelay demo remains separate.

### Provider selection

Settings → Calling preferences controls the suggested route. Automatic compares operator estimates in `WADJET_ROUTE_RATES`, a JSON map keyed by international prefix. Example values below are fictional USD per minute. Configure both prices for each prefix using current all-in estimates. The longest matching prefix wins. Without a valid pair, Automatic offers available platform credits first. This is a comparison, never a quote or spend ceiling.

```json
{"+1":{"twilio":0.18,"calle":0.21}}
```

On calls to your own phone, an optional unchecked box permits a second billing source. Switching is limited to a confirmed zero or negative Twilio balance before dialing or an explicit CALL-E insufficient balance rejection. A failed balance lookup does not trigger fallback. A timeout or unclear submission is never retried automatically. Review Activity and reconcile unknown outcomes with the originating provider before another attempt. CALL-E is prompted to read the message, request confirmation and end. Use scripted Twilio when exact phrasing matters. AssemblyAI handles optional transcription only.

Deploy the application with permission to add columns on first account request. To roll back, redeploy the prior revision and retain additive columns. Reconcile unresolved reservations separately before further tests. Disable platform calling with WADJET_OUTBOUND=0 if required. This leaves personal CALL-E accounts available.

## Use and operate

1. Create a username and strong unique password. Store it in a password manager. There is no password recovery yet. Sessions last 12 hours. No first registrant receives admin rights automatically.
2. Use Settings to save a personal phone number in international format. The owner must check control of the number independently before checking its box in Admin. Changing a number clears approval. Trial accounts may also require verification at Twilio.
3. Try “remind me tomorrow at 2 pm”. Review the local time and save. Use Call me now to review the destination, choose the billing source and consent. Speech recognition depends on browser support and may send audio to the browser vendor.
4. Platform reminder calls speak the saved time and hang up. For a standalone voice message, select Voice message or type “Call me and say bring the blue folder”. The default is three attempts total with a requested 10-second provider cap. This cap does not promise a billing unit. Calls reserve one credit before submission. A definite rejection normally restores it. Check ambiguous attempts against provider logs before manual adjustment. Do not redial automatically.
5. For a conversational reminder, save your personal [CALL-E key](https://docs.heycall-e.com/api-reference/calls) and explicitly choose it at confirmation. CALL-E receives the number, reminder time and task, and may retain audio. Provider billing and duration policies apply. No shared CALL-E fallback is used. Check Activity to refresh execution and acknowledgement status. A completed call alone cannot prove delivery. Remove a key from Settings and revoke it at the provider if compromised.
6. Premium requests are manual. The owner can adjust remaining attempts and seconds, suspend calling, approve Premium, record payment with a receipt reference, or remove a stored key. Only its last four characters are displayed. Card data must stay out of the app. Administrative changes are logged in mc_audit. The dashboard lists up to 500 users with pending requests first.

## Verify and migrate

Use a disposable loopback PostgreSQL instance. Export WADJET_TEST_DSN pointing to it and run `uv run --extra dev pytest -q --cov=wadjet_tech`. Each database test uses an isolated schema. Run `python eval/check_workspace.py` with Playwright and Chromium against a freshly started local listener on 127.0.0.1 port 8181. Set TWILIO_PUBLIC_ORIGIN to http://127.0.0.1:8181 and WADJET_DATABASE_URL to the same disposable DSN. Set both workspace flags to 1, use fresh test-only secrets, and leave outbound and AI off. These tests never require provider credentials.

Before database expiry, select a durable private PostgreSQL destination. Rehearse an encrypted dump and restore with compatible PostgreSQL tools. For cutover, temporarily disable account writes, wait for provider attempts to settle, take a final consistent dump and restore into an empty database. Compare table counts, constraints, sequence positions and audit records. Invalidate sessions on the destination. Keep the vault key unchanged, switch only the private database URL, redeploy, and verify login, saved time, encrypted keys and permission checks before reopening. Keep the source intact for rollback until verification. If writes have resumed, reconcile changes before rolling back.

## Next release priorities

- Have the recipient acknowledge the time by keypress on platform calls and display the outcome separately from carrier status. Test voicemail, silence and interruption.
- Verify phone ownership with expiring challenges. Add recovery, administrator MFA, abuse controls, budget alerts, retention and deletion procedures before broad release.
- For clinics, integrate an authoritative calendar with explicit booking confirmation, an authenticated handoff inbox and a retry policy that checks consent first. Require a separate privacy, regulatory and vendor review before processing patient information.

See [architecture and operations](architecture.md) for owner seeding, password rotation, sessions, notification setup and known service limits. Set ASSEMBLYAI_API_KEY for reviewed voice clips, NVIDIA_API_KEY plus WADJET_VISION_MODEL for date extraction, and RESEND_API_KEY plus WADJET_EMAIL_FROM for verified email. Keep secrets in the private service environment.

## Browser regression tests for operators

Use a fresh disposable PostgreSQL database on 127.0.0.1 with WADJET_TEST_DSN set. Install Playwright for the test runner and Chromium. The fixtures expect port 8181 to be free. To exercise administrative permissions, email verification, billing controls and simulated calls, run these commands from the checkout in a test shell.

```sh
export WADJET_TEST_SETUP="$(python -c 'import secrets;print(secrets.token_urlsafe(36))')"
export WADJET_TEST_MAILBOX="$(mktemp)"
.venv/bin/python -m eval.role_server &
fixture=$!
trap 'kill "$fixture" 2>/dev/null || true; rm -f -- "$WADJET_TEST_MAILBOX"' EXIT
# Once the loopback listener is ready
python eval/check_roles.py
```

The test listener binds only to localhost. It intercepts provider requests in the fixture process and writes a temporary verification code to the test mailbox. It uses synthetic phone numbers and payment references. Never deploy this fixture. Use a separate fresh database for the unmodified workspace browser suite. Optional CHROMIUM_PATH selects an existing Chromium executable.

The live browser sends its session tag with subsequent operations. If another tab changes the signed-in account, private controls are cleared. Reminder edits compare the previously displayed UTC instant. Daylight saving gaps and repeated times require a different choice. Date rendering uses the saved time zone. The bundled time-zone package also supports legacy names sent by browsers.
