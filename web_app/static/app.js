const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

const state = {
  sessionId: localStorage.getItem("agentbyte.session") || "",
  caseFile: localStorage.getItem("agentbyte.case") || "case_file.json",
  mode: localStorage.getItem("agentbyte.mode") || "auto",
  filter: "all",
  busy: false,
};

const transcript = $("#transcript");
const messageInput = $("#messageInput");
const sendBtn = $("#sendBtn");
const toast = $("#toast");

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function prettyJson(value) {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove("show"), 3600);
}

function scrollTranscript() {
  requestAnimationFrame(() => {
    transcript.scrollTop = transcript.scrollHeight;
  });
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `Request failed with ${response.status}`);
  }
  return data;
}

function validStored(select, stored, fallback) {
  return [...select.options].some((option) => option.value === stored) ? stored : fallback;
}

async function refreshState() {
  const caseSelect = $("#caseSelect");
  const modeSelect = $("#modeSelect");
  state.caseFile = validStored(caseSelect, state.caseFile, "case_file.json");
  state.mode = validStored(modeSelect, state.mode, "auto");
  caseSelect.value = state.caseFile;
  modeSelect.value = state.mode;

  const params = new URLSearchParams({
    session_id: state.sessionId,
    case: state.caseFile,
    mode: state.mode,
  });
  const data = await requestJson(`/api/state?${params}`);
  state.sessionId = data.session_id;
  localStorage.setItem("agentbyte.session", state.sessionId);
  localStorage.setItem("agentbyte.case", state.caseFile);
  localStorage.setItem("agentbyte.mode", state.mode);
  renderState(data);
}

function renderState(data) {
  const caseData = data.case || {};
  document.title = `${caseData.case_title || "Agent Byte"} — Agent Byte`;
  $("#caseTitle").textContent = caseData.case_title || "Unknown case";
  $("#caseScene").textContent = `Scene: ${caseData.scene || "—"}`;
  $("#suspectCount").textContent = caseData.suspects?.length || 0;
  $("#clueCount").textContent = (caseData.clues?.length || 0) + (caseData.late_clues?.length || 0);
  $("#evidenceCount").textContent = `${caseData.clues?.length || 0} primary`;

  const notice = $("#notice");
  if (data.notice) {
    notice.textContent = data.notice;
    notice.classList.remove("hidden");
  } else {
    notice.classList.add("hidden");
  }

  const pill = $("#brainPill");
  pill.innerHTML = `<span></span>${escapeHtml(data.brain || "Ready")}`;
  const isOnline = /gemini/i.test(data.brain || "");
  pill.classList.toggle("online", isOnline);
  pill.classList.toggle("offline", !isOnline);

  renderSuspects(caseData.suspects || []);
  renderClues(caseData.clues || []);
  renderNotebook(data.notebook || { notes: [] });
  renderTranscript(data.events || []);
}

function initials(name) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

function roleFromName(name) {
  const match = name.match(/\b(Chef|Gardener|Librarian|Janitor|Prof\.|Professor)\b/i);
  if (match) return match[0].replace(".", "");
  const [first, last] = name.split(/\s+/);
  return last || first || "Suspect";
}

function renderSuspects(suspects) {
  $("#suspectList").innerHTML = suspects.map((name) => `
    <button class="suspect-card" type="button" data-suspect="${escapeHtml(name)}">
      <span class="avatar">${escapeHtml(initials(name))}</span>
      <span>
        <span class="suspect-name">${escapeHtml(name)}</span>
        <span class="suspect-role">Interrogate alibi · ${escapeHtml(roleFromName(name))}</span>
      </span>
    </button>
  `).join("");

  $$("#suspectList .suspect-card").forEach((button) => {
    button.addEventListener("click", () => {
      const suspect = button.dataset.suspect;
      sendMessage(`Check the alibi of ${suspect}.`);
    });
  });
}

function reliabilityClass(reliability) {
  return String(reliability || "").toLowerCase();
}

function renderClues(clues) {
  $("#clueList").innerHTML = clues.map((clue) => `
    <article class="clue-card ${escapeHtml(reliabilityClass(clue.reliability))}">
      <div class="clue-top">
        <span class="badge id">${escapeHtml(clue.id)}</span>
        <span class="badge ${escapeHtml(reliabilityClass(clue.reliability))}">${escapeHtml(clue.reliability)}</span>
      </div>
      <p>${escapeHtml(clue.text)}</p>
      <span class="source">Source: ${escapeHtml(clue.source)}</span>
    </article>
  `).join("");
}

function noteTimestamp(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString([], {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

function renderNotebook(notebook) {
  const notes = notebook.notes || [];
  const active = notebook.active_count || 0;
  const retracted = notebook.retracted_count || 0;
  $("#activeNoteCount").textContent = active;
  $("#activeLegend").textContent = active;
  $("#retractedLegend").textContent = retracted;
  $("#avgConfidence").textContent = Number(notebook.average_confidence || 0).toFixed(2);

  const filtered = notes.filter((note) => {
    if (state.filter === "active") return note.status === "active";
    if (state.filter === "retracted") return note.status === "retracted";
    return true;
  });

  if (!filtered.length) {
    $("#notebookList").innerHTML = `<div class="empty-small">No ${state.filter === "all" ? "" : state.filter + " "}notes yet. Agent Byte writes important findings here during the investigation.</div>`;
    return;
  }

  $("#notebookList").innerHTML = filtered.map((note) => {
    const confidence = Math.max(0, Math.min(1, Number(note.confidence || 0)));
    return `
      <article class="note-card ${escapeHtml(note.status)}">
        <div class="note-top">
          <span class="badge id">#${escapeHtml(note.id)}</span>
          <span class="badge kind">${escapeHtml(note.kind)}</span>
          <span class="badge ${escapeHtml(note.status)}">${escapeHtml(note.status)}</span>
        </div>
        <h4>${escapeHtml(note.text)}</h4>
        <div class="note-meta">
          <span class="badge ${confidence >= 0.8 ? "high" : confidence >= 0.5 ? "medium" : "low"}">${confidence.toFixed(2)} confidence</span>
          <span class="mini-label">${escapeHtml(noteTimestamp(note.timestamp))}</span>
        </div>
        <span class="source">Source: ${escapeHtml(note.source || "Agent Byte")}</span>
        <div class="confidence" title="${Math.round(confidence * 100)}% confidence"><span style="width:${Math.round(confidence * 100)}%"></span></div>
        ${note.status === "retracted" ? `<div class="retraction"><strong>Retraction:</strong> ${escapeHtml(note.retract_reason || "No reason recorded.")}</div>` : ""}
      </article>
    `;
  }).join("");
}

function messageHtml(type, text, avatar) {
  return `
    <div class="message ${escapeHtml(type)}">
      <div class="message-avatar">${escapeHtml(avatar)}</div>
      <div class="message-body">${escapeHtml(text)}</div>
    </div>
  `;
}

function toolEventHtml(event) {
  return `
    <div class="event-card">
      <div class="event-title">⚙ ${escapeHtml(event.name)}(${escapeHtml(prettyJson(event.arguments || {}))})</div>
    </div>
  `;
}

function toolResultHtml(event) {
  return `
    <div class="event-card">
      <div class="event-title result">↳ ${escapeHtml(event.name)} returned</div>
      <pre>${escapeHtml(prettyJson(event.result))}</pre>
    </div>
  `;
}

function renderTranscript(events) {
  if (!events.length) {
    transcript.innerHTML = `
      <div class="empty-state">
        <div class="empty-orbit"></div>
        <h3>The detective is ready.</h3>
        <p>Ask Agent Byte to inspect the evidence, verify alibis, or deliver a final accusation.</p>
      </div>
    `;
    return;
  }

  transcript.innerHTML = events.map((event) => {
    if (event.type === "user") return messageHtml("user", event.text, "You");
    if (event.type === "answer") return messageHtml("answer", event.text, "🤖");
    if (event.type === "tool_call") return toolEventHtml(event);
    if (event.type === "tool_result") return toolResultHtml(event);
    return "";
  }).join("");
  scrollTranscript();
}

function appendTyping() {
  transcript.insertAdjacentHTML("beforeend", `
    <div id="typingIndicator" class="message answer typing">
      <div class="message-avatar">🤖</div>
      <div class="message-body">
        <span class="typing-dot"></span><span class="typing-dot"></span><span class="typing-dot"></span>
      </div>
    </div>
  `);
  scrollTranscript();
}

function removeTyping() {
  $("#typingIndicator")?.remove();
}

function appendError(message) {
  transcript.insertAdjacentHTML("beforeend", `
    <div class="message answer">
      <div class="message-avatar">⚠</div>
      <div class="message-body">${escapeHtml(message)}</div>
    </div>
  `);
  scrollTranscript();
}

function setBusy(busy) {
  state.busy = busy;
  sendBtn.disabled = busy;
  messageInput.disabled = busy;
  sendBtn.querySelector("span").textContent = busy ? "Solving" : "Send";
}

async function sendMessage(text) {
  const message = String(text ?? messageInput.value).trim();
  if (!message || state.busy) return;

  setBusy(true);
  transcript.querySelector(".empty-state")?.remove();
  transcript.insertAdjacentHTML("beforeend", messageHtml("user", message, "You"));
  appendTyping();
  try {
    const response = await requestJson("/api/chat", {
      method: "POST",
      body: JSON.stringify({
        session_id: state.sessionId,
        case_file: state.caseFile,
        mode: state.mode,
        message,
      }),
    });

    state.sessionId = response.session_id;
    localStorage.setItem("agentbyte.session", state.sessionId);
    renderState(response.state);
    renderTranscript(response.events || []);

    const added = response.notebook_updates?.added?.length || 0;
    const retracted = response.notebook_updates?.retracted?.length || 0;
    if (added || retracted) {
      const parts = [];
      if (added) parts.push(`${added} note${added === 1 ? "" : "s"} saved`);
      if (retracted) parts.push(`${retracted} retraction${retracted === 1 ? "" : "s"}`);
      showToast(`Notebook updated: ${parts.join(" · ")}`);
    }
    messageInput.value = "";
    autoGrow();
  } catch (error) {
    appendError(error.message || "Agent Byte could not answer.");
    showToast(error.message || "Request failed");
  } finally {
    removeTyping();
    setBusy(false);
    messageInput.focus();
  }
}

function autoGrow() {
  messageInput.style.height = "auto";
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 160)}px`;
}

function bindControls() {
  $("#caseSelect").addEventListener("change", async (event) => {
    const previous = state.caseFile;
    state.caseFile = event.target.value;
    try {
      await refreshState();
    } catch (error) {
      state.caseFile = previous;
      event.target.value = previous;
      showToast(error.message);
    }
  });

  $("#modeSelect").addEventListener("change", async (event) => {
    const previous = state.mode;
    state.mode = event.target.value;
    try {
      await refreshState();
    } catch (error) {
      state.mode = previous;
      event.target.value = previous;
      showToast(error.message);
    }
  });

  $("#chatForm").addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage();
  });

  messageInput.addEventListener("input", autoGrow);
  messageInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  });

  $$(".quick-actions button").forEach((button) => {
    button.addEventListener("click", () => sendMessage(button.dataset.prompt));
  });

  $$(".tab").forEach((button) => {
    button.addEventListener("click", () => {
      state.filter = button.dataset.filter;
      $$(".tab").forEach((tab) => tab.classList.toggle("active", tab === button));
      renderNotebook(window.__agentByteState?.notebook || { notes: [] });
    });
  });

  $("#resetBtn").addEventListener("click", async () => {
    if (!confirm("Reset this web session and clear its notebook?")) return;
    try {
      const data = await requestJson("/api/reset", {
        method: "POST",
        body: JSON.stringify({ session_id: state.sessionId, case_file: state.caseFile, mode: state.mode }),
      });
      state.sessionId = data.session_id;
      localStorage.setItem("agentbyte.session", state.sessionId);
      renderState(data);
      showToast("Fresh investigation started.");
    } catch (error) {
      showToast(error.message);
    }
  });

  $("#exportBtn").addEventListener("click", () => {
    if (!state.sessionId) return;
    window.open(`/api/export?session_id=${encodeURIComponent(state.sessionId)}`, "_blank");
  });
}

// Keep a small global snapshot so notebook tab filters can re-render instantly.
const originalRenderState = renderState;
renderState = function(data) {
  window.__agentByteState = data;
  originalRenderState(data);
};

bindControls();
refreshState().catch((error) => {
  showToast(error.message || "Could not connect to Agent Byte.");
  appendError(error.message || "Could not connect to the local server.");
});
