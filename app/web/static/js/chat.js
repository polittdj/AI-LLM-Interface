/* Chat shell behaviour.
 *
 * Vanilla ES2020, no build step, no bundler, no dependency. That is a
 * deployment constraint rather than a preference: the target
 * workstation has no local administrator rights and runs a portable
 * runtime tree, so anything requiring an npm install or a compiler is
 * a feature that works everywhere except the machine that matters.
 *
 * Two rules the DOM code follows throughout:
 *
 *   1. Message and attachment text is inserted with textContent, never
 *      innerHTML. A model's reply and an extracted document are both
 *      untrusted strings; an assistant that emits "<img onerror=…>"
 *      must render those characters, not execute them.
 *   2. The API key is written to the server and never read back. The
 *      field is cleared after a save and the UI shows only the
 *      fingerprint the server returns.
 */

(() => {
  "use strict";

  /* Terminal-handler reporting.
   *
   * cui-compliance-constraints §2d permits logging error *classes*
   * and forbids logging field values, because console output reaches
   * enterprise observability stacks, screenshots, and retention
   * beyond the analyst's session. An Error's message and stack are
   * unbounded and can carry a filename, an extracted document
   * fragment, or a model reply, so only error.name is emitted —
   * never the Error itself.
   */
  function reportFailure(operation, afterSuccess, error) {
    console.error(
      "schedule-forensics: " +
        operation +
        (afterSuccess
          ? " — server completed the work, page failed to update"
          : " — server not reached"),
      error && error.name ? error.name : "UnknownError"
    );
  }

  const $ = (id) => document.getElementById(id);

  const el = {
    banner: $("egress-banner"),
    bannerDetail: $("egress-banner-detail"),
    rail: $("conversation-list"),
    newChat: $("new-conversation"),
    clearAll: $("clear-all"),
    title: $("conversation-title"),
    badge: $("classification-badge"),
    transcript: $("transcript"),
    tray: $("attachment-tray"),
    trayList: $("attachment-list"),
    composer: $("composer"),
    input: $("composer-input"),
    hint: $("composer-hint"),
    send: $("send"),
    file: $("file-input"),
    openSettings: $("open-settings"),
    closeSettings: $("close-settings"),
    settings: $("settings"),
    backdrop: $("settings-backdrop"),
    classification: $("classification-select"),
    gateway: $("gateway-select"),
    problems: $("gateway-problems"),
    model: $("model-select"),
    attested: $("attested"),
    apiKey: $("api-key"),
    keyState: $("key-state"),
    save: $("save-settings"),
    test: $("test-connection"),
    forget: $("forget-key"),
    status: $("settings-status"),
  };

  let currentId = null;
  let sending = false;

  // ── transport ──────────────────────────────────────────────

  async function api(method, url, body) {
    const init = { method, headers: {} };
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    // `reached` is what lets a caller tell "the server said no" from
    // "the server never heard us". They are different facts and they
    // need different words; status 0 marks the second.
    let response;
    try {
      response = await fetch(url, init);
    } catch (error) {
      reportFailure(`api ${method}`, false, error);
      return { ok: false, status: 0, body: null, reached: false };
    }

    let text = "";
    try {
      text = await response.text();
    } catch (error) {
      // The response arrived; the body did not. Report the real
      // status rather than pretending the server was unreachable.
      reportFailure(`api ${method}`, true, error);
      return { ok: false, status: response.status, body: null, reached: true };
    }

    let parsed = null;
    try {
      parsed = text ? JSON.parse(text) : null;
    } catch {
      parsed = null;
    }
    return { ok: response.ok, status: response.status, body: parsed, reached: true };
  }

  // ── conversation rail ──────────────────────────────────────

  async function refreshRail() {
    const { ok, body } = await api("GET", "/chat/conversations");
    if (!ok) {
      // Leave the rail exactly as it is. Clearing it here would show
      // the analyst an empty conversation list when the server is
      // merely unreachable — indistinguishable, on screen, from
      // having lost their work.
      return;
    }
    const conversations = (body && body.conversations) || [];
    el.rail.textContent = "";

    for (const conversation of conversations) {
      const li = document.createElement("li");
      if (conversation.conversation_id === currentId) li.className = "active";

      const button = document.createElement("button");
      button.type = "button";
      // textContent: the title is derived from the analyst's own words
      // and is therefore arbitrary text.
      button.textContent = conversation.title;

      const meta = document.createElement("span");
      meta.className = "meta";
      const messages = conversation.message_count;
      const files = conversation.attachment_count;
      meta.textContent =
        `${messages} message${messages === 1 ? "" : "s"}` +
        (files ? ` · ${files} file${files === 1 ? "" : "s"}` : "");
      button.appendChild(meta);

      button.addEventListener("click", () => open(conversation.conversation_id));
      li.appendChild(button);
      el.rail.appendChild(li);
    }
  }

  function turn(role, text, extraClass) {
    const wrapper = document.createElement("div");
    wrapper.className = `turn ${role}${extraClass ? " " + extraClass : ""}`;

    const label = document.createElement("div");
    label.className = "role";
    label.textContent = role === "user" ? "You" : role === "error" ? "Error" : "Assistant";

    const body = document.createElement("div");
    body.className = "body";
    body.textContent = text;

    wrapper.append(label, body);
    el.transcript.appendChild(wrapper);
    el.transcript.scrollTop = el.transcript.scrollHeight;
    return body;
  }

  async function open(conversationId) {
    currentId = conversationId;
    const { ok, body } = await api("GET", `/chat/conversations/${conversationId}`);
    if (!ok) {
      currentId = null;
      await refreshRail();
      return;
    }

    el.title.textContent = body.title;
    el.transcript.textContent = "";
    for (const message of body.messages) turn(message.role, message.content);
    renderAttachments(body.attachments);
    await refreshRail();
  }

  async function createConversation() {
    const { ok, body, reached } = await api("POST", "/chat/conversations");
    if (!ok || !body) {
      turn(
        "error",
        reached
          ? "Could not start a new conversation. Please try again."
          : "Could not start a new conversation — the server was not reached."
      );
      return;
    }
    await open(body.conversation_id);
  }

  // ── attachments ────────────────────────────────────────────

  function renderAttachments(attachments) {
    el.trayList.textContent = "";
    el.tray.hidden = !attachments.length;

    for (const attachment of attachments) {
      const li = document.createElement("li");
      if (attachment.is_empty) li.className = "empty-extraction";

      const name = document.createElement("span");
      name.textContent = attachment.filename;

      const kind = document.createElement("span");
      kind.className = "kind";
      kind.textContent = attachment.is_empty ? "no text extracted" : attachment.kind;

      const drop = document.createElement("button");
      drop.type = "button";
      drop.className = "drop";
      drop.textContent = "×";
      drop.title = `Remove ${attachment.filename}`;
      drop.addEventListener("click", async () => {
        await api(
          "DELETE",
          `/chat/conversations/${currentId}/attachments/${attachment.attachment_id}`
        );
        await open(currentId);
      });

      li.append(name, kind, drop);
      el.trayList.appendChild(li);

      for (const warning of attachment.warnings || []) {
        const note = document.createElement("li");
        note.className = "attachment-warning";
        note.textContent = warning;
        el.trayList.appendChild(note);
      }
    }
  }

  async function upload(file) {
    if (!currentId) await createConversation();
    el.hint.textContent = `Extracting ${file.name}…`;

    const form = new FormData();
    form.append("file", file);
    let response;
    try {
      response = await fetch(`/chat/conversations/${currentId}/attachments`, {
        method: "POST",
        body: form,
      });
    } catch (error) {
      // Without this the hint reads "Extracting …" forever.
      el.hint.textContent = "";
      turn("error", `Could not upload ${file.name} — the server was not reached.`);
      reportFailure("chatUpload", false, error);
      return;
    }

    if (!response.ok) {
      let message = `Upload failed (HTTP ${response.status}).`;
      try {
        const payload = await response.json();
        if (payload && payload.message) message = payload.message;
      } catch { /* keep the status-only message */ }
      el.hint.textContent = "";
      turn("error", message);
      return;
    }

    el.hint.textContent = "";
    await open(currentId);
  }

  // ── streamed completion ────────────────────────────────────

  /* Parses the SSE frames this server emits: "event: <name>" followed
   * by "data: <json>", separated by a blank line. Written by hand
   * rather than using EventSource because EventSource cannot issue a
   * POST, and the message body has to be a POST. */
  function drainFrames(buffer, onFrame) {
    let rest = buffer;
    let boundary = rest.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = rest.slice(0, boundary);
      rest = rest.slice(boundary + 2);

      let name = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) name = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (data) {
        try {
          onFrame(name, JSON.parse(data));
        } catch { /* a malformed frame must not abort a live stream */ }
      }
      boundary = rest.indexOf("\n\n");
    }
    return rest;
  }

  async function send(text) {
    if (!currentId) await createConversation();

    sending = true;
    el.send.disabled = true;
    turn("user", text);

    let response;
    try {
      response = await fetch(`/chat/conversations/${currentId}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: text }),
      });
    } catch (error) {
      // `sending` and the disabled send button were set above, and the
      // try/finally further down guards only the read loop — which is
      // never entered when the fetch itself rejects. Without this
      // branch the composer stays dead until the analyst reloads.
      turn("error", "Message not sent — the server was not reached.");
      sending = false;
      el.send.disabled = false;
      reportFailure("chatSend", false, error);
      return;
    }

    // A refusal arrives as an HTTP error before the stream opens, which
    // is why it can be rendered as a message rather than dug out of a
    // half-rendered stream.
    if (!response.ok || !response.body) {
      let message = `Request failed (HTTP ${response.status}).`;
      try {
        const payload = await response.json();
        if (payload && payload.message) message = payload.message;
      } catch { /* keep the status-only message */ }
      turn("error", message);
      sending = false;
      el.send.disabled = false;
      await refreshRail();
      return;
    }

    const body = turn("assistant", "", "streaming");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        buffer = drainFrames(buffer, (name, payload) => {
          if (name === "delta") {
            body.textContent += payload.content;
            el.transcript.scrollTop = el.transcript.scrollHeight;
          } else if (name === "error") {
            turn("error", payload.message);
          } else if (name === "done") {
            el.title.textContent = payload.title;
          }
        });
      }
    } finally {
      body.parentElement.classList.remove("streaming");
      sending = false;
      el.send.disabled = false;
      await refreshRail();
    }
  }

  // ── settings ───────────────────────────────────────────────

  function say(message, good) {
    el.status.textContent = message;
    el.status.className = message ? (good ? "ok" : "bad") : "";
  }

  function applyEgressBanner(state) {
    const active = Boolean(state.selected_gateway_id && state.operator_attested);
    el.banner.hidden = !active;
    if (active) {
      const gateway = (state.gateways || []).find(
        (candidate) => candidate.id === state.selected_gateway_id
      );
      el.bannerDetail.textContent = gateway
        ? `${gateway.label} — ${gateway.base_url}.`
        : `${state.selected_gateway_id}.`;
    }
  }

  function renderSettings(state) {
    el.classification.value = state.classification;
    el.badge.textContent = state.classification.toUpperCase();
    el.badge.className = `badge badge-${state.classification}`;

    el.gateway.textContent = "";
    const none = document.createElement("option");
    none.value = "";
    none.textContent = "Local only — no remote gateway";
    el.gateway.appendChild(none);

    for (const gateway of state.gateways || []) {
      const option = document.createElement("option");
      option.value = gateway.id;
      option.textContent = gateway.usable_for_classification
        ? gateway.label
        : `${gateway.label} — not usable for ${state.classification}`;
      el.gateway.appendChild(option);
    }
    el.gateway.value = state.selected_gateway_id || "";

    const selected = (state.gateways || []).find(
      (candidate) => candidate.id === state.selected_gateway_id
    );
    if (selected && selected.problems.length) {
      el.problems.hidden = false;
      el.problems.textContent =
        "This endpoint cannot receive " + state.classification + " content:\n• " +
        selected.problems.join("\n• ");
    } else {
      el.problems.hidden = true;
      el.problems.textContent = "";
    }

    el.attested.checked = state.operator_attested;
    el.keyState.textContent = state.credential
      ? `A key is saved — ${state.credential}`
      : "No key saved for this gateway.";

    if (state.selected_model) {
      let option = [...el.model.options].find(
        (candidate) => candidate.value === state.selected_model
      );
      if (!option) {
        option = document.createElement("option");
        option.value = state.selected_model;
        option.textContent = state.selected_model;
        el.model.appendChild(option);
      }
      el.model.value = state.selected_model;
    }

    applyEgressBanner(state);
  }

  async function loadSettings() {
    const { body } = await api("GET", "/ai-settings");
    if (body) renderSettings(body);
  }

  async function saveSettings() {
    say("");
    if (el.classification.value !== el.badge.textContent.toLowerCase()) {
      const result = await api("POST", "/classification", {
        classification: el.classification.value,
      });
      if (!result.ok) {
        say((result.body && result.body.message) || "Classification refused.", false);
        return;
      }
    }

    const payload = {
      gateway_id: el.gateway.value || null,
      operator_attested: el.attested.checked,
    };
    if (el.model.value) payload.model = el.model.value;
    // Only send the key when one was typed. An empty field means "leave
    // what is stored alone", not "erase it" — Forget key does that.
    if (el.apiKey.value) payload.api_key = el.apiKey.value;

    const { ok, body } = await api("POST", "/ai-settings", payload);
    el.apiKey.value = "";
    if (!ok) {
      say((body && body.message) || "Save failed.", false);
      return;
    }
    renderSettings(body);
    say("Saved.", true);
  }

  async function testConnection() {
    say("Testing…");
    const { ok, body } = await api("POST", "/ai-settings/test");
    if (!ok) {
      say((body && body.message) || "Connection test failed.", false);
      return;
    }

    el.model.textContent = "";
    for (const id of body.models || []) {
      const option = document.createElement("option");
      option.value = id;
      option.textContent = id;
      el.model.appendChild(option);
    }
    say(
      `Reachable. ${(body.models || []).length} model(s) available. ` +
        `Key sent: ${body.credential}`,
      true
    );
  }

  function toggleSettings(show) {
    el.settings.hidden = !show;
    el.backdrop.hidden = !show;
    if (show) {
      loadSettings();
      el.gateway.focus();
    }
  }

  // ── wiring ─────────────────────────────────────────────────

  el.newChat.addEventListener("click", createConversation);

  el.clearAll.addEventListener("click", async () => {
    await api("POST", "/chat/conversations/clear");
    currentId = null;
    el.transcript.textContent = "";
    el.title.textContent = "New conversation";
    renderAttachments([]);
    await refreshRail();
  });

  el.composer.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = el.input.value.trim();
    if (!text || sending) return;
    el.input.value = "";
    el.input.style.height = "auto";
    await send(text);
  });

  // Enter sends, Shift+Enter inserts a newline — the convention an
  // analyst arrives with from every other chat surface.
  el.input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      el.composer.requestSubmit();
    }
  });

  el.input.addEventListener("input", () => {
    el.input.style.height = "auto";
    el.input.style.height = Math.min(el.input.scrollHeight, 220) + "px";
  });

  el.file.addEventListener("change", async () => {
    const file = el.file.files && el.file.files[0];
    if (file) await upload(file);
    el.file.value = "";
  });

  el.openSettings.addEventListener("click", () => toggleSettings(true));
  el.closeSettings.addEventListener("click", () => toggleSettings(false));
  el.backdrop.addEventListener("click", () => toggleSettings(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !el.settings.hidden) toggleSettings(false);
  });

  el.gateway.addEventListener("change", async () => {
    await api("POST", "/ai-settings", { gateway_id: el.gateway.value || null });
    await loadSettings();
  });

  el.save.addEventListener("click", saveSettings);
  el.test.addEventListener("click", testConnection);
  el.forget.addEventListener("click", async () => {
    const { body } = await api("POST", "/ai-settings/forget");
    el.apiKey.value = "";
    if (body) renderSettings(body);
    say("Credentials dropped for this session.", true);
  });

  loadSettings();
  refreshRail();
})();
