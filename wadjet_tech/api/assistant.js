"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (text) node.textContent = text;
    return node;
  };
  function icon(name) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg"),
      use = document.createElementNS(ns, "use");
    svg.setAttribute("aria-hidden", "true");
    use.setAttribute("href", "#i-" + name);
    svg.append(use);
    return svg;
  }
  const ai = document.documentElement.dataset.ai === "on";
  const monday = new Date(
    document.documentElement.dataset.monday + "T12:00:00Z",
  );
  const wednesday = new Date(+monday + 2 * 86400000);
  const format = (date, options) =>
    date.toLocaleDateString("en-US", { ...options, timeZone: "UTC" });
  const dateLabel = (date) =>
    format(date, { weekday: "long", month: "short", day: "numeric" }) +
    (date === monday ? " · 10:00 AM" : " · 2:00 PM");
  const log = $("log"),
    input = $("message"),
    choices = $("choices");
  const synth = window.speechSynthesis,
    Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let stage = "consent",
    busy = false,
    pending = null,
    generation = 0,
    lastReply = "",
    moved = false;
  let voice = false,
    listening = null,
    speechId = 0,
    nextListen,
    dictation = false;
  const base = "Your appointment assistant";
  $("mode").textContent = ai ? "AI demo" : "Guided demo";
  $("privacy").textContent = ai
    ? "After consent, free-text answers may go to NVIDIA for matching. Chat history stays in this tab."
    : "Guided replies use local rules. Your typed messages stay in this tab.";
  $("support").textContent = Recognition
    ? "Microphone input available in this browser."
    : "Speech recognition unavailable here. Type a reply or use a suggested answer.";
  $("read").disabled = $("speed").disabled = !synth;
  const prompts = {
    consent:
      "Hi, I’m Mira! I can help you confirm or reschedule your demo visit.\n\n" +
      (ai
        ? "May I use your replies for this demo, including sending free text to NVIDIA for matching?"
        : "May I use your replies for this practice check-in?"),
    attendance: "Can you make your appointment next Monday at 10 AM?",
    slot: "I can offer Wednesday at 2 PM instead. Would that work for you?",
    changes: "Any changes or concerns to share before your demo visit?",
    note: "Type a fictional note for the demo nurse. It stays in this rehearsal. No one will receive it.",
  };
  const suggestions = {
    consent: [
      ["Yes, let’s start", "yes"],
      ["No thanks", "no"],
    ],
    attendance: [
      ["Confirm Monday", "confirm", "date"],
      ["Reschedule", "reschedule", "restart"],
      ["Leave a note", "note"],
    ],
    slot: [
      ["Take Wednesday", "take_slot", "date"],
      ["Another time", "reception"],
    ],
    changes: [
      ["No changes", "no_changes"],
      ["Change time", "reconsider", "restart"],
      ["Leave a note", "note"],
    ],
    note: [
      ["My arm hurts", "concern"],
      ["Go back", "back"],
    ],
    done: [["New check-in", "new", "restart"]],
  };
  let previous;
  function display(text, mine = false) {
    const row = el("div", "message" + (mine ? " me" : ""));
    row.setAttribute("aria-label", mine ? "You" : "Mira");
    if (!mine) {
      const avatar = el("div", "avatar");
      avatar.append(icon("spark"));
      row.append(avatar);
    }
    row.append(el("div", "bubble", text));
    log.append(row);
    log.scrollTop = log.scrollHeight;
  }
  function card(date, status) {
    const row = el("div", "slot");
    const badge = el("div", "date", format(date, { month: "short" }));
    badge.append(el("strong", "", String(date.getUTCDate())));
    const details = el("div", "");
    details.append(
      el("b", "", dateLabel(date)),
      el("small", "", status + " · Wadjet Tech Demo Clinic"),
    );
    row.append(badge, details);
    log.append(row);
  }
  function controls() {
    choices.replaceChildren();
    if (!busy) {
      for (const [title, value, symbol] of suggestions[stage]) {
        const b = el("button", "");
        if (symbol) b.append(icon(symbol));
        b.append(title);
        b.onclick = () => (value === "new" ? reset() : submit(title, value));
        choices.append(b);
      }
    }
    $("voice").disabled = busy && !voice;
    input.disabled = stage === "done" || busy;
    $("send").disabled = input.disabled || !input.value.trim();
    $("dictate").disabled = input.disabled;
    input.placeholder =
      stage === "done"
        ? "Check-in ended"
        : busy
          ? "Mira is replying…"
          : "Message Mira…";
    $("voice").querySelector("span").textContent = voice
      ? "End voice chat"
      : "Start voice chat";
    $("voice").classList.toggle("active", voice);
    $("voice").setAttribute("aria-pressed", String(voice));
    log.scrollTop = log.scrollHeight;
  }
  function respond(
    next,
    text = prompts[next],
    date = null,
    status = "Upcoming",
  ) {
    stage = next;
    lastReply = text;
    display(text);
    if (date) card(date, status);
    controls();
    speak(text);
  }
  function reset() {
    generation++;
    pending?.abort();
    pending = null;
    busy = false;
    moved = false;
    stopAudio();
    input.value = "";
    $("tips").textContent = "";
    log.replaceChildren();
    respond("consent", prompts.consent, monday);
  }
  const normalize = (s) =>
    s
      .toLowerCase()
      .replace(/[’']/g, "")
      .replace(/[^a-z0-9 ]/g, " ")
      .trim()
      .replace(/\s+/g, " ");
  function local(answer) {
    if (
      /^(stop|end|quit|exit|cancel|goodbye|bye|withdraw|i withdraw( my)? consent)( please| now| (the )?(chat|call|demo|check in))?$|^please stop$/.test(
        answer,
      )
    )
      return "stop";
    const yes =
      /^(yes( please| lets start| i agree)?|i agree|sure|ok(ay)?|start|lets start|yep|yeah)$/;
    const no = /^(no( thanks| thank you)?|nope|not now)$/;
    if (stage === "consent")
      return /^(yes( please| lets start| i agree)?|i agree)$/.test(answer)
        ? "yes"
        : no.test(answer)
          ? "no"
          : "unclear";
    if (
      /^(leave a note|note|message|leave a message|i have a concern)$/.test(
        answer,
      )
    )
      return "note";
    if (stage === "note")
      return /^(go )?back$/.test(answer) ? "back" : "concern";
    if (
      /\b(hurt[s]?|pain|sick|medication|medicine|prescription|cough|fever|symptoms?|dizzy|unwell|bleeding|chest|health|headache)\b/.test(
        answer,
      )
    )
      return "concern";
    if (/^(what time|when|what day|show|where)\b/.test(answer)) return "when";
    if (stage === "attendance") {
      if (
        no.test(answer) ||
        /\b(reschedule|cant|cannot|unable|wont|no|move|change|wednesday|different|doesnt|not|another|later|earlier)\b/.test(
          answer,
        )
      )
        return "reschedule";
      if (
        yes.test(answer) ||
        /^(confirm( monday| my appointment)?|monday( works( for me)?| is fine)?|i can( make it| make monday| attend)?|yes i can)$/.test(
          answer,
        )
      )
        return "confirm";
    }
    if (stage === "slot") {
      if (
        no.test(answer) ||
        /\b(no|not|another|later|different|cant|cannot|doesnt|instead|other)\b/.test(
          answer,
        )
      )
        return "reception";
      if (
        yes.test(answer) ||
        /^(take wednesday|wednesday( works( for me)?| is fine)?|that works( for me)?|sounds good|two works|yes that works)$/.test(
          answer,
        )
      )
        return "take_slot";
    }
    if (stage === "changes") {
      if (
        /^(actually )?(keep monday|go back|change (the )?time|i changed my mind|keep (the |my )?original time|monday instead)$/.test(answer)
      )
        return "reconsider";
      if (
        no.test(answer) ||
        /^(no changes?|nothing( new)?|no concerns?|all good|none|im fine|no change in plans)$/.test(
          answer,
        )
      )
        return "no_changes";
      if (yes.test(answer)) return "note";
    }
    return "unclear";
  }
  async function submit(raw, intent) {
    const message = raw.trim().slice(0, 320);
    if (busy || stage === "done" || !message) return;
    cancelListen();
    silence();
    $("tips").textContent = "";
    const typed = document.activeElement === input;
    input.value = "";
    const fallback = intent || local(normalize(message));
    const version = generation;
    if (fallback === "stop" || fallback === "no") {
      log.replaceChildren();
      respond(
        "done",
        "We’ve stopped the demo and cleared this chat. No appointment was changed.",
      );
      return;
    }
    display(message, true);
    let action = fallback;
    if (
      ai &&
      !intent &&
      ["attendance", "slot", "changes"].includes(stage) &&
      fallback === "unclear"
    ) {
      busy = true;
      controls();
      const controller = new AbortController();
      pending = controller;
      const timer = setTimeout(() => controller.abort(), 8000);
      try {
        const r = await fetch("/demo/intent", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: controller.signal,
          body: JSON.stringify({ stage, answer: message, consent: true }),
        });
        if (!r.ok) throw Error();
        action = (await r.json()).intent;
      } catch {
        if (version === generation)
          $("tips").textContent =
            "AI matching is unavailable. Choose a suggested reply.";
      } finally {
        clearTimeout(timer);
      }
      if (version !== generation) return;
      pending = null;
      busy = false;
    }
    switch (action) {
      case "yes":
        respond("attendance");
        break;
      case "reconsider":
        moved = false;
        respond("attendance", "Nothing has been changed. " + prompts.attendance, monday);
        break;
      case "reschedule":
        respond("slot", prompts.slot, wednesday, "Alternative");
        break;
      case "take_slot":
      case "confirm":
        moved = action === "take_slot";
        respond(
          "changes",
          (moved
            ? "Wednesday at 2 PM selected. "
            : "Monday at 10 AM selected. ") + prompts.changes,
        );
        break;
      case "reception":
        respond(
          "done",
          "In this scenario, the reception team would look for another time. Your original visit stays in place. No request was sent.",
        );
        break;
      case "note":
        if (stage !== "note") previous = stage;
        respond("note");
        break;
      case "back":
        respond(previous);
        break;
      case "concern":
        respond(
          "done",
          "Thanks for letting me know. This would go to a nurse for review. This rehearsal doesn’t send messages or provide care.",
        );
        break;
      case "no_changes":
        respond(
          "done",
          moved
            ? "Your demo visit has moved to Wednesday at 2 PM."
            : "You’re confirmed for Monday at 10 AM in this demo.",
          moved ? wednesday : monday,
          moved ? "Rescheduled" : "Confirmed",
        );
        break;
      case "stop":
        log.replaceChildren();
        respond("done", "Demo stopped. This chat has been cleared.");
        break;
      case "when":
        respond(
          stage,
          "Wadjet Tech Demo Clinic. " + prompts[stage],
          stage === "slot" || moved ? wednesday : monday,
          "Demo visit",
        );
        break;
      default:
        respond(stage, "I didn’t catch that. " + prompts[stage]);
    }
    if (typed && !input.disabled) input.focus();
  }
  $("composer").onsubmit = (e) => {
    e.preventDefault();
    submit(input.value);
  };
  input.oninput = () => {
    $("send").disabled = !input.value.trim();
  };
  $("restart").onclick = () => {
    stopAudio();
    $("clear").showModal();
  };
  $("clear-ok").onclick = () => {
    $("clear").close();
    reset();
  };
  for (const b of document.querySelectorAll("[data-open]"))
    b.onclick = () => {
      stopAudio();
      $(b.dataset.open).showModal();
    };
  for (const b of document.querySelectorAll("[data-close]"))
    b.onclick = () => b.closest("dialog").close();
  function silence() {
    speechId++;
    clearTimeout(nextListen);
    synth?.cancel();
    document.body.classList.remove("talking");
    $("agentStatus").textContent = base;
  }
  function cancelListen() {
    const old = listening;
    listening = null;
    old?.abort();
    $("dictate").classList.remove("active");
    $("dictate").setAttribute("aria-label", "Dictate a message");
    document.body.classList.remove("talking");
    $("agentStatus").textContent = base;
  }
  function stopAudio() {
    voice = false;
    silence();
    cancelListen();
    controls();
  }
  function audioError(text) {
    stopAudio();
    $("tips").textContent = text + " You can keep typing.";
  }
  function speak(text) {
    silence();
    if (!voice && !$("read").checked) return;
    if (!synth) return audioError("Spoken replies aren’t supported.");
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-US";
    utterance.rate = Number($("speed").value);
    const id = speechId;
    $("agentStatus").textContent = "Mira is speaking…";
    document.body.classList.add("talking");
    utterance.onend = () => {
      if (id !== speechId) return;
      document.body.classList.remove("talking");
      $("agentStatus").textContent = base;
      if (voice && stage !== "done")
        nextListen = setTimeout(() => listen(false), 220);
      else if (voice) stopAudio();
    };
    utterance.onerror = () => {
      if (id === speechId) audioError("Spoken replies are unavailable.");
    };
    synth.speak(utterance);
  }
  function listen(once) {
    silence();
    cancelListen();
    try {
      const rec = new Recognition();
      listening = rec;
      rec.lang = "en-US";
      rec.continuous = false;
      rec.interimResults = false;
      rec.onresult = (e) => {
        if (listening !== rec) return;
        const text = e.results[0][0].transcript.trim().slice(0, 320);
        cancelListen();
        if (!text) return audioError("No speech detected.");
        if (once) {
          input.value = text;
          input.oninput();
          input.focus();
        } else submit(text);
      };
      rec.onerror = (e) => {
        if (listening === rec)
          audioError(
            e.error === "not-allowed"
              ? "Allow microphone access in your browser."
              : "Speech recognition couldn’t hear you. Try again.",
          );
      };
      rec.onend = () => {
        if (listening === rec) audioError("Listening stopped.");
      };
      $("agentStatus").textContent = "Listening…";
      document.body.classList.add("talking");
      $("dictate").classList.add("active");
      $("dictate").setAttribute("aria-label", "Stop listening");
      rec.start();
    } catch {
      audioError("Microphone unavailable.");
    }
  }
  function openVoice(once) {
    if (voice || listening) {
      stopAudio();
      return;
    }
    if (busy) return;
    silence();
    dictation = once;
    const ok = !!Recognition && (once || !!synth);
    $("voice-title").textContent = once
      ? "Dictate a message"
      : "Browser voice chat";
    $("voice-info").textContent = ok
      ? (once
          ? "Speak one reply and review it before sending. "
          : "Mira will read the prompt, listen and automatically submit your spoken replies. End voice chat at any time. ") +
        "Your browser may send audio to its speech provider. Use made-up details only."
      : "Speech input is unavailable here. Try a browser with speech recognition and microphone permission, or continue by typing.";
    $("allow").hidden = !ok;
    $("speech").showModal();
  }
  $("voice").onclick = () => openVoice(false);
  $("dictate").onclick = () => openVoice(true);
  $("allow").onclick = () => {
    $("speech").close();
    $("tips").textContent = "";
    if (dictation) return listen(true);
    if (stage === "done") reset();
    voice = true;
    controls();
    speak(lastReply);
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopAudio();
  });
  window.addEventListener("pagehide", stopAudio);
  reset();
})();
