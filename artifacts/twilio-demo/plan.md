# Twilio demo execution plan

## December 17 follow-up

Start from the verified PR tree at `19f77df`. Reproduce the baseline, test
refusal without inference, interrupted sessions, failure recovery, malformed
provider events and simultaneous calls. Run the signed listener smoke from a
clean runtime, audit the dependency lock and publish a release decision.
[Results and remaining gates](verification.md) supersede the original baseline.

## Original rollout plan

Date: 2026-12-10 (America/New_York).
Repository: RafalW3bCraft/wadjet-tech, PR #1, twilio-conversation-relay.
Fetched branch and PR head: 5a2abfb5c20d48c915dbeba49cd6803443e06eee.
Initial working tree: clean; no local changes needed stashing.

## ECC skills applied

terminal-ops, github-ops, fastapi-patterns, tdd-workflow,
deployment-patterns, security-review, verification-loop, agent-self-evaluation.
Skill sources: installed ECC plugin 2.2.3, skills/<name>/SKILL.md.
Artifacts: this plan, verification.md, security-review.md, self-evaluation.md;
operator instructions: docs/twilio-deployment.md.
Runner: Python 3.13, uv.lock, pytest (pyproject.toml dev extra).

## Existing flow traced

1. POST /twilio/voice validates the signature against TWILIO_PUBLIC_ORIGIN
   plus the route and rejects query strings. It emits ConversationRelay TwiML
   with interruptible speech and POST /twilio/complete as the action callback.
2. /twilio/relay validates the signed handshake before accepting. A unique
   setup.callSid creates a fictional next-Monday appointment and Wednesday slot.
3. RelayCall implements the coordinator's phone port. Exact consent phrases
   gate all model calls. NVIDIA NIM labels post-consent turns and the app
   checks each label against the current question’s allowed intents.
4. CoordinationEngine records transitions, validates intake, evaluates policy,
   and uses HandoffGenerator(store.handoffs) for review outcomes. Forbidden
   clinical wording remains available in the transcript when schema validation
   rejects a PatientReport.
5. Workflow results live in store.workflows. /twilio/complete validates its
   signature and selects a closing from the saved disposition and handoff.
6. /appointments and /handoffs are currently in the same full FastAPI app.
   They must be reachable only through the private listener for hosting.

## Acceptance and test targets

- Simulated signed inbound call: yes -> move Monday -> accept Wednesday -> no
  changes. Saved appointment and closing must match the selected date/time.
- Simulated signed inbound call: yes -> fictional concern. Private queue detail
  must preserve the caller's words.
- Interrupt event and partial prompt must not advance consent or duplicate
  playback; TwiML and reply tokens must explicitly enable interruption.
  Actual TTS cutoff still requires a real phone.
- Decline and withdrawal must leave no intake answers/transcript/handoff and
  must not send declined answers to NVIDIA NIM.
- Public listener exposes only /twilio/*, including signed WSS, and blocks staff,
  docs, health, spoofed forwarding headers, and other WebSockets.
- One process owns both listeners and the in-memory store. Private listener
  binds only to loopback. Provider publishes only the public port over TLS.
- Render Blueprint with one instance and manual deploys. The locked container
  uses Render’s assigned origin and receives credentials from the dashboard.

## Execution sequence

1. Required baseline: frozen sync, pytest, recorded eval.
2. Add regression tests, run and commit RED evidence.
3. Implement fixes and public/private serving; run and commit GREEN evidence.
4. Add provider configuration, operator runbook, CI and review artifacts.
5. Run final verification, push same branch, update draft PR with actual results.
6. Deploy and verify live calls if account access becomes available; otherwise
   document exact missing account connections. Never infer live acceptance.

## NVIDIA NIM migration plan

1. Keep the consent gate, stage-specific labels and coordinator unchanged.
2. Route classification to NVIDIA’s hosted endpoint. Use Nemotron 3.5 Lightning
   with thinking disabled and a small response limit for the short task.
3. Require `NVIDIA_API_KEY` at startup and in Render. Prepare ignored local
   `.env` fields for the user to fill and support a separate fictional model check.
4. Verify provider request and response handling offline, then check the hosted
   model once the user saves the key. Keep real-phone evidence separate.

## Render CLI and judge call rollout

1. Open the CLI browser authorization for the billing-enabled Render workspace.
   Reuse a service for this repo and branch if one exists. Otherwise create one
   Starter Docker service and upload a private secret file containing only the
   two runtime keys. Deploy the tested SHA with automatic deploys off.
2. Make Conversation Relay forward speech during playback. Give the caller one
   reprompt after silence or unclear input, and finish an incomplete call without
   claiming a booking or a captured concern. Measure the server's reply latency.
3. Check deployed signatures and private routes. Update the selected dedicated paid
   Twilio number after confirming its current routing and saving rollback settings.
4. Run the real-phone acceptance matrix and update PR #1. Keep the DID available
   through the end of judging. The live rollout scope excludes the merge, video,
   and Devpost submission.
