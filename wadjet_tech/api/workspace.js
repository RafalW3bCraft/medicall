"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const box = $("content"),
    panel = $("panel"),
    log = $("log"),
    msg = $("message");
  const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zone = deviceZone === "Asia/Calcutta" ? "Asia/Kolkata" : deviceZone;
  const sessionEvents =
    typeof BroadcastChannel === "function"
      ? new BroadcastChannel("wadjet-session")
      : null;
  let sessionEpoch = 0;
  function resetSession(broadcast = true) {
    sessionEpoch++;
    user = null;
    close();
    home();
    if (broadcast) sessionEvents?.postMessage("changed");
  }
  if (sessionEvents)
    sessionEvents.onmessage = () => {
      resetSession(false);
      error("Your account changed in another tab. Reload to continue.");
    };
  let user = null,
    rec = null,
    speak = false,
    active = false;
  const node = (tag, text = "", cls = "") => {
    const n = document.createElement(tag);
    n.textContent = text;
    n.className = cls;
    return n;
  };
  const btn = (title, fn, cls = "secondary") => {
    const b = node("button", title, cls);
    b.type = "button";
    b.onclick = () => guard(fn);
    return b;
  };
  const info = (text, cls = "") => node("p", text, cls);
  function error(text) {
    $(panel.open ? "error" : "tips").textContent = text;
  }
  async function guard(fn) {
    if (active) return;
    active = true;
    box.inert = true;
    $("send").disabled = true;
    document.body.classList.add("working");
    error("");
    try {
      await fn();
    } catch (e) {
      error(e.message || "Please try again.");
    } finally {
      active = false;
      box.inert = false;
      msg.oninput();
      document.body.classList.remove("working");
    }
  }
  async function api(action, data = {}) {
    const epoch = sessionEpoch;
    let r;
    try {
      r = await fetch("/account/" + action, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          ...(user?.session_tag
            ? { "X-Wadjet-Session": user.session_tag }
            : {}),
        },
        body: JSON.stringify(data),
        signal: AbortSignal.timeout(
          ["call", "audio", "image"].includes(action) ? 52000 : 24000,
        ),
      });
    } catch {
      throw Error(
        action === "call"
          ? "Connection lost. Check Activity before calling again."
          : "Connection unavailable. Please try again.",
      );
    }
    const result = await r.json().catch(() => ({}));
    if (epoch !== sessionEpoch)
      throw Error("Your session changed. Reload to continue.");
    if (!r.ok) {
      if (r.status === 401 && user) {
        resetSession(false);
      }
      throw Object.assign(
        Error(result.detail || "Service unavailable. Try again later."),
        { status: r.status },
      );
    }
    return result;
  }
  function close() {
    stopCapture();
    panel.close();
    box.replaceChildren();
    $("error").textContent = "";
  }
  $("close").onclick = close;
  panel.oncancel = () => {
    stopCapture();
    box.replaceChildren();
  };
  function open(title, ...items) {
    stop();
    $("error").textContent = "";
    $("title").textContent = title;
    box.replaceChildren(...items);
    if (!panel.open) {
      panel.showModal();
    } else {
      // The previous control was removed. Announce the new view before its controls.
      $("title").tabIndex = -1;
      $("title").focus({ preventScroll: true });
    }
    panel.scrollTop = 0;
  }
  function field(label, type = "text", value = "", opts = {}) {
    const l = node("label", label, type === "checkbox" ? "check" : "");
    const i = node("input");
    i.type = type;
    if (type === "checkbox") i.checked = value;
    else i.value = value;
    Object.assign(i, opts);
    l.append(i);
    return { l, i };
  }
  function form(label, fn, ...items) {
    const f = node("form");
    f.autocomplete = "off";
    f.onsubmit = (e) => {
      e.preventDefault();
      guard(fn);
    };
    f.append(...items, node("button", label, "primary"));
    return f;
  }
  const section = (title, ...items) => {
    const d = node("details");
    d.append(node("summary", title), ...items);
    return d;
  };
  async function load() {
    user = await api("me");
    sync();
  }
  function sync() {
    $("aiMode").hidden = !user?.ai;
    $("aiMode").textContent = chatConsent ? "AI on" : "AI off";
    $("aiMode").setAttribute("aria-pressed", String(chatConsent));
    $("desk").hidden = !user;
    $("deskInfo").textContent = user
      ? user.approved
        ? "Phone verified"
        : user.phone
          ? "Saved phone pending"
          : "Voice messages"
      : "";
    $("deskCredits").textContent = user
      ? user.credits + (user.credits === 1 ? " credit · " : " credits · ") + user.seconds + "s per call"
      : "";
    if (!user) voiceAccount = null;
    arm();
    $("dash").hidden = !user;
    $("register").hidden = !!user;
    $("sign").textContent = user ? "Sign out" : "Sign in";
    $("account").hidden = $("history").hidden = !user;
    $("admin").hidden = !user?.admin;
    $("mode").textContent = user
      ? user.plan === "premium"
        ? "Premium"
        : user.credits + (user.credits === 1 ? " call left" : " calls left")
      : "Calls & reminders";
  }
  let dueTimer, microphone, voiceAccount;
  function stopCapture() {
    if (microphone) {
      microphone.getTracks().forEach((track) => track.stop());
      microphone = null;
    }
  }
  function arm() {
    clearTimeout(dueTimer);
    if (!user || !user.visit || voiceAccount !== user.id) return;
    const left = Date.parse(user.visit) - Date.now();
    if (left <= 0) return;
    if (left > 2147483000) {
      dueTimer = setTimeout(arm, 2147483000);
      return;
    }
    const expected = user.visit,
      uid = user.id;
    dueTimer = setTimeout(async () => {
      try {
        const now = await api("me");
        if (
          !user ||
          now.id !== uid ||
          now.visit !== expected ||
          voiceAccount !== uid ||
          Date.now() - Date.parse(expected) > 120000
        )
          return;
        const alert = "Your Wadjet Tech reminder is due.";
        display(alert);
        window.speechSynthesis?.speak(new SpeechSynthesisUtterance(alert));
      } catch {
        error("Sign in to refresh your reminder.");
      }
    }, left);
  }
  function report() {
    const lines = [
      "Wadjet Tech · Personal activity report",
      new Date().toLocaleString(),
      "",
      "Account  " + user.username,
      "Routing  " + user.routing.mode,
      "Plan  " + user.plan,
      "Platform allowance  " +
        user.credits +
        (user.credits === 1 ? " attempt left, " : " attempts left, ") +
        user.seconds +
        " seconds each",
      "Reminder  " + (user.visit ? label() + " · " + user.zone : "None"),
      "",
      "Recent calls (up to 15)",
      ...user.calls.map(
        (c) =>
          new Date(c.created).toLocaleString() +
          " · " +
          c.purpose +
          (c.destination_last4 ? " · ••••" + c.destination_last4 : "") +
          " · " +
          (c.fallback_from ? c.fallback_from + " → " : "") +
          c.provider +
          " · " +
          c.status,
      ),
      "",
      "Recent updates (up to 25)",
      ...user.notices.map(
        (n) =>
          new Date(n.due).toLocaleString() +
          " · " +
          n.message +
          " · " +
          n.delivery,
      ),
      "",
      "Provider acceptance does not prove delivery. This is a personal activity summary.",
    ];
    const a = node("a");
    a.download = "wadjet-tech-activity.txt";
    a.href = URL.createObjectURL(
      new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" }),
    );
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }
  function encode(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(Error("Cannot open this file."));
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.readAsDataURL(blob);
    });
  }
  async function scan(file) {
    if (
      !file ||
      file.size > 5000000 ||
      !["image/jpeg", "image/png"].includes(file.type)
    )
      throw Error("Choose a JPEG or PNG up to 5 MB.");
    const img = await createImageBitmap(file);
    const canvas = node("canvas"),
      ratio = Math.min(1, 1024 / Math.max(img.width, img.height));
    canvas.width = Math.round(img.width * ratio);
    canvas.height = Math.round(img.height * ratio);
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    img.close();
    const content = canvas.toDataURL("image/jpeg", 0.78).split(",")[1];
    if (content.length > 530000)
      throw Error("Crop the image to the date and time.");
    const result = await api("image", { content, consent: true });
    if (panel.open) visit(result.visit);
  }
  async function capture() {
    if (!window.MediaRecorder?.isTypeSupported("audio/webm"))
      throw Error("Use a browser with WebM recording or type your request.");
    const uid = user.id;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    if (!panel.open) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    open(
      "Recording a command",
      info("Up to 12 seconds. Stop to preview the clip before sending."),
      btn("Stop recording", () => recorder.stop()),
    );
    microphone = stream;
    const chunks = [];
    let recorder;
    try {
      recorder = new MediaRecorder(stream, {
        mimeType: "audio/webm",
        audioBitsPerSecond: 48000,
      });
    } catch {
      stopCapture();
      close();
      throw Error("Recording unavailable. Type a message instead.");
    }
    recorder.ondataavailable = (e) => chunks.push(e.data);
    recorder.onstop = () => {
      if (microphone !== stream) return;
      stopCapture();
      const blob = new Blob(chunks, { type: "audio/webm" });
      if (!panel.open || user?.id !== uid) return;
      const audio = node("audio");
      audio.controls = true;
      audio.src = URL.createObjectURL(blob);
      panel.addEventListener("close", () => URL.revokeObjectURL(audio.src), {
        once: true,
      });
      open(
        "Review voice command",
        audio,
        info("AssemblyAI will process this audio. Leave out private details."),
        btn(
          "Send clip to AssemblyAI",
          async () => {
            const out = await api("audio", {
              consent: true,
              content: await encode(blob),
            });
            if (!panel.open || user?.id !== uid) return;
            close();
            msg.value = out.text;
            msg.oninput();
            msg.focus();
          },
          "primary",
        ),
      );
    };
    try {
      recorder.start();
    } catch (e) {
      stopCapture();
      throw e;
    }
    setTimeout(() => {
      if (recorder.state === "recording") recorder.stop();
    }, 12000);
  }
  async function dashboard() {
    await load();
    const notices = node("div");
    if (!user.notices.length) notices.append(info("New updates appear here."));
    user.notices.forEach((n) =>
      notices.append(
        info(n.message),
        node("small", new Date(n.due).toLocaleString() + " · " + n.delivery),
      ),
    );
    const email = field(
      "Email address",
      "email",
      user.pending_email || user.email || "",
      { required: true, maxLength: 254 },
    );
    const confirm = field("Verification code", "text", "", {
      required: true,
      maxLength: 10,
    });
    const emailItems = [
      info(user.email ? "Verified · " + user.email : "No verified email yet."),
    ];
    if (user.delivery) {
      emailItems.push(
        form(
          "Email me a verification code",
          async () => {
            const result = await api("email-start", {
              email: email.i.value.trim(),
            });
            if (!result.ok) throw Error(result.message);
            await dashboard();
            $("email-settings").open = true;
          },
          email.l,
        ),
      );
      if (user.pending_email)
        emailItems.push(
          form(
            "Verify email",
            async () => {
              const result = await api("email-confirm", {
                value: confirm.i.value,
              });
              if (!result.ok) throw Error(result.message);
              await dashboard();
              $("email-settings").open = true;
            },
            info(
              "Enter the code sent to " +
                user.pending_email +
                " within ten minutes.",
            ),
            confirm.l,
          ),
        );
    } else
      emailItems.push(
        info("Email delivery is offline. Your updates stay in this dashboard."),
      );
    if (user.email && (user.delivery || user.email_alert))
      emailItems.push(
        info(
          "Receive account updates and a message when a reminder is due. Delivery may be delayed while the service is asleep.",
        ),
        btn(
          user.email_alert ? "Disable email updates" : "Enable email updates",
          async () => {
            await api("email-preference", { enabled: !user.email_alert });
            await dashboard();
          },
        ),
      );
    if (user.email || user.pending_email)
      emailItems.push(
        btn("Remove email", async () => {
          await api("email-remove");
          await dashboard();
        }),
      );
    const emailPanel = section(
      "Email notifications" + (user.email_alert ? " · On" : " · Off"),
      ...emailItems,
    );
    emailPanel.id = "email-settings";
    const voice = field(
      "Speak reminders in this open tab",
      "checkbox",
      voiceAccount === user.id,
      { disabled: !window.speechSynthesis },
    );
    voice.i.onchange = () => {
      voiceAccount = voice.i.checked ? user.id : null;
      if (voice.i.checked)
        speechSynthesis.speak(
          new SpeechSynthesisUtterance("Voice reminders are on for this tab."),
        );
      else window.speechSynthesis?.cancel();
      arm();
    };
    const tools = [
      info(
        "Use a non-sensitive reminder. Every proposed time requires your review.",
      ),
    ];
    if (user.media.audio) tools.push(btn("Record a voice command", capture));
    else
      tools.push(
        info(
          "AssemblyAI transcription is offline. Browser dictation remains available on supported devices.",
        ),
      );
    if (user.media.image) {
      const file = field("Crop to date and time only", "file", "", {
        accept: "image/jpeg,image/png",
        required: true,
      });
      tools.push(
        form("Send image to NVIDIA", () => scan(file.i.files[0]), file.l),
      );
    } else tools.push(info("NVIDIA image assistance is offline."));
    const old = field("Current password", "password", "", {
      required: true,
      autocomplete: "current-password",
    });
    const next = field("New password", "password", "", {
      required: true,
      minLength: 12,
      maxLength: 128,
      autocomplete: "new-password",
    });
    const security = section(
      "Security · " +
        user.sessions +
        " active session" +
        (user.sessions === 1 ? "" : "s"),
      btn("Sign out other sessions", async () => {
        await api("signout-others");
        await dashboard();
      }),
      form(
        "Change password and sign out",
        async () => {
          await api("password", {
            previous: old.i.value,
            replacement: next.i.value,
          });
          resetSession();
          auth();
          error("Password changed. Sign in again on each device.");
        },
        old.l,
        next.l,
      ),
    );
    open(
      "Your dashboard",
      info(
        user.username +
          " · " +
          user.plan +
          " · " +
          user.credits +
          (user.credits === 1 ? " platform call left · " : " platform calls left · ") +
          user.seconds +
          " sec limit",
        "notice",
      ),
      info(
        user.visit ? label() + " · " + user.zone : "You have no reminder yet.",
      ),
      btn(user.visit ? "Change reminder" : "Add reminder", visit, "primary"),
      btn("Phone and billing", settings),
      voice.l,
      node(
        "small",
        "Keep this tab open and signed in. A spoken alert uses this device only.",
      ),
      emailPanel,
      section("Voice and image input", ...tools),
      security,
      section("Notifications · " + user.notices.length, notices),
      btn("Download activity report", report),
    );
  }
  $("dash").onclick = () => guard(dashboard);
  $("register").onclick = () => guard(() => auth(true));
  function auth(register = false, reviewDraft = null) {
    const n = field("Username", "text", "", {
      required: true,
      minLength: 3,
      maxLength: 40,
      autocomplete: "username",
      pattern: "[A-Za-z0-9_.\\-]{3,40}",
    });
    const p = field("Password", "password", "", {
      required: true,
      minLength: 12,
      maxLength: 128,
      autocomplete: register ? "new-password" : "current-password",
    });
    const hint = node(
      "small",
      "3–40 letters A–Z, numbers, dots, underscores or dashes. No spaces or @.",
    );
    hint.id = "usernameHint";
    n.i.setAttribute("aria-describedby", hint.id);
    n.i.oninput = () => {
      const bad = n.i.value && !/^[a-zA-Z0-9_.-]{3,40}$/.test(n.i.value);
      n.i.setCustomValidity(bad ? "Use a username, without spaces or @." : "");
      hint.classList.toggle("danger", !!bad);
    };
    const reveal = field("Show password", "checkbox", false);
    reveal.i.onchange = () => {
      p.i.type = reveal.i.checked ? "text" : "password";
    };
    const title = register ? "Create account" : "Sign in";
    open(
      title,
      info(
        register
          ? "Choose a username and at least 12 characters for your password. Save it securely. Account recovery is not yet available."
          : "Sign in to manage your reminder and calling preferences.",
      ),
      ...(reviewDraft ? [info("Your call draft will open for review. Signing in won’t dial.")] : []),
      form(
        title,
        async () => {
          await api(register ? "register" : "login", {
            username: n.i.value,
            password: p.i.value,
          });
          p.i.value = "";
          sessionEvents?.postMessage("changed");
          await load();
          close();
          home();
          if (reviewDraft) await reviewDraft();
        },
        n.l,
        hint,
        p.l,
        node("small", "12–128 characters. Keep your password private."),
        reveal.l,
      ),
      btn(register ? "Already registered? Sign in" : "Create an account", () =>
        auth(!register, reviewDraft),
      ),
    );
  }
  $("sign").onclick = () =>
    guard(async () => {
      if (!user) return auth();
      await api("logout");
      resetSession();
    });
  const gated = (fn) => () => (user ? fn() : auth());
  function localDate(d) {
    return new Date(+d - d.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 16);
  }
  function label() {
    return new Date(user.visit).toLocaleString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZone: user.zone,
    });
  }
  function suggestedTime(text) {
    const m = text.match(
      /\b(today|tomorrow)\s+(?:at\s+)?(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?m\.?\s*[!?.]?$/i,
    );
    if (!m || +m[2] > 12 || +m[2] < 1) return "";
    const d = new Date();
    if (m[1].toLowerCase() === "tomorrow") d.setDate(d.getDate() + 1);
    const hour = (+m[2] % 12) + (m[4].toLowerCase() === "p" ? 12 : 0);
    d.setHours(hour, +(m[3] || 0), 0, 0);
    return d.getHours() === hour ? localDate(d) : "";
  }
  function visit(suggestion = "") {
    const previous_visit = user.visit;
    const date = field(
      "Date and time",
      "datetime-local",
      suggestion || (user.visit ? localDate(new Date(user.visit)) : ""),
      { required: true, min: localDate(new Date()) },
    );
    const items = [
      info(
        "Save one upcoming time in " +
          zone +
          ". This is your personal reminder. It does not book a clinic visit or dial automatically.",
      ),
      form(
        "Save reminder",
        async () => {
          await api("visit", { visit: date.i.value, zone, previous_visit });
          await load();
          close();
          choices();
          reply("Saved. Use Call me now when you want to hear your reminder.");
          card();
        },
        date.l,
      ),
    ];
    if (user.visit)
      items.push(
        btn(
          "Remove reminder",
          async () => {
            await api("clear-visit", { previous_visit });
            await load();
            close();
            home();
          },
          "secondary danger",
        ),
      );
    open(user.visit ? "Change reminder" : "Set a reminder", ...items);
  }
  async function settings() {
    await load();
    const phone = field("Your phone number", "tel", user.phone || "", {
      placeholder: "+14155550123",
      required: true,
      maxLength: 16,
    });
    const key = field("Personal Hey Call-E API key", "password", "", {
      minLength: 20,
      maxLength: 250,
      required: true,
      autocomplete: "off",
    });
    const url = node("a", "Get a CALL-E API key ↗");
    url.href = "https://www.heycall-e.com/";
    url.target = "_blank";
    url.rel = "noopener noreferrer";
    const items = [
      info(
        user.username +
          " · " +
          user.plan +
          " · " +
          user.credits +
          (user.credits === 1 ? " call remaining · " : " calls remaining · ") +
          user.seconds +
          " seconds each",
        "notice",
      ),
      form(
        "Save phone number",
        async () => {
          await api("phone", { phone: phone.i.value.trim() });
          await settings();
          $("error").textContent = "Number saved.";
        },
        phone.l,
        node(
          "small",
          user.approved
            ? "Phone approved. Changing it requires new approval."
            : user.phone
              ? "Pending approval for ••••" + user.phone.slice(-4) +
                ". Ask the owner to verify this number for " + user.username + "."
              : "Optional for direct calls. Verify your saved number for “Call me” and reminders.",
        ),
      ),
    ];
    if (user.phone) {
      const revision = user.revision;
      items.push(
        btn("Remove phone number", () =>
          open(
            "Remove phone number?",
            info(
              "This removes your saved number, verification and any block on direct messages. It cannot cancel a call already sent.",
            ),
            btn(
              "Confirm removal",
              async () => {
                await api("remove-phone", { revision, confirm: true });
                clearPlan();
                await settings();
                error("Phone removed.");
              },
              "secondary danger",
            ),
            btn("Keep my number", settings),
          ),
        ),
      );
    }
    const access = [
      info(
        "Use Voice message with a country code and the recipient’s permission. Neither person needs a saved Wadjet phone. Twilio trial accounts can reach only numbers verified with Twilio.",
      ),
    ];
    if (user.approved && user.phone) {
      const { revision, block_direct } = user;
      access.push(
        info("This setting applies to direct messages to your saved phone."),
        btn(block_direct ? "Unblock direct messages" : "Block direct messages", async () => {
          await api("block-direct", { revision, block: !block_direct });
          await settings();
          error(block_direct ? "Direct messages unblocked." : "Direct messages blocked.");
        }),
      );
    }
    items.push(section("Direct voice messages", ...access));
    const keyItems = [
      info(
        user.key_hint
          ? "Stored key ending " +
              user.key_hint +
              ". Its validity is checked by CALL-E when you place a call."
          : "No key connected. Connect your own account to use CALL-E billing.",
      ),
      url,
      form(
        user.key_hint ? "Replace key" : "Save encrypted key",
        async () => {
          await api("key", { key: key.i.value.trim() });
          key.i.value = "";
          await settings();
        },
        key.l,
        node(
          "small",
          "Only the last four characters appear after saving. Your provider bills you directly.",
        ),
      ),
    ];
    if (user.key_hint)
      keyItems.push(
        btn(
          "Remove my key",
          async () => {
            await api("key", { key: "" });
            await settings();
          },
          "secondary danger",
        ),
      );
    items.push(
      section(
        "Hey Call-E" + (user.key_hint ? " · " + user.key_hint : " · Connect"),
        ...keyItems,
      ),
    );
    const route = field("Preferred provider", "text");
    const select = node("select");
    for (const [value, name] of [
      ["auto", "Automatic"],
      ["twilio", "Twilio"],
      ["calle", "CALL-E"],
    ]) {
      const o = node("option", name);
      o.value = value;
      select.append(o);
    }
    route.i.replaceWith(select);
    select.value = user.routing.mode;
    items.push(
      section(
        "Calling preferences",
        info(
          "Automatic compares configured per-minute rates for your destination. Without both rates it prefers included platform credits. You always choose and confirm the billing source.",
        ),
        form(
          "Save preference",
          async () => {
            await api("route", { mode: select.value });
            await settings();
            error("Calling preference saved.");
          },
          route.l,
        ),
      ),
    );
    const pay = [
      info(
        user.plan === "premium"
          ? "Premium approved. Your allowance is set by the administrator."
          : user.plan === "requested"
            ? "Your request is waiting for admin review. No payment was taken."
            : "Need more calls or longer reminders? Request a manually approved plan. Payment is arranged separately. No automatic charges.",
      ),
    ];
    if (user.plan === "free")
      pay.push(
        btn("Request Premium", async () => {
          await api("premium");
          await settings();
        }),
      );
    items.push(section("Premium access", ...pay));
    const motion = field("Reduce motion", "checkbox", $("motion").checked);
    motion.i.onchange = () => {
      $("motion").checked = motion.i.checked;
      $("motion").dispatchEvent(new Event("change"));
    };
    items.push(motion.l);
    if (user.bootstrap) {
      const claim = field("One-time owner code", "password", "", {
        required: true,
        minLength: 32,
        autocomplete: "off",
      });
      items.push(
        section(
          "Owner setup",
          form(
            "Claim administrator access",
            async () => {
              await api("claim", { code: claim.i.value });
              claim.i.value = "";
              await settings();
            },
            claim.l,
          ),
        ),
      );
    }
    open("Settings", ...items);
  }
  $("account").onclick = () => guard(settings);
  async function admin() {
    const { users, history } = await api("users");
    const search = field("Find a user", "search");
    const results = node("div");
    results.setAttribute("role", "status");
    const provider = btn("Check Twilio setup", async () => {
      results.replaceChildren(info("Checking Twilio…"));
      let check;
      try {
        check = await api("voice-check");
      } catch (e) {
        results.replaceChildren();
        throw e;
      }
      const matches = users.filter((u) => check.matches.includes(u.id));
      results.replaceChildren(
        info("Active Twilio account · " + check.plan),
        info(check.plan === "Trial"
          ? "ConversationRelay needs an upgraded account."
          : "Confirm ConversationRelay onboarding with a live call."),
        info("Inbound POST to /twilio/voice · " + check.webhook),
        info("Practice dial link · " + (check.demo ? "number matches" : "check number")),
        info("Voice model key · " + (check.model ? "configured" : "missing")),
        info(!check.lookup ? "Could not check Twilio caller IDs."
          : "Members with a matching Twilio caller ID · " +
            (matches.map((u) => u.username + " (••••" + u.phone.slice(-4) + ")").join(", ") || "none")),
        ...(check.lookup ? [info("Unlinked Twilio caller IDs · " +
          (check.unlinked.map((end) => "••••" + end).join(", ") || "none"))] : []),
        info("Twilio verification and Wadjet saved phone approval are separate. Get permission before calling."),
      );
    });
    const list = node("div");
    for (const u of users) {
      const credits = field("Calls left", "number", u.credits, {
        min: 0,
        max: 10000,
        required: true,
      });
      const seconds = field("Seconds per call", "number", u.seconds, {
        min: 1,
        max: 3600,
        required: true,
      });
      const premium = field(
        "Premium approved",
        "checkbox",
        u.plan === "premium",
      );
      const approved = field(
        "I verified ownership of " + (u.phone || "this number"),
        "checkbox",
        u.approved,
        { disabled: !u.phone },
      );
      const suspend = field("Suspend outbound calls", "checkbox", u.disabled);
      const paid = field("Manual payment recorded", "checkbox", u.paid);
      const reference = field(
        "Receipt reference (no card details)",
        "text",
        u.receipt || "",
        { maxLength: 64 },
      );
      const row = node("div", "", "row");
      row.append(credits.l, seconds.l);
      const payload = { id: u.id, revision: u.revision };
      const entry = section(
        u.username + " · " + u.plan,
        info(
          "CALL-E key " +
            (u.key_hint || "not connected") +
            " · " +
            (u.phone || "No phone"),
        ),
        form(
          "Save access",
          async () => {
            await api("adjust", {
              ...payload,
              approved: approved.i.checked,
              verified: approved.i.checked,
              disabled: suspend.i.checked,
              plan: premium.i.checked ? "premium" : "free",
              credits: credits.i.valueAsNumber,
              seconds: seconds.i.valueAsNumber,
              paid: paid.i.checked,
              receipt: reference.i.value,
            });
            await load();
            await admin();
            $("error").textContent = "Saved changes for " + u.username;
          },
          approved.l,
          premium.l,
          row,
          paid.l,
          reference.l,
          suspend.l,
        ),
      );
      if (u.key_hint)
        entry.append(
          btn(
            "Revoke stored key",
            async () => {
              if (confirm("Disconnect this user's stored CALL-E key?")) {
                await api("revoke", payload);
                await admin();
              }
            },
            "secondary danger",
          ),
        );
      if (!u.admin)
        for (const [name, action] of [
          [
            u.locked ? "Unlock account" : "Lock account",
            u.locked ? "unlock" : "lock",
          ],
          ["End active sessions", "end-sessions"],
        ]) {
          entry.append(
            btn(
              name,
              async () => {
                if (!confirm(name + " for " + u.username + "?")) return;
                await api(action, payload);
                await admin();
              },
              "secondary danger",
            ),
          );
        }
      entry.dataset.user = u.username;
      entry.dataset.ending = u.phone ? u.phone.slice(-4) : "";
      list.append(entry);
    }
    search.i.oninput = () => {
      const term = search.i.value.trim().toLowerCase();
      for (const item of list.children)
        item.hidden = !item.dataset.user.includes(term) && item.dataset.ending !== term;
    };
    open(
      "Admin dashboard",
      info(
        "Verify ownership only for saved personal phones. Direct calls do not require a saved phone. Set remaining calls and the time cap. Personal CALL-E usage is billed separately.",
      ),
      provider,
      results,
      search.l,
      node("small", "Search by username or the last four digits of a saved phone."),
      list,
      section(
        "Recent admin changes",
        ...history.map((a) =>
          info(
            new Date(a.created).toLocaleString() +
              " · " +
              a.username +
              " · " +
              a.action +
              " · " +
              a.plan +
              " · " +
              a.credits +
              (a.credits === 1 ? " call / " : " calls / ") +
              a.seconds +
              "s",
          ),
        ),
      ),
    );
  }
  $("admin").onclick = () => guard(admin);
  async function activity(checkedId = null, metrics = {}) {
    await load();
    const list = node("div");
    if (user.calls.some((item) => item.recipient_call))
      list.append(
        info(
          "Distinct numbers that pressed 1 · " + user.confirmed_destinations +
          " · Direct messages in your last 15 calls",
        ),
      );
    for (const item of user.calls) {
      const line = node("div", "", "history");
      line.append(
        info(
          (item.provider === "calle" ? "CALL-E" : "Twilio") +
            " · " +
            item.status +
            (item.seconds ? " · " + item.seconds + " sec cap" : ""),
        ),
        node(
          "small",
          (item.destination_last4 ? "Recipient ••••" + item.destination_last4 : item.purpose) +
            " · " +
            (item.fallback_from
              ? "Switched from " + providerName(item.fallback_from) + " · "
              : "") +
            new Date(item.created).toLocaleString(),
        ),
      );
      if (item.trial_rejection)
        line.append(node("small", "Twilio trial requires destination verification."));
      if (item.status === "no-answer")
        line.append(node("small", "No one answered. The message did not play."));
      const settled = ["completed", "acknowledged"].includes(item.status);
      const twilio = item.provider === "twilio";
      if (item.id === checkedId && twilio) {
        const receipt = node("small");
        receipt.setAttribute("role", "status");
        const parts = [];
        if (metrics.duration != null) parts.push("Duration · " + metrics.duration + " sec");
        if (metrics.connectivity_charge)
          parts.push("Connectivity only · " + metrics.connectivity_charge);
        else if (settled) parts.push("Charge pending. Check again later.");
        receipt.textContent = parts.join(" · ");
        line.append(receipt);
      }
      if (item.status === "completed" || (settled && twilio) ||
        ![
          "completed",
          "acknowledged",
          "declined",
          "rejected",
          "unknown",
          "busy",
          "failed",
          "no-answer",
          "canceled",
        ].includes(item.status)
      )
        line.append(
          btn(
            settled && twilio ? "Check duration and charge" : "Check status",
            async () => {
              const details = await api("refresh", { id: item.id });
              await activity(item.id, details);
            },
            "",
          ),
        );
      list.append(line);
    }
    open(
      "Call activity",
      info(
        user.calls.length
          ? "Twilio messages show “acknowledged” when the listener presses 1. “Completed” alone only confirms a connection."
          : "No calls yet.",
      ),
      list,
    );
  }
  $("history").onclick = () => guard(activity);
  const providerName = (p) => (p === "twilio" ? "Twilio" : "CALL-E");
  let chatConsent = false,
    turns = [],
    pendingCall = null;
  function clearPlan() {
    pendingCall?.remove();
    pendingCall = null;
  }
  function showPlan(...items) {
    clearPlan();
    const plan = node("div", "", "plan");
    plan.tabIndex = -1;
    plan.append(...items);
    log.append(plan);
    pendingCall = plan;
    plan.focus({ preventScroll: true });
    plan.scrollIntoView({ block: "nearest" });
    return plan;
  }
  function cancelPlan() {
    clearPlan();
    reply("Cancelled. No call was placed.");
    msg.focus();
  }
  const indianMobile = (digits) => /^[6-9]\d{9}$/.test(digits);
  function reviewNumber(digits, draft) {
    if (indianMobile(digits)) {
      if (zone === "Asia/Kolkata")
        return call(draft, true, "+91" + digits, true);
      showPlan(
        node("h3", "Which country is this number in?"),
        info(digits),
        info(draft, "readback"),
        btn("Use India (+91)", () => call(draft, true, "+91" + digits, true)),
        btn("Enter country code", () => call(draft, true, digits)),
        btn("Cancel", cancelPlan),
      );
      return;
    }
    return call(draft, true, digits);
  }
  async function call(draft = "", custom = false, destination = null, addedIndia = false) {
    clearPlan();
    await load();
    if (user.disabled)
      return open(
        "Calling suspended",
        info("Contact the account administrator."),
      );
    const saved = user.visit && Date.parse(user.visit) > Date.now();
    const canUseVisit = saved && !draft && !custom;
    if (!user.approved && canUseVisit)
      return open(
        "Phone verification",
        info(
          user.phone
            ? "Verify your saved phone for reminders or enter a number in Voice message."
            : "Save and verify your phone for reminders or enter a number in Voice message.",
        ),
        btn("Open settings", settings),
      );
    const needsCode = destination && !destination.startsWith("+");
    if ((!draft || needsCode || (custom && !destination && !user.approved)) && !canUseVisit) {
      const to = node("input");
      to.id = "callTo";
      to.type = "tel";
      to.autocomplete = "off";
      to.placeholder = user.approved ? "My verified number" : "+ and country code";
      to.value = destination || "";
      to.maxLength = 24;
      const phoneLabel = node("label", user.approved ? "Recipient · leave blank to call me" : "Recipient number");
      phoneLabel.htmlFor = to.id;
      const field = node("textarea");
      field.id = "callText";
      field.value = draft;
      field.maxLength = 240;
      field.rows = 2;
      field.placeholder = "For example, bring the blue folder.";
      const labelEl = node("label", "What should I say?");
      labelEl.htmlFor = field.id;
      const edit = btn(
        "Review message",
        () => {
          if (!field.value.trim()) return error("Enter a short message first.");
          const number = to.value.replace(/[ ().-]/g, "");
          if (!number && !user.approved) {
            to.focus();
            return error("Enter the recipient number with its country code.");
          }
          const message = field.value.trim().replace(/\s+/g, " ");
          if (indianMobile(number)) return reviewNumber(number, message);
          if (number && !/^\+[1-9][0-9]{7,14}$/.test(number)) {
            to.focus();
            return error(
              "Include + and the country code, for example +14155550123.",
            );
          }
          return call(message, true, number || null);
        },
        "primary",
      );
      showPlan(
        phoneLabel,
        to,
        labelEl,
        field,
        info(
          "Enter a number with its country code. Get permission first. No Wadjet account is needed for the recipient. Leave out private details.",
        ),
        edit,
        btn("Cancel", cancelPlan),
      );
      (draft ? to : field).focus();
      return;
    }
    if (draft.length > 240 || /\b[A-Za-z0-9_.-]{20,}\b/.test(draft))
      return reply(
        "Use a short message without passwords, codes or private details.",
      );
    const review = user;
    const summary = draft || label() + " · " + review.zone;
    const items = [
      node("h3", draft ? "Your voice message" : "Call about your reminder"),
      info(summary, "readback"),
      ...(destination ? [info("Recipient " + destination)] : []),
      ...(addedIndia ? [info("India (+91) added. Check the country and number before calling.")] : []),
    ];
    const edit = btn("Edit", () =>
      draft ? editMessage() : (clearPlan(), visit()),
    );
    function editMessage() {
      clearPlan();
      msg.value = "Call " + (destination || "me") + " and say " + draft;
      msg.oninput();
      msg.focus();
    }
    if (!destination && (!review.approved || !review.phone)) {
      showPlan(
        ...items,
        info(
          review.phone
            ? "Your saved phone is awaiting administrator approval. For a direct call, enter the recipient number. " +
              "Ask the owner to check " + user.username + " · ••••" + user.phone.slice(-4) + "."
            : "Add your own number in Settings for “Call me” or enter a recipient number to call directly.",
        ),
        btn("Open settings", settings, "primary"),
        edit,
        btn("Cancel", cancelPlan),
      );
      return;
    }
    let { order, rates, mode } = review.routing;
    if (destination) {
      try {
        rates = (await api("destination", { destination })).rates;
      } catch (e) {
        if (![400, 403].includes(e.status)) throw e;
        showPlan(...items, info(e.message), edit, btn("Cancel", cancelPlan));
        return;
      }
      order = order.filter((p) => p === "twilio");
      mode = "scripted";
    }
    const routes = order.filter(
      (p) => p !== "twilio" || !draft || draft.length <= review.speech_limit,
    );
    items.push(
      info(destination ? "Call now" : "To " + review.phone + " · Now"),
    );
    if (routes.length !== order.length)
      items.push(
        info(
          "For Twilio, shorten this message to " +
            review.speech_limit +
            " characters.",
        ),
      );
    if (!routes.length) {
      showPlan(
        ...items,
        info(
          destination
            ? "No eligible Twilio route. Check credits and message length."
            : "No eligible route. Check your credits or connect CALL-E.",
        ),
        btn("Call settings", settings),
        edit,
        btn("Cancel", cancelPlan),
      );
      return;
    }
    const consent = field(
      destination
        ? "I have the recipient’s permission to send this automated message now."
        : "I own this number and agree to an automated call now.",
      "checkbox",
      false,
    );
    const fallback = field(
      "Allow the other provider if the first is out of funds. I accept either charge.",
      "checkbox",
      false,
    );
    const id = crypto.randomUUID().replaceAll("-", "");
    const preferred = routes[0];
    items.push(
      info(
        (destination
          ? "Direct message"
          : mode === "auto"
            ? "Automatic"
            : "Preferred") +
          " · " +
          providerName(preferred) +
          (mode === "auto" && !Object.keys(rates).length
            ? " · Uses available platform credits first"
            : ""),
      ),
    );
    for (const route of routes) {
      let billing =
        route === "twilio"
          ? "Twilio · 1 platform credit, up to " +
            review.seconds +
            " seconds. Playback may be cut short."
          : "CALL-E · Billed to your personal key. No platform time cap. May retain audio.";
      if (rates[route])
        billing += " Estimated USD " + rates[route] + " per minute.";
      items.push(info(billing));
    }
    if (
      draft &&
      routes.includes("twilio") &&
      review.seconds >= 10
    )
      items.push(
        info("The call starts with “Automated message.” After your words, Twilio asks the listener to press 1 to confirm receipt. Trial accounts can call only destinations verified by Twilio."),
      );
    items.push(
      info("The selected service receives the destination number and message."),
      consent.l,
    );
    if (routes.length === 2) items.push(fallback.l);
    const controls = node("div", "", "plan-buttons");
    const warning = node("p", "", "plan-alert");
    warning.setAttribute("role", "alert");
    const plan = showPlan(...items, warning, controls);
    for (const provider of routes) {
      const title =
        provider === "twilio"
          ? "Use one platform call"
          : "Call using my CALL-E key";
      controls.append(
        btn(
          title,
          async () => {
            if (!consent.i.checked) {
              warning.textContent = destination
                ? "Confirm the recipient’s permission."
                : "Confirm you own this number.";
              consent.i.focus();
              return;
            }
            if (pendingCall !== plan || user?.id !== review.id) return;
            const backup = fallback.i.checked
              ? routes.find((p) => p !== provider)
              : null;
            plan.inert = true;
            let result;
            try {
              result = await api("call", {
                id,
                provider,
                consent: true,
                visit: review.visit,
                revision: review.revision,
                message: draft || null,
                destination,
                recipient_consent: !!destination,
                backup,
                backup_consent: !!backup,
              });
            } finally {
              clearPlan();
            }
            const used = providerName(result.provider || provider);
            reply(
              (result.fallback_from
                ? providerName(result.fallback_from) +
                  " had insufficient funds. "
                : "") +
                used +
                " · " +
                result.status +
                ". " +
                (result.status === "unknown"
                  ? "Delivery is uncertain. Check Activity before retrying."
                  : result.reason || "Open Activity to check the outcome."),
            );
            await load();
          },
          provider === preferred ? "primary" : "secondary",
        ),
      );
    }
    controls.append(edit, btn("Cancel", cancelPlan));
    plan.scrollIntoView({ block: "start" });
  }
  $("call").onclick = () => guard(gated(call));
  function display(text, mine = false) {
    const row = node("div", "", "message" + (mine ? " me" : ""));
    if (!mine) row.append(node("div", "✦", "avatar"));
    row.append(node("div", text, "bubble"));
    log.append(row);
    log.scrollTop = log.scrollHeight;
  }
  function reply(text) {
    display(text);
    if (speak && window.speechSynthesis) {
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = "en-US";
      speechSynthesis.speak(u);
    }
  }
  function card() {
    log.querySelectorAll(".slot").forEach((item) => item.remove());
    if (!user?.visit) return;
    const wrap = node("div", "", "slot");
    const d = new Date(user.visit),
      badge = node(
        "div",
        d.toLocaleString("en-US", { month: "short", timeZone: user.zone }),
        "date",
      );
    badge.append(
      node(
        "strong",
        d.toLocaleString("en-US", { day: "numeric", timeZone: user.zone }),
      ),
    );
    const desc = node("div");
    desc.append(
      node("b", label()),
      node("small", user.zone + " · Personal reminder"),
    );
    wrap.append(badge, desc);
    log.append(wrap);
    log.scrollTop = log.scrollHeight;
  }
  function choices() {
    $("choices").replaceChildren(
      btn(user.visit ? "Change time" : "Set reminder", visit),
      btn("Voice message", () => call("", true)),
      btn("Call settings", settings),
      btn("My calls", activity),
    );
  }
  $("deskInfo").onclick = () => guard(settings);
  $("deskCredits").onclick = () => guard(dashboard);
  $("deskActivity").onclick = () => guard(activity);
  function home() {
    chatConsent = false;
    turns = [];
    clearPlan();
    stop();
    sync();
    msg.value = "";
    $("tips").textContent = "";
    $("send").disabled = true;
    log.replaceChildren();
    if (user) {
      reply(
        "Welcome, " +
          user.username +
          ". " +
          (user.visit
            ? "Here’s your saved reminder. You can change its time or ask me to call you now."
            : "What can I help you with? Try “Call me and say bring the blue folder” or “Remind me tomorrow at 2 pm”."),
      );
      card();
      choices();
    } else {
      reply(
        "Hi, I’m Mira. I can send a voice message to a number you enter with permission, save a reminder or help you draft what to say.\n\nSign in to get started, or ask me how calls work.",
      );
      $("choices").replaceChildren(
        btn("Create account", () => auth(true)),
        btn("How calls work", help),
      );
    }
  }
  function help() {
    open(
      "How it works",
      info(
        "Try “Call to +1 415 555 0123 and say bring the folder” or select Voice message. Check the country code, confirm permission and use one platform call. Twilio trial restrictions apply.",
      ),
      info(
        "For “Call me” and personal reminders, save and verify your own phone in Settings. Type “call me and say bring my keys” to review an immediate call. A reminder is optional. Saving a time never dials automatically.",
      ),
      info(
        "The free plan includes three platform attempts of up to ten seconds each, subject to availability. Use your own CALL-E key for separate provider billing. Premium requires manual approval.",
      ),
      info(
        "Commands run locally. Optional AI chat shares questions with NVIDIA. AI answers cannot execute actions. Audio may be processed by your browser provider. We store account settings, the reminder time, call status and the last four digits of direct numbers. Keep private medical details out.",
      ),
      btn(
        user ? "Settings" : "Create account",
        user ? settings : () => auth(true),
      ),
    );
  }
  $("help").onclick = help;
  $("restart").onclick = home;
  function aiMode() {
    if (chatConsent) {
      chatConsent = false;
      turns = [];
      sync();
      reply("AI chat is off. Local commands still work.");
      return;
    }
    open(
      "Turn on AI chat?",
      info(
        "Questions outside local commands go to NVIDIA with up to two previous AI exchanges. Keep private information and credentials out of chat.",
      ),
      info(
        "AI replies are suggestions. Only the call review and save buttons can take action. Clear chat or sign out to end this session.",
      ),
      btn(
        "Enable for this chat",
        () => {
          chatConsent = true;
          sync();
          close();
          msg.focus();
        },
        "primary",
      ),
      btn("Keep local controls", close),
    );
  }
  $("aiMode").onclick = () => guard(aiMode);
  async function ask(text) {
    if (!user?.ai)
      return reply(
        "Try “call me and say bring my keys”, “set reminder” or “my calls”.",
      );
    if (!chatConsent) {
      return showPlan(
        node("h3", "Ask Mira with AI"),
        info(
          "Send this question and up to two previous AI exchanges to NVIDIA? Keep private details out. This lasts until you turn AI off or clear chat.",
        ),
        btn(
          "Enable AI and ask",
          async () => {
            clearPlan();
            chatConsent = true;
            sync();
            await ask(text);
          },
          "primary",
        ),
        btn("Keep local controls", () => {
          clearPlan();
          reply("You can still use calls, reminders and activity.");
        }),
      );
    }
    const epoch = sessionEpoch;
    const { reply: answer } = await api("chat", {
      text,
      consent: true,
      history: turns,
    });
    if (epoch !== sessionEpoch || !chatConsent) return;
    turns = [...turns, text, answer.slice(0, 480)].slice(-4);
    display("Mira AI · " + answer);
    if (
      /\b(draft|write|compose|rewrite|shorten)\b/i.test(text) &&
      answer.length <= 240
    ) {
      const draft = answer.replace(/\s+/g, " ").trim();
      const use = btn("Review as voice message", () => call(draft, true));
      log.lastElementChild.querySelector(".bubble").append(node("br"), use);
      log.scrollTop = log.scrollHeight;
    }
  }
  function process(text) {
    const a = text.toLowerCase();
    if (/\b[A-Za-z0-9_.-]{20,}\b/.test(text))
      return reply(
        "Please enter API keys in Settings only. Keep passwords and private details out of chat.",
      );
    if (/^(stop|clear chat|start over)[.!]?$/i.test(a)) return home();
    const pending = !!pendingCall;
    clearPlan();
    display(text, true);
    if (
      (pending && /^(no|cancel|never mind)[.!]?$/i.test(a)) ||
      /\b(don['’]?t|do not|never|cancel|no|stop)\b.*\b(calls?|calling|dial|ring)\b/.test(
        a,
      )
    )
      return reply("No call was placed. I only dial after you confirm.");
    if (
      /^(hi|hello|hey|namaste|good (morning|afternoon|evening))( mira)?[!., ?]*$/.test(
        a,
      )
    )
      return reply(
        "Hi! What can I help with? I can send a voice message to a number you enter with permission, save a reminder or show recent calls.",
      );
    const recipient = text.match(
      /^(?:please\s+)?(?:call|ring|dial|phone)\s+(?:to\s+)?(\+?\d[\d ().-]{5,26}\d)(?:\s+now)?(?:,?\s*(?:and\s+)?(?:say|tell them|read|with (?:the )?message|about|:)[ :,“"]+(.+))?[.!?]?$/i,
    );
    if (recipient) {
      const digits = recipient[1].replace(/[ ().-]/g, "");
      const draft = (recipient[2] || "").replace(/[”"]$/, "").trim();
      const review = () => reviewNumber(digits, draft);
      if (/^\+?[1-9]\d{7,14}$/.test(digits))
        return user ? review() : auth(false, review);
      return reply("Check the number and include + and the country code.");
    }
    if (
      user &&
      /\b(how many|remaining|left|balance|credits?)\b/.test(a) &&
      /\b(calls?|credits?|attempts?|balance)\b/.test(a)
    )
      return load().then(() =>
        reply(
          "You have " +
            user.credits +
            (user.credits === 1 ? " platform call left, up to " : " platform calls left, up to ") +
            user.seconds +
            " seconds each. CALL-E is billed separately.",
        ),
      );
    if (/\b(register|create account|sign up)\b/.test(a) && !user)
      return auth(true);
    if (/\b(login|sign in|log in)\b/.test(a) && !user) return auth();
    if (
      /^(please )?(open |show |show my |my )?(dashboard|reports?|notifications|email|security|sessions|image|upload)[.!?]?$/.test(
        a,
      )
    )
      return gated(dashboard)();
    if (
      /^(please )?(open |show |my )?(call settings|settings|key|billing|phone number|connect|premium)[.!?]?$/.test(
        a,
      )
    )
      return gated(settings)();
    if (
      /^(show |open )?(my )?(activity|history|call history|calls|recent calls)[.!?]?$/.test(
        a,
      )
    )
      return gated(activity)();
    if (/^(help|what can you do|how (does this|do you) work)[?.!]*$/.test(a))
      return reply(
        "Try “Call me and say take the blue folder”, “remind me tomorrow at 2 pm”, “show my time” or “balance”. I only dial after review. Use Voice message to call a consenting recipient by number.",
      );
    if (
      /^(when|show|what time|what is|what['’]s|do i have)\b.*\b(time|appointment|reminder|visit)\b/.test(
        a,
      ) &&
      user
    )
      return load().then(() => {
        if (!user.visit)
          return reply(
            "You don’t have a saved reminder yet. Try “remind me tomorrow at 2 pm”.",
          );
        reply(label() + " · " + user.zone);
        card();
      });
    const direct = text.match(
      /^(?:please )?(?:call|ring|phone) me(?: now)?(?: and)?(?: say| tell me| read| with (?:the )?message|:)[ :,“"]+(.+)/i,
    );
    if (direct)
      return gated(() => call(direct[1].replace(/[”"]$/, ""), true))();
    if (/^(?:please )?(?:call|ring|phone) me( now)?[!.]?$/.test(a))
      return gated(call)();
    if (/^(please )?(call|dial|ring|phone|book)\b/.test(a))
      return reply(
        "Try “Call me and say bring the keys” or “Call to +1 415 555 0123 and say bring the keys”. Confirm the country code and recipient’s permission before calling. Scheduled calling isn’t available.",
      );
    const suggestion = suggestedTime(a);
    if (suggestion) return gated(() => visit(suggestion))();
    if (
      /^(please )?(remind me|set (a )?reminder|change time|remove reminder|cancel reminder|reschedule|reminder)\b/.test(
        a,
      )
    )
      return gated(visit)();
    if (/\+?[0-9][0-9 ().-]{6,}[0-9]/.test(text))
      return reply(
        "Phone numbers stay out of AI chat. Try “Call +14155550123 and say bring the folder” with a consenting recipient.",
      );
    return ask(text);
  }
  msg.oninput = () => {
    $("send").disabled = active || !msg.value.trim();
  };
  $("composer").onsubmit = (e) => {
    e.preventDefault();
    guard(() => {
      const text = msg.value.trim();
      if (!text) return;
      msg.value = "";
      msg.oninput();
      return process(text);
    });
  };
  function stop() {
    const r = rec;
    rec = null;
    r?.abort();
    window.speechSynthesis?.cancel();
    speak = false;
    $("voice").querySelector("span").textContent = "Speak to Mira";
    $("agentStatus").textContent = "Your calling assistant";
    document.body.classList.remove("talking");
  }
  function voice(once) {
    if (rec || speak) {
      stop();
      return;
    }
    const R = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!R)
      return open(
        "Voice input unavailable",
        info(
          "Your browser does not support speech recognition. Type your request or use the action buttons.",
        ),
      );
    open(
      "Voice input",
      info(
        "Your browser may send audio to its speech service. " +
          (once
            ? "Review your words before sending."
            : "Say one command at a time. A separate confirmation is always required before dialing."),
      ),
      btn(
        "Use microphone",
        () => {
          close();
          stop();
          speak = !once;
          const r = new R();
          rec = r;
          r.lang = "en-US";
          r.onresult = (e) => {
            if (r !== rec) return;
            const text = e.results[0][0].transcript.slice(0, 240);
            stop();
            if (once) {
              msg.value = text;
              msg.oninput();
              msg.focus();
            } else {
              speak = true;
              guard(() => process(text));
              speak = false;
            }
          };
          r.onerror = () => {
            if (r === rec) {
              stop();
              error(
                "Speech unavailable. Check microphone access or type a message.",
              );
            }
          };
          r.onend = () => {
            if (r === rec) stop();
          };
          $("voice").querySelector("span").textContent = "Stop listening";
          $("agentStatus").textContent = "Listening…";
          document.body.classList.add("talking");
          try {
            r.start();
          } catch {
            stop();
            error("Cannot start microphone. Try typing.");
          }
        },
        "primary",
      ),
    );
  }
  $("voice").onclick = () => voice(false);
  $("dictate").onclick = () => voice(true);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stop();
      if (microphone) {
        close();
        error("Recording stopped when the tab was hidden. No clip was sent.");
      }
    }
  });
  window.addEventListener("pageshow", (e) => {
    if (e.persisted) location.reload();
  });
  home();
  guard(async () => {
    try {
      await load();
      home();
    } catch (e) {
      if (e.status !== 401) throw e;
    }
  });
})();
