// SupportPilot chat widget: floating chat bubble that talks to /api/chat and /api/lead.
(function () {
  const panel = document.getElementById("chat-panel");
  const launcher = document.getElementById("chat-launcher");
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-text");
  const chips = document.getElementById("chat-suggestions");
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  if (!panel) return;

  // One id per visitor so the admin sees whole conversations. Storage can be blocked, so fall back gracefully.
  let sessionId;
  try {
    sessionId = localStorage.getItem("sp_session");
    if (!sessionId) {
      sessionId = "web-" + Math.random().toString(36).slice(2, 12);
      localStorage.setItem("sp_session", sessionId);
    }
  } catch (e) {
    sessionId = "web-" + Math.random().toString(36).slice(2, 12);
  }

  function post(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(body),
    }).then((r) => r.json().then((data) => ({ ok: r.ok, data })));
  }

  function addMessage(role, text) {
    const div = document.createElement("div");
    div.className = "msg msg-" + role;
    div.textContent = text;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }

  function showSuggestions(list) {
    chips.innerHTML = "";
    (list || []).slice(0, 3).forEach((q) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.textContent = q;
      b.addEventListener("click", () => send(q));
      chips.appendChild(b);
    });
  }

  function showLeadForm(lastQuestion) {
    const f = document.createElement("form");
    f.className = "lead-form";
    f.innerHTML =
      '<input name="name" placeholder="Your name" required maxlength="80">' +
      '<input name="contact" placeholder="Phone or email" required maxlength="120">' +
      '<button class="btn btn-small">Request a call back</button>';
    f.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(f);
      const { ok, data } = await post("/api/lead", {
        session_id: sessionId, name: fd.get("name"), contact: fd.get("contact"), message: lastQuestion,
      });
      if (ok) { f.remove(); addMessage("bot", data.reply); }
      else { addMessage("bot", data.error || "Something went wrong, please try again."); }
    });
    log.appendChild(f);
    log.scrollTop = log.scrollHeight;
  }

  async function send(text) {
    text = (text || "").trim();
    if (!text) return;
    open();
    addMessage("user", text);
    input.value = "";
    chips.innerHTML = "";
    const typing = addMessage("bot", "…");
    typing.classList.add("typing");
    try {
      const { ok, data } = await post("/api/chat", { session_id: sessionId, message: text });
      typing.remove();
      if (!ok) return addMessage("bot", data.error || "Sorry, I couldn't process that.");
      addMessage("bot", data.reply);
      if (data.lead_form) showLeadForm(text);       // focus on the call-back form
      else showSuggestions(data.suggestions);
      log.scrollTop = log.scrollHeight;
    } catch (e) {
      typing.remove();
      addMessage("bot", "Connection problem. Please try again in a moment.");
    }
  }

  let greeted = false;
  function open() {
    panel.hidden = false;
    launcher.classList.add("hidden");
    if (!greeted) {
      greeted = true;
      addMessage("bot", "Hi! 👋 I can help with prices, bookings, service areas and more. What do you need today?");
      showSuggestions([...document.querySelectorAll("[data-ask]")].map((a) => a.dataset.ask));
    }
    input.focus();
  }

  launcher.addEventListener("click", open);
  document.getElementById("chat-close").addEventListener("click", () => {
    panel.hidden = true;
    launcher.classList.remove("hidden");
  });
  document.querySelectorAll("[data-open-chat]").forEach((el) =>
    el.addEventListener("click", (e) => { e.preventDefault(); open(); }));
  document.querySelectorAll("[data-ask]").forEach((el) =>
    el.addEventListener("click", (e) => { e.preventDefault(); send(el.dataset.ask); }));
  form.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
})();
