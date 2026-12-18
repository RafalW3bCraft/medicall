# Wadjet Tech | Twilio Voice AI Hackathon · Track 1

**Draft pending a recorded phone test.** Supply the tested phone number and public YouTube link in Devpost before submission. Do not use the earlier CALL-E video as evidence.

## Project description

A caller who cannot make Monday’s visit can ask for another time, then change their mind before the call ends. Wadjet Tech lets callers rehearse that conversation by phone. It asks permission before sending any replies to NVIDIA, offers a specific alternative and reads back the visit time saved in the demo. When a caller raises a concern, the workflow preserves the caller’s words for a fictional nurse review instead of offering medical advice.

Twilio ConversationRelay handles speech recognition, speech playback and interruption events. After consent, a hosted NVIDIA NIM model maps the caller’s answer to a small set of allowed intents. Code validates the result and decides whether to confirm, change the appointment or generate a handoff. The model can select an intent but cannot create a slot. Saying “go back” discards the tentative choice and asks about Monday again. If the caller withdraws, the demo clears the answers and keeps the original appointment. The demo uses fictional visits and keeps appointment state in memory. A restart clears it. No real clinic calendar or staff messaging system is connected.

## What changed during the hackathon

The earlier CALL-E project placed outbound calls. During the Twilio hackathon we added an inbound, signed Twilio webhook, an interactive WebSocket conversation, consent and withdrawal handling, NVIDIA intent classification, spoken outcomes and separate public and private listeners. We added a guided browser rehearsal at [wadjet.tech/practice](https://wadjet.tech/practice) so visitors can explore the flow before calling.

## Judge instructions

1. Dial the verified demo number supplied in Devpost. Use fictional information only. The browser rehearsal is separate from the telephone test.
2. Say “yes”, “I can’t make Monday”, “Wednesday works”, then “no changes”. Listen for Wednesday at 2 PM in the final reply.
3. For a correction test, accept Wednesday, say “Actually, keep Monday”, answer “yes” when asked about Monday, then say “no changes”. Verify that the closing confirms the original visit.
4. In a new call, say “yes”, then “my arm hurts”. Listen for the staff review outcome. In another call, decline consent and verify the check-in ends.
5. See the [Twilio branch](https://github.com/RafalW3bCraft/wadjet-tech/tree/twilio-conversation-relay), [setup instructions](README.md) and [MIT license](LICENSE).

## Architecture

```mermaid
flowchart TD
    Phone[Caller] <--> Twilio[Twilio ConversationRelay]
    Twilio <-->|Signed HTTPS and WSS| App[Public voice listener]
    App <-->|Consented answers and labels| Model[NVIDIA NIM]
    App --> Rules[Workflow and policy]
    Rules --> Store[In-memory appointment and handoff]
    Store --> App
    Store --> Staff[Optional loopback staff API]
```

## What to verify before submitting

- Test the public number from an unrelated phone after the service has been idle. Check that the line answers without a member account.
- Interrupt a spoken question and finish the reply. Check that the agent responds once. Record the delay from the end of speech to audible playback separately from the server timing logs.
- Verify that the spoken time and saved appointment agree for both a completed move and a correction. Check that refusal, silence and withdrawal produce no booking.
- Check the public video and source links while signed out. Provide judge access through February 16, 2027 at 5 PM Pacific.

## Recording plan for the entrant

| Time | Show |
| --- | --- |
| 0:00–0:15 | Open with a real call already connecting. Let viewers hear the agent answer within the first ten seconds. |
| 0:15–1:20 | Keep the phone in frame and explain the missed visit. Let the audience hear permission, an interruption, the new time and the spoken confirmation. |
| 1:20–2:05 | Place a second call with a fictional concern. If the private listener is available, show a sanitized review card with matching words. |
| 2:05–2:35 | Show a refusal and explain the role of Twilio, the model and the policy engine. |
| 2:35–2:45 | Show the public URL and explain how to try it. |

Use English, original footage and permitted assets. Hide account identifiers, tokens, other phone numbers and unrelated notifications. Upload publicly to YouTube, test the link signed out and keep judge access free through February 16, 2027 at 5 PM Pacific. See the [official rules](https://twilio.devpost.com/rules).
