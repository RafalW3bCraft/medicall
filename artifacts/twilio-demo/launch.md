# Track 1 release review · December 17, 2026

**Decision — hold submission and clinical use.** The public browser assistant can be used with synthetic data. The Twilio account was on Trial at review time. The [official rules](https://twilio.devpost.com/rules) require a working phone path. Browser speech alone cannot qualify.

## Verified in this revision

- Public GitHub repository, MIT license file, explicit branch installation instructions and a new English submission draft. GitHub detected MIT on main. The implementation remains on the Twilio branch.
- 124 tests passed with PostgreSQL, 3 optional live CALL-E checks skipped. Coverage was 87.12%. Signed test calls use a mock provider. Placeholder tokens are rejected and a disabled model produces an unavailable greeting.
- Chromium exercised 1366×850, 820×730, 390×844 and 320×640. Consent, rescheduling, refusal, withdrawal, staff-note simulation, local chat isolation and synthetic microphone events passed. No phone audio or real NVIDIA inference was tested by this suite.

- The personal workspace was tested independently in Chromium at desktop and two phone sizes with disposable PostgreSQL accounts. It uses outbound reminders and manual phone verification. It cannot substitute for the interactive judging line.
- The voice webhook was configured and the account AI/ML setting enabled. The trial restriction remains. The live text classifier was tested separately.

## Steps to unlock calling

1. Use the existing Render service. Keep its origin set to https://wadjet.tech and the public page enabled. Do not publish a personal or unverified number. Keep all secret values in the provider environment. The server uses the owning Twilio Auth Token for webhook verification. An API key secret cannot substitute for it.
2. Check eligibility for the Twilio credit request by January 22 at noon Pacific. Upgrade the Twilio trial and verify the active voice number again. Confirm the [AI/ML addendum](https://www.twilio.com/docs/voice/conversationrelay/onboarding) and ConversationRelay availability. Verify that judges can reach the number from the relevant countries. Retest routing after any number change.
3. Supply NVIDIA_API_KEY securely and verify the chosen model using eval.check_nim with fictional inputs. Keep WADJET_WEB_AI false unless opting into additional provider usage for browser replies. The telephone workflow uses the model independently.
4. Verify incoming Voice uses POST https://wadjet.tech/twilio/voice. Confirm signature checks, WebSocket setup, audible interruptions, refusal, reschedule readback and handoff behavior using [the acceptance matrix](../../docs/twilio-deployment.md). Use an always-on instance to avoid idle-start timeouts. A working private listener is needed to inspect handoffs.
5. Publish WADJET_DEMO_NUMBER only after telephone acceptance and authorization. Set the value in international E.164 format with a leading plus. Check the dialer on mobile. Test after idle and from an unrelated phone. Do not use the old CALL-E video.
6. Record a real call and publish the demonstration on YouTube under three minutes. Complete Devpost with the public code URL, description, update history, phone number, video link and testing instructions by January 25, 2027 at 5 PM Pacific. Maintain free unrestricted access until February 16 at 5 PM Pacific. Confirm participant eligibility, asset rights and terms personally before submission.

## Production gaps

Move account storage off temporary PostgreSQL before expiry and verify a restore using the [migration checklist](../../docs/personal-reminders.md). The separate single-process in-memory telephone store loses state and has no cross-worker deduplication. Add persistence, retention limits, restart and restore tests, caller identity verification, authenticated staff access, acknowledged delivery, monitoring, abuse and spend controls, and an authoritative scheduling integration. Complete a privacy and security review with the relevant service providers before handling real health information. No clinical compliance claim is made.

## Live checks after the rename

The public site and PostgreSQL workspace responded. The seeded owner signed in, opened the protected account list and signed out. The expired session received HTTP 401. A single authorized Twilio trial call to a verified destination progressed through queued and in-progress to completed. No recipient number or provider identifier is included here. Carrier completion does not establish that the intended words played.

With a configured NVIDIA key, the live practice endpoint returned the expected labels for rescheduling, accepting the proposed slot, no changes and a fictional concern. These checks do not exercise a telephone conversation. A real ConversationRelay exchange, independently reachable judge line, audio verification, a new public video and final Devpost submission remain outstanding.

The live account assistant matched four commands for activity, reminder lookup, help and calling. An isolated free user received three 10-second attempts, could save and clear an India-time reminder and received HTTP 403 for the admin list. Logout invalidated further account access. The one-time test feature was disabled after the call. The earlier vision endpoint returned HTTP 410. Verify date extraction against a current multimodal endpoint and require manual confirmation before saving. AssemblyAI and Resend remain off pending private configuration.
