# ECC security review: Twilio demo

## December 17 follow-up

Signed callbacks now require URL-encoded forms and a single nonblank CallSid.
The application caps forms at 64 KiB and 256 fields and configures a 64 KiB
WebSocket message limit. The staff API defaults to same-origin browser access.
Loopback and Shell access still protect the staff listener. CORS provides no
per-user authentication. Explicit stop phrases bypass model classification.

The application still retains records without expiry, uses process-local
deduplication and has no per-user staff audit trail. The original outbound
adapter and console summaries can log names and phone details. Use synthetic
data only. See [release checks and scope](verification.md).

## Earlier review

Scope: fictional appointment check-in, public Twilio callbacks and relay,
private staff queue, runtime credentials and single-process deployment.
No real patient data is part of this demo.

## Findings from the fetched head

- Staff and outbound-call routes share the full application. README relies on
  an external proxy allowlist; deploying the app directly exposes them.
  Required change: distinct public app with only the signed Twilio router,
  plus private loopback listener in the same process.
- Selected reschedule slot is retained in intake but not applied to appointment
  metadata; hard-coded closing can disagree with stored state.
  Required change: apply a successfully validated routine reschedule and render
  the closing from the saved date/time.
- Signature checking is present and must remain enabled for POST and WSS.
- Consent uses explicit phrases before any classifier requests. Decline and
  withdrawal must not persist intake answers or create a staff handoff.
- Model output is an enum; the model does not write slots, policy decisions or
  spoken medical advice. Caller concerns are passed to staff.
- Some caller medical terms fail PatientReport schema checks. The existing
  transcript fallback preserves those words for human review; retain it.

## Review criteria for the final implementation

- Public app has no staff, docs, schema or outbound-call routes. Unknown HTTP
  paths and non-Twilio WebSockets are denied. Forwarding headers grant no access.
- The private app binds to loopback. Render publishes public port 8000 over
  HTTPS and WSS. Staff reach port 8001 through the authenticated Render Shell.
- Both listeners run in one Python process with workers=1, ignoring inherited
  WEB_CONCURRENCY. Deploy one manually scaled Render Starter instance.
- Token and model key are required at hosted startup and are entered in the
  Render Dashboard or uploaded with the CLI as a private secret file. Only
  the two expected keys can be loaded from the runtime mount. Explicit
  environment values take precedence. The build context excludes the secret
  file, .env, Git metadata, local caches and token directories.
- Signatures use Render’s assigned URL or the explicit public origin. Missing
  or invalid signatures and altered queries fail. Forwarded hosts are ignored.
- Explicitly interruptible TwiML and reply tokens preserve Twilio's audio
  cancellation behavior. Interim prompts never grant consent or restart the
  silence timer. A caller who has not consented leaves no staff handoff.
- Saved appointment date/time and spoken closing agree for changed offers.
- Failed/incomplete calls route to review, not a claimed completed booking.

## Operational limits

In-memory records are erased by restart, deploy, rollback and secret updates.
Render account access and Shell are the staff authentication boundary.
The public app verifies Twilio signatures. Local simulations do not prove public TLS/WSS,
live NVIDIA NIM classification, telephone audio, or actual playback interruption.
The real phone acceptance gate remains open until account access is connected.

Final executed checks and limitations are recorded in verification.md.
