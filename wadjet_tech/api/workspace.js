"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const box = $("content"),
    panel = $("panel"),
    log = $("log"),
    msg = $("message");
  const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zone = deviceZone === "Asia/Calcutta" ? "Asia/Kolkata" : deviceZone;
  const sessionEvents = typeof BroadcastChannel === "function"
    ? new BroadcastChannel("wadjet-session") : null;
  let sessionEpoch = 0;
  function resetSession(broadcast = true) {
    sessionEpoch++;
    user = null;
    close();
    home();
    if (broadcast) sessionEvents?.postMessage("changed");
  }
  if (sessionEvents) sessionEvents.onmessage = () => {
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
    document.body.classList.add("working");
    error("");
    try {
      await fn();
    } catch (e) {
      error(e.message || "Please try again.");
    } finally {
      active = false;
      box.inert = false;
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
          ...(user?.session_tag ? { "X-Wadjet-Session": user.session_tag } : {}),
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
        : user.credits + " calls left"
      : "Personal reminders";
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
      "Plan  " + user.plan,
      "Platform allowance  " +
        user.credits +
        " attempts left, " +
        user.seconds +
        " seconds each",
      "Reminder  " + (user.visit ? label() + " · " + user.zone : "None"),
      "",
      "Recent calls (up to 15)",
      ...user.calls.map(
        (c) =>
          new Date(c.created).toLocaleString() +
          " · " +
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
          " platform calls left · " +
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
  function auth(register = false) {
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
    const title = register ? "Create account" : "Sign in";
    open(
      title,
      info(
        register
          ? "Choose a username and at least 12 characters for your password. Save it securely. Account recovery is not yet available."
          : "Sign in to manage your reminder and calling preferences.",
      ),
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
        },
        n.l,
        p.l,
      ),
      btn(register ? "Already registered? Sign in" : "Create an account", () =>
        auth(!register),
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
          " calls remaining · " +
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
            : "Use your own number. An admin must verify ownership before dialing.",
        ),
      ),
    ];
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
      list.append(entry);
    }
    search.i.oninput = () => {
      for (const item of list.children)
        item.hidden = !item.dataset.user.includes(search.i.value.toLowerCase());
    };
    open(
      "Admin dashboard",
      info(
        "Approve only independently verified phone numbers. Set remaining calls and the time cap. Personal CALL-E usage is billed separately.",
      ),
      search.l,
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
              " calls / " +
              a.seconds +
              "s",
          ),
        ),
      ),
    );
  }
  $("admin").onclick = () => guard(admin);
  async function activity() {
    await load();
    const list = node("div");
    for (const item of user.calls) {
      const line = node("div", "", "history");
      line.append(
        info(
          (item.provider === "calle" ? "CALL-E" : "Twilio") +
            " · " +
            item.status +
            (item.seconds ? " · " + item.seconds + " sec cap" : ""),
        ),
        node("small", new Date(item.created).toLocaleString()),
      );
      if (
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
            "Check status",
            async () => {
              await api("refresh", { id: item.id });
              await activity();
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
          ? "Latest calls. A completed call does not prove someone heard the reminder."
          : "No calls yet.",
      ),
      list,
    );
  }
  $("history").onclick = () => guard(activity);
  async function call() {
    await load();
    if (user.disabled)
      return open(
        "Calling suspended",
        info("Contact the account administrator."),
      );
    if (!user.visit || Date.parse(user.visit) <= Date.now()) return visit();
    if (!user.approved)
      return open(
        "Phone verification",
        info(
          user.phone
            ? "An admin needs to verify your number before calls can start."
            : "Add your number in Settings. An admin will need to verify ownership.",
        ),
        btn("Open settings", settings),
      );
    const items = [
      info(label() + " · " + user.zone + "\n" + user.phone, "notice"),
    ];
    const consent = field(
      "I own this number and agree to an automated call now.",
      "checkbox",
      false,
    );
    items.push(consent.l);
    function option(provider, title, desc) {
      const id = crypto.randomUUID().replaceAll("-", "");
      const b = btn(
        title,
        async () => {
          if (!consent.i.checked) return error("Confirm you own this number.");
          b.disabled = true;
          let result;
          try {
            result = await api("call", {
              id,
              provider,
              visit: user.visit,
              revision: user.revision,
              consent: true,
            });
          } catch (e) {
            close();
            throw e;
          }
          close();
          try {
            await load();
          } catch {
            throw Error("Call submitted. Check Activity before attempting another call.");
          }
          reply(
            result.status === "rejected"
              ? "The provider rejected this call. Check your settings."
              : result.status === "unknown"
                ? "Delivery is uncertain. Check Activity and your provider before retrying."
                : "Call status: " +
                  result.status +
                  ". Open Activity to check progress.",
          );
        },
        "primary",
      );
      items.push(info(desc), b);
    }
    if (user.platform && user.credits > 0)
      option(
        "twilio",
        "Use one platform call",
        user.credits +
          " remaining. Maximum " +
          user.seconds +
          " seconds. A submitted attempt uses one credit. Twilio receives your number and reminder time. Trial restrictions may prevent delivery.",
      );
    else
      items.push(
        info(
          user.platform
            ? "No platform calls remaining."
            : "Platform calls are currently unavailable.",
        ),
      );
    if (user.key_hint)
      option(
        "calle",
        "Call using my CALL-E key",
        "Your CALL-E account will be charged at its own rates. The platform time cap does not apply. Your number and reminder time will be sent to CALL-E, which may retain audio under your account settings.",
      );
    else items.push(btn("Connect Hey Call-E", settings));
    items.push(btn("Cancel", close));
    open("Call me now", ...items);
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
      btn("Call settings", settings),
      btn("My calls", activity),
    );
  }
  function home() {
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
            : "What time would you like me to remember? Try “remind me tomorrow at 2 pm” or choose a date and time."),
      );
      card();
      choices();
    } else {
      reply(
        "Hi, I’m Mira. I can save an upcoming appointment time and help you call your own phone with a reminder.\n\nSign in to get started, or ask me how calls work.",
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
        "Save a date and time, add your own number and request verification from the administrator. Call me now places an on-demand reminder. No background calls are scheduled.",
      ),
      info(
        "The free plan includes three platform attempts of up to ten seconds each, subject to availability. Use your own CALL-E key for separate provider billing. Premium requires manual approval.",
      ),
      info(
        "Mira matches reminder commands in this tab. Audio may be processed by your browser provider. We store account settings, the reminder time and call status. Keep private medical details out.",
      ),
      btn(
        user ? "Settings" : "Create account",
        user ? settings : () => auth(true),
      ),
    );
  }
  $("help").onclick = help;
  $("restart").onclick = home;
  function process(text) {
    const a = text.toLowerCase();
    if (/\b[A-Za-z0-9_.-]{20,}\b/.test(text)) {
      return reply(
        "Please enter API keys in Settings only. Keep passwords and private details out of chat.",
      );
    }
    display(text, true);
    if (/\b(stop|clear chat)\b/.test(a)) {
      stop();
      home();
      return;
    }
    // A refusal can include a time or phone number. Check it before routing either.
    if (
      /\b(don['’]?t|do not|never|cancel|no)\b.*\b(calls?|calling|dial|ring)\b/.test(a)
    )
      return reply("No call was placed. I only dial after you confirm.");
    if (user && /\b(how many|remaining|left|balance)\b/.test(a) &&
        /\b(calls?|credits?|attempts?|balance)\b/.test(a)) return dashboard();
    if (user && /\bpremium\b/.test(a)) return settings();
    if (/\b(how|help|price|cost|free|limit|premium)\b/.test(a)) return help();
    if (/\b(register|create account|sign up)\b/.test(a) && !user)
      return auth(true);
    if (/\b(login|sign in|log in)\b/.test(a) && !user) return auth();
    if (
      /\b(dashboard|report|notifications|email|security|sessions|image|upload)\b/.test(
        a,
      )
    )
      return gated(dashboard)();
    if (/\b(settings|key|billing|phone number|connect)\b/.test(a))
      return gated(settings)();
    if (/\b(activity|history|my calls)\b/.test(a)) return gated(activity)();
    const suggestion = suggestedTime(a);
    if (suggestion) return gated(() => visit(suggestion))();
    if (/\b(call|dial|ring)\b/.test(a)) return gated(call)();
    if (/\b(when|show|what time)\b/.test(a) && user?.visit) {
      reply(label() + " · " + user.zone);
      return card();
    }
    if (
      /\b(remind|reminder|set|tomorrow|appointment|reschedule|change|update|schedule|time|remove|cancel)\b/.test(
        a,
      )
    )
      return gated(visit)();
    if (user?.ai) {
      const current = user.id;
      return open(
        "Help Mira interpret this message",
        info("“" + text + "”"),
        info(
          "Send just this message to NVIDIA for command matching? Leave out personal details and keys. You’ll still confirm changes and calls.",
        ),
        btn(
          "Send this message",
          async () => {
            const { action } = await api("interpret", { consent: true, text });
            if (!panel.open || user?.id !== current) return;
            close();
            switch (action) {
              case "reminder":
                return visit();
              case "show":
                return user.visit ? card() : visit();
              case "settings":
                return settings();
              case "call":
                return call();
              case "activity":
                return activity();
              case "help":
                return help();
              default:
                return reply("Try “set reminder” or “call me now”.");
            }
          },
          "primary",
        ),
        btn("Use local controls", close),
      );
    }
    reply(
      "I can help with reminders and calls. Try “set reminder”, “show my time”, “settings” or “call me now”.",
    );
  }
  msg.oninput = () => {
    $("send").disabled = !msg.value.trim();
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
    $("agentStatus").textContent = "Your reminder assistant";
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
