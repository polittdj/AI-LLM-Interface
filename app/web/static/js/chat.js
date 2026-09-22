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
    bannerState: $("egress-banner-state"),
    exportFormat: $("export-format"),
    exportButton: $("export"),
    bannerClaim: $("egress-banner-claim"),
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
    advisories: $("gateway-advisories"),
    model: $("model-select"),
    attested: $("attested"),
    apiKey: $("api-key"),
    keyState: $("key-state"),
    save: $("save-settings"),
    test: $("test-connection"),
    forget: $("forget-key"),
    status: $("settings-status"),
    pane: $("pane"),
    projectBar: $("project-bar"),
    projectSelect: $("project-select"),
    newProject: $("new-project"),
    addDocument: $("add-document"),
    projectFile: $("project-file-input"),
    projectNote: $("project-note"),
    projectDocs: $("project-documents"),
  };

  let currentId = null;
  let sending = false;

  /* The classification the page was served with. The badge is
   * repainted from the server's effective classification, so the
   * session's own value has to be remembered separately — otherwise
   * clearing a project would leave the escalated marking on screen
   * with nothing left to justify it. */
  const sessionClassification = document.body.dataset.classification || "cui";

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
    await applyProjectState(body);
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

  // ── project workspace ──────────────────────────────────────

  /* A workspace is selected per conversation and its documents persist
   * between them. Two rules govern everything below:
   *
   *   1. Document and project names are analyst-authored and may quote
   *      controlled material, so they go in with textContent like every
   *      other untrusted string on this page.
   *   2. The effective classification shown here is advisory. The
   *      server recomputes it on every send and refuses there. Nothing
   *      this file does can widen what the gate permits, and nothing it
   *      fails to do can narrow it — a stale badge is a display defect,
   *      never a disclosure.
   */

  let projects = [];

  function paintClassification(effective) {
    const value = effective || sessionClassification;
    el.badge.textContent = value.toUpperCase();
    el.badge.className = `badge badge-${value}`;

    const escalated = value !== sessionClassification;
    el.projectNote.hidden = !escalated;
    if (escalated) {
      el.projectNote.textContent =
        `This project is marked ${value.toUpperCase()}, which is more ` +
        `restrictive than this session's ${sessionClassification.toUpperCase()}. ` +
        `Requests are gated at ${value.toUpperCase()} while it is selected, ` +
        `so a gateway not accredited for ${value.toUpperCase()} will be refused.`;
    }
  }

  function renderProjectDocuments(documents) {
    el.projectDocs.textContent = "";
    for (const document_ of documents || []) {
      const li = document.createElement("li");
      if (document_.is_empty) li.className = "empty-extraction";

      const name = document.createElement("span");
      name.textContent = document_.source_name;

      const kind = document.createElement("span");
      kind.className = "kind";
      kind.textContent = document_.is_empty
        ? "no text extracted"
        : document_.kind;

      const drop = document.createElement("button");
      drop.type = "button";
      drop.className = "drop";
      drop.textContent = "×";
      drop.title = `Remove ${document_.source_name}`;
      drop.addEventListener("click", () => removeDocument(document_.document_id));

      li.append(name, kind, drop);
      el.projectDocs.appendChild(li);
    }
  }

  function renderProjectOptions(selectedId) {
    el.projectSelect.textContent = "";

    const none = document.createElement("option");
    none.value = "";
    none.textContent = "No project — this conversation only";
    el.projectSelect.appendChild(none);

    for (const project of projects) {
      const option = document.createElement("option");
      option.value = project.project_id;
      option.textContent =
        `${project.name} (${project.classification.toUpperCase()}` +
        `, ${project.document_count} doc${project.document_count === 1 ? "" : "s"})`;
      el.projectSelect.appendChild(option);
    }

    el.projectSelect.value = selectedId || "";
    // A selected id the list does not contain means the workspace was
    // deleted elsewhere. Fall back to "no project" on screen rather
    // than showing a blank select that looks like a rendering fault.
    if (selectedId && el.projectSelect.value !== selectedId) {
      el.projectSelect.value = "";
    }
    el.addDocument.hidden = !el.projectSelect.value;
  }

  async function refreshProjects(selectedId) {
    const { ok, body } = await api("GET", "/projects");
    if (!ok) {
      // Leave the selector as it stands. Emptying it here would tell
      // the analyst their workspaces are gone when the server is
      // merely unreachable.
      return;
    }
    projects = (body && body.projects) || [];
    renderProjectOptions(selectedId);
  }

  /* Paints everything downstream of "which project is this
   * conversation on": the selector, the document strip, and the
   * badge. `payload` is a conversation read or a project-set response;
   * both carry `project` and `effective_classification`. */
  async function applyProjectState(payload) {
    const project = (payload && payload.project) || null;
    renderProjectOptions(project ? project.project_id : "");
    paintClassification(payload && payload.effective_classification);

    if (!project) {
      renderProjectDocuments([]);
      return;
    }

    const { ok, body } = await api("GET", `/projects/${project.project_id}`);
    renderProjectDocuments(ok && body ? body.documents : []);
  }

  async function selectProject(projectId) {
    if (!currentId) await createConversation();
    if (!currentId) return;

    const { ok, body, reached } = await api(
      "PUT",
      `/chat/conversations/${currentId}/project`,
      { project_id: projectId || null }
    );
    if (!ok || !body) {
      turn(
        "error",
        reached
          ? "Could not change the project for this conversation."
          : "Could not change the project — the server was not reached."
      );
      // Repaint from the server's view rather than leaving the select
      // showing a choice that was never applied.
      await open(currentId);
      return;
    }
    await applyProjectState(body);
    await refreshProjects(body.project ? body.project.project_id : "");
  }

  async function createProject() {
    const name = window.prompt("Name this project workspace");
    if (name === null) return;
    if (!name.trim()) return;

    const { ok, body, reached } = await api("POST", "/projects", {
      name: name.trim(),
    });
    if (!ok || !body) {
      turn(
        "error",
        reached
          ? "Could not create the project."
          : "Could not create the project — the server was not reached."
      );
      return;
    }
    await refreshProjects(body.project_id);
    await selectProject(body.project_id);
  }

  async function addDocument(file) {
    const projectId = el.projectSelect.value;
    if (!projectId) return;

    el.hint.textContent = `Extracting ${file.name}…`;
    const form = new FormData();
    form.append("file", file);

    let response;
    try {
      response = await fetch(`/projects/${projectId}/documents`, {
        method: "POST",
        body: form,
      });
    } catch (error) {
      el.hint.textContent = "";
      turn("error", `Could not add ${file.name} — the server was not reached.`);
      reportFailure("projectAddDocument", false, error);
      return;
    }

    if (!response.ok) {
      let message = `Could not add ${file.name} (HTTP ${response.status}).`;
      try {
        const payload = await response.json();
        if (payload && payload.message) message = payload.message;
      } catch { /* keep the status-only message */ }
      el.hint.textContent = "";
      turn("error", message);
      return;
    }

    el.hint.textContent = "";
    await refreshProjects(projectId);
    if (currentId) await reloadProjectPanel();
  }

  async function removeDocument(documentId) {
    const projectId = el.projectSelect.value;
    if (!projectId) return;
    const { ok, reached } = await api(
      "DELETE",
      `/projects/${projectId}/documents/${documentId}`
    );
    if (!ok) {
      turn(
        "error",
        reached
          ? "Could not remove that document."
          : "Could not remove that document — the server was not reached."
      );
      return;
    }
    await refreshProjects(projectId);
    await reloadProjectPanel();
  }

  /* Re-reads the conversation so the panel and the badge come from the
   * server rather than from what this file believes it just did. */
  async function reloadProjectPanel() {
    if (!currentId) {
      renderProjectDocuments([]);
      return;
    }
    const { ok, body } = await api("GET", `/chat/conversations/${currentId}`);
    if (ok && body) await applyProjectState(body);
  }

  // ── drag and drop ──────────────────────────────────────────

  /* Files can be dropped onto the transcript (attach to this
   * conversation) or onto the project bar (add to the workspace).
   *
   * The first thing this does is refuse the browser's default
   * everywhere, and that is not boilerplate. A file dropped on a page
   * that does not handle it makes the browser **navigate to the file**.
   * This conversation is held in memory and nothing about it is written
   * to disk, so navigating away destroys the transcript — a near-miss
   * drop, off by twenty pixels, would silently delete the analyst's
   * work and look like a crash. The default is therefore denied on the
   * window, and the two real zones opt back in.
   *
   * A dropped file bypasses the file input's `accept` filter, so an
   * unsupported format reaches the server. That is handled rather than
   * prevented: the extractor's own error names every format that does
   * read, which is a better answer than a silent refusal on the client.
   */

  function isFileDrag(event) {
    const types = event.dataTransfer && event.dataTransfer.types;
    return !!types && Array.prototype.indexOf.call(types, "Files") !== -1;
  }

  for (const name of ["dragover", "drop"]) {
    window.addEventListener(name, (event) => {
      if (isFileDrag(event)) event.preventDefault();
    });
  }

  /* `dragleave` fires when the pointer crosses into a *child* element,
   * so clearing the highlight on every dragleave makes it strobe. A
   * depth counter is the standard fix and is used rather than checking
   * relatedTarget, which is null in several browsers during a drag. */
  function wireDropZone(element, onFiles, options) {
    const stopInner = !!(options && options.stopPropagation);
    let depth = 0;

    const clear = () => {
      depth = 0;
      element.classList.remove("drop-active");
      if (options && options.onLeave) options.onLeave();
    };

    element.addEventListener("dragenter", (event) => {
      if (!isFileDrag(event)) return;
      if (stopInner) event.stopPropagation();
      depth += 1;
      element.classList.add("drop-active");
      if (options && options.onEnter) options.onEnter();
    });

    element.addEventListener("dragover", (event) => {
      if (!isFileDrag(event)) return;
      if (stopInner) event.stopPropagation();
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
    });

    element.addEventListener("dragleave", (event) => {
      if (!isFileDrag(event)) return;
      if (stopInner) event.stopPropagation();
      depth -= 1;
      if (depth <= 0) clear();
    });

    element.addEventListener("drop", async (event) => {
      if (!isFileDrag(event)) return;
      if (stopInner) event.stopPropagation();
      event.preventDefault();
      clear();

      const files = Array.from(event.dataTransfer.files || []);
      // Sequentially: each upload mutates server-side state, and firing
      // them together races the conversation the first one creates.
      for (const file of files) await onFiles(file);
    });
  }

  wireDropZone(el.pane, upload, {
    onEnter: () => {
      el.hint.textContent = "Drop to attach to this conversation";
    },
    onLeave: () => {
      if (el.hint.textContent === "Drop to attach to this conversation") {
        el.hint.textContent = "";
      }
    },
  });

  wireDropZone(
    el.projectBar,
    async (file) => {
      if (!el.projectSelect.value) {
        // Silently doing nothing here would read as a broken drop zone.
        turn(
          "error",
          "Select or create a project before adding documents to it."
        );
        return;
      }
      await addDocument(file);
    },
    { stopPropagation: true }
  );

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
    let thinking = false;

    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        buffer = drainFrames(buffer, (name, payload) => {
          if (name === "delta") {
            if (thinking) { body.textContent = ""; thinking = false; }
            body.textContent += payload.content;
            el.transcript.scrollTop = el.transcript.scrollHeight;
          } else if (name === "thinking") {
            /* A reasoning model emits nothing readable for minutes.
             * Showing the deliberation's size — not its text, which is
             * scratch work and not a finding — is what separates
             * "working" from "hung" on screen. Replaced by the first
             * answer token. */
            if (!body.textContent || thinking) {
              thinking = true;
              body.textContent = `Thinking… (${payload.characters.toLocaleString()} characters)`;
              el.transcript.scrollTop = el.transcript.scrollHeight;
            }
          } else if (name === "error") {
            if (thinking) { body.textContent = ""; thinking = false; }
            turn("error", payload.message);
          } else if (name === "done") {
            el.title.textContent = payload.title;
          }
        });
      }
    } finally {
      /* Release the composer before anything that can throw.
       * Hardening, and claimed as nothing more: the theory that this
       * ordering stranded the 2026-09-22 composer was mutation-tested
       * and disproved — `body.parentElement` is the wrapper div, which
       * emptying #transcript detaches without orphaning the body, so
       * the old first line never threw. It is still the wrong order to
       * write, because the flag that decides whether the analyst can
       * type again must not depend on a cosmetic class surviving. */
      sending = false;
      el.send.disabled = false;
      try {
        if (body.parentElement) body.parentElement.classList.remove("streaming");
      } catch { /* a detached node must not strand the composer */ }
      if (!body.textContent) body.textContent = "(no answer returned)";
      await refreshRail();
    }
  }

  // ── settings ───────────────────────────────────────────────

  function say(message, good) {
    el.status.textContent = message;
    el.status.className = message ? (good ? "ok" : "bad") : "";
  }

  /* **Reads `credential_present`; does not re-derive it.**
   *
   * This banner used to be gated on `selected_gateway_id &&
   * operator_attested` alone — both cookie-resident, neither consulting
   * the credential store. Measured 2026-09-22: with the store emptied
   * and the signed cookie replayed, it rendered "REMOTE GATEWAY ACTIVE
   * … transmitted off this workstation" at first paint while every send
   * was refused 409 and the endpoint had received nothing. The honest
   * indicator — "No key saved for this gateway" — was correct all along
   * and sits inside a `hidden` drawer. The false one was on screen.
   *
   * That is `HANDOFF.md §8.1o`'s drift with the sign reversed: a false
   * assurance that CUI is leaving, rather than a false refusal. In a
   * tool whose CUI defence is that the analyst can see what leaves,
   * over-claiming egress is the worse direction of the two.
   *
   * The fix is deliberately a field read and not a computation. Every
   * design reviewed that had this function ask the engine "is egress
   * active" — or derive it from a new helper — reintroduced §8.1o one
   * layer down, because the chat gate resolves the *effective*
   * classification across the conversation's workspace and has halts
   * this surface cannot see. A banner that computes its own verdict
   * becomes the third surface answering the question. So it renders
   * only what the settings payload already states, and where it cannot
   * know, it does not claim. */
  function applyEgressBanner(state) {
    const configured = Boolean(state.selected_gateway_id && state.operator_attested);
    el.banner.hidden = !configured;
    if (!configured) return;

    const gateway = (state.gateways || []).find(
      (candidate) => candidate.id === state.selected_gateway_id
    );
    el.bannerDetail.textContent = gateway
      ? `${gateway.label} — ${gateway.base_url}.`
      : `${state.selected_gateway_id}.`;

    const ready = Boolean(state.credential_present);
    el.banner.classList.toggle("not-ready", !ready);
    el.bannerState.textContent = ready
      ? "REMOTE GATEWAY ACTIVE."
      : "REMOTE GATEWAY SELECTED BUT NOT USABLE.";
    el.bannerClaim.textContent = ready
      ? "Message content and attachment text are transmitted off this " +
        "workstation to the named endpoint. Every transmission is " +
        "recorded in the egress audit trail."
      : "No credential is loaded for this gateway, so nothing is being " +
        "transmitted and every message will be refused. Credentials are " +
        "held in memory only and do not survive a restart of the " +
        "application — open Settings and enter the key again.";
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
    // Two tiers, and the difference is the whole point. `problems` are
    // the registry's own blocking evidence — no attestation overrides
    // them. `advisories` are missing paperwork: they weaken the audit
    // position and do not gate the endpoint. Rendering the second as
    // the first is what made the panel claim the only shipped gateway
    // could not receive CUI while the router resolved it happily.
    if (selected && selected.problems.length) {
      el.problems.hidden = false;
      el.problems.textContent =
        "This endpoint cannot receive " + state.classification + " content:\n• " +
        selected.problems.join("\n• ");
    } else {
      el.problems.hidden = true;
      el.problems.textContent = "";
    }

    if (selected && (selected.advisories || []).length) {
      el.advisories.hidden = false;
      el.advisories.textContent =
        "Usable. Recording this paperwork would strengthen the audit " +
        "trail; it is not required to send:\n• " +
        selected.advisories.join("\n• ");
    } else {
      el.advisories.hidden = true;
      el.advisories.textContent = "";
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

  /* Downloads the rendered document. Deliberately a fetch-then-blob
   * rather than setting window.location: the route answers a JSON error
   * for an absent renderer (503) or an empty conversation (409), and a
   * plain navigation would replace the analyst's conversation with an
   * error page and lose the transcript, which is held in memory only. */
  el.exportButton.addEventListener("click", async () => {
    if (!currentId) {
      turn("error", "Start a conversation before exporting it.");
      return;
    }
    const format = el.exportFormat.value;
    el.exportButton.disabled = true;
    try {
      let response;
      try {
        response = await fetch(`/chat/conversations/${currentId}/export/${format}`);
      } catch (error) {
        turn("error", "Export failed — the server was not reached.");
        reportFailure("chatExport", false, error);
        return;
      }

      if (!response.ok) {
        let message = `Export failed (HTTP ${response.status}).`;
        try {
          const payload = await response.json();
          if (payload && payload.message) message = payload.message;
        } catch { /* keep the status-only message */ }
        turn("error", message);
        return;
      }

      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") || "";
      const match = disposition.match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = match ? match[1] : `conversation.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      // Revoked on the next tick: revoking synchronously can cancel the
      // download in some browsers before it has read the blob.
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } finally {
      el.exportButton.disabled = false;
    }
  });

  el.composer.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = el.input.value.trim();
    if (!text) return;
    if (sending) {
      /* Never silent. A bare `return` here is indistinguishable from a
       * broken key, a dead server and a tool that has decided to ignore
       * you — and when `sending` was stuck, it was all the analyst got. */
      turn("error", "Still waiting on the previous reply. Reload the page if it never arrives.");
      return;
    }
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

  el.projectSelect.addEventListener("change", async () => {
    await selectProject(el.projectSelect.value);
  });
  el.newProject.addEventListener("click", createProject);
  el.projectFile.addEventListener("change", async () => {
    const file = el.projectFile.files[0];
    // Cleared before the await so re-adding the same file fires change
    // again; a file input does not when the value is unchanged.
    el.projectFile.value = "";
    if (file) await addDocument(file);
  });

  loadSettings();
  refreshProjects("");
  refreshRail();
})();
