# ECC security review: Twilio demo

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
- Private app binds to loopback only. Provider config exposes only public port
  8000 over TLS 443; no public port 8001 or unauthenticated staff tunnel.
- Both listeners run in one Python process with workers=1, ignoring inherited
  WEB_CONCURRENCY. Deploy exactly one Machine; no auto-stop or autoscaling.
- Token and model key are required at hosted startup and stored in provider
  secrets. Image/build context exclude .env, Git metadata, local caches and
  token directories. No secret values in artifacts, CLI arguments or logs.
- Signatures use the configured public origin; missing, forged, tampered or
  query-altered requests fail. Never trust forwarded host for verification.
- Explicitly interruptible TwiML and reply tokens preserve Twilio's audio
  cancellation behavior; interim prompts never grant consent.
- Saved appointment date/time and spoken closing agree for changed offers.
- Failed/incomplete calls route to review, not a claimed completed booking.

## Operational limits

In-memory records are erased by restart, deploy, rollback and secret updates.
Provider access and SSH are the staff authentication boundary; do not publish
that listener. Twilio authenticates public traffic; volumetric protection is
provided at the hosting edge. Local simulations do not prove public TLS/WSS,
live OpenAI classification, telephone audio, or actual playback interruption.
The real phone acceptance gate remains open until account access is connected.

Final executed checks and limitations are recorded in verification.md.
