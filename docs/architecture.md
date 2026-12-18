# Wadjet Tech architecture and operating limits

The public service at [wadjet.tech](https://wadjet.tech/) serves a personal reminder workspace. A separate [practice page](https://wadjet.tech/practice) and inbound call flow use fictional data. They do not change personal reminders or real clinic appointments.

```mermaid
flowchart TD
    Browser[Browser] -->|HTTPS and session| Web[Public FastAPI listener]
    Web -->|Accounts, notices and call history| DB[(Private PostgreSQL)]
    Web -->|Approved calls| Voice[Twilio or personal CALL-E]
    Web -->|Opt-in image or command| NIM[NVIDIA NIM]
    Web -->|Opt-in audio| STT[AssemblyAI]
    DB --> Worker[Email dispatcher]
    Worker -->|Verified address only| Mail[Resend]
    Phone[Inbound Twilio call] -->|Signed webhook and WebSocket| Relay[ConversationRelay]
    Relay -->|After consent| NIM
    Relay --> Policy[Deterministic intake rules]
    Policy --> Queue[In-memory review queue]
```

## User lifecycle

1. Register with a username and password. Sign in to receive a secure 12-hour session. Dashboard provides the session count, remote sign-out, password change, notifications and a text report. Changing a password ends all sessions. There is no password recovery yet.
2. Set one future local time and review it. Mira can match commands in the browser. NVIDIA can suggest an action from one consented message, or extract a proposed time from a cropped non-sensitive image. Review every suggestion. No model has authority to change permissions, place a call, establish consent or make a booking.
3. With AssemblyAI configured, record up to twelve seconds, preview the clip and approve transcription. The server requests transcript deletion after processing. External retention depends on provider policy. Browser-native dictation remains separate.
4. Turn on spoken reminders for this tab. The page must remain open, signed in and allowed to play audio. Oral reminders are best effort. No background telephone dialing is scheduled.
5. Enter and verify an email under Dashboard. Delivery requires a Resend key and verified sender. Explicitly enable email to receive generic notices and reminder alerts. Opting out cancels pending messages. Already submitted mail cannot be withdrawn. A provider acceptance does not establish inbox delivery.
6. For an on-demand telephone call, verify your number with the administrator and confirm the destination and payer. A platform call reads a reminder within its configured duration. CALL-E uses your encrypted personal credential and separate billing. Check Activity for the latest status.

## Operations

The active deployment reads WADJET_ settings first and falls back to existing hosting secrets when needed. The operator may seed one owner by setting WADJET_ADMIN_USERNAME and WADJET_ADMIN_PASSWORD before the first account request. Use a generated password. Never reuse a username. No existing user is elevated by matching names. Rotate through Dashboard after first use, then clear the bootstrap variables. When an owner already exists, seeding is skipped.

The owner can approve or suspend calls, adjust quotas, revoke a saved key, record payments, lock or unlock non-owner accounts and end their sessions. Administrative operations create audit records. The owner panel lists up to 500 accounts. API keys are never included in user reports.

The private trial check requires an authenticated administrator, explicit consent, an active Twilio trial, an exact configured destination hash and a matching verified caller ID. It uses one platform attempt, a ten-second maximum and a deterministic call ID to prevent repeated dialing. Disable the test hash after use. This test does not exercise ConversationRelay.

## Delivery guarantees and release gates

The web process polls the database for due emails when configured. It uses row locks, provider idempotency and a fifteen-minute freshness window. Sleeping instances can miss reminders. Uncertain submissions are not automatically repeated. Use an always-on worker, delivery webhooks and backup restoration tests before promising timely delivery. Migrate the temporary database before expiry. Preserve the vault key and test decryption on the destination.

Before clinical use, add recovery and admin MFA, stronger abuse and cost controls, deletion and retention rules, privacy review, verified scheduling, durable staff handoff and monitoring. Run the [telephone acceptance checks](twilio-deployment.md) with fictional details. Keep the number unpublished until actual audio, interruption and outcome tests pass.
