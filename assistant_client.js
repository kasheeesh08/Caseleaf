const renderAssistantDesk = view;
const searchWithoutAssistant = ask;
let assistantMode = "retrieval";
let pendingAssistant;

view = function (destination) {
  pendingAssistant?.abort();
  renderAssistantDesk(destination);
  if (destination !== "desk") return;
  $("engine")?.remove();
  const form = $("question").closest("form");
  form.insertAdjacentHTML("beforebegin", `
    <div class="row">
      <label for="assistant-mode">Answer mode</label>
      <select id="assistant-mode">
        <option value="retrieval">Retrieval only</option>
        <option value="ai">AI-assisted</option>
      </select>
      <small id="assistant-health" role="status">Checking local model…</small>
    </div>
    <div id="assistant-tools" hidden>
      <button type="button" class="chip" data-task="summarize">Summarize case</button>
      <button type="button" class="chip" data-task="missing">Missing documents</button>
      <button type="button" class="chip" data-task="conflicts">Review conflicts</button>
      <button type="button" class="chip" data-task="actions">Next actions</button>
    </div>`);
  const select = $("assistant-mode");
  select.value = assistantMode;
  $("assistant-tools").hidden = assistantMode !== "ai";
  select.onchange = () => {
    assistantMode = select.value;
    pendingAssistant?.abort();
    pendingReview = null;
    $("assistant-tools").hidden = assistantMode !== "ai";
    $("answers").replaceChildren();
    checkAssistantHealth($("assistant-health"));
  };
  for (const button of $("assistant-tools").querySelectorAll("button")) {
    button.onclick = () => runAssistant(button.dataset.task);
  }
  checkAssistantHealth($("assistant-health"));
};

async function checkAssistantHealth(indicator) {
  try {
    const health = await api("health/llm");
    indicator.textContent = health.available ? `${health.model} available` : "Local model unavailable";
  } catch {
    indicator.textContent = "Local model status unavailable";
  }
}

ask = function (event, preset) {
  if (assistantMode === "retrieval") return searchWithoutAssistant(event, preset);
  event?.preventDefault();
  if (preset) $("question").value = preset;
  return runAssistant("question");
};

async function runAssistant(task) {
  const question = task === "question" ? $("question").value.trim() : "";
  if (task === "question" && !question) return;
  const key = cur.id;
  const box = $("answers");
  pendingAssistant?.abort();
  const request = new AbortController();
  pendingAssistant = request;
  box.setAttribute("aria-live", "polite");
  box.setAttribute("aria-busy", "true");
  box.textContent = "Reviewing the case packet…";
  try {
    const result = await api(key + "/assistant", { ...post({ task, question }), signal: request.signal });
    if (pendingAssistant === request && !request.signal.aborted && box.isConnected) {
      renderAssistantAnswer(box, key, result);
    }
  } catch (error) {
    if (!request.signal.aborted && box.isConnected) box.textContent = error.message;
  } finally {
    if (pendingAssistant === request) box.removeAttribute("aria-busy");
  }
}

function renderAssistantAnswer(box, key, result) {
  const messages = {
    unsupported_question: "This assistant answers supported administrative questions about the packet.",
    insufficient_evidence: "The current packet has insufficient evidence to verify every requested fact.",
    conflicting_evidence: "The current documents list different values. Confirm the correct value before using it.",
  };
  const sources = [];
  function evidenceButton(citation, label) {
    const index = sources.push(citation) - 1;
    return `<button type="button" class="hit" data-assistant-citation="${index}">
      ${esc(label)}<small>${esc(citation.name)} · v${esc(citation.version)} ·
      Page ${esc(citation.page)}, line ${esc(citation.line)} ↗</small></button>`;
  }
  const issues = {
    model_response_rejected: "The model response could not be verified.",
    model_timeout: "The local model timed out.",
  };
  const note = result.reason
    ? `${issues[result.reason] ?? "Local model unavailable."} Showing the deterministic review.` : "";
  const missing = result.missing === null ? "" : result.missing.length
    ? `<p><b>Missing forms</b> ${esc(result.missing.join(", "))}</p>`
    : "<p>All required form categories are present.</p>";
  const conflicts = result.conflicts.map(({ field, values }) => `<p><b>${esc(field)}</b></p>
    ${values.map(({ value, citation }) => evidenceButton(citation, value)).join("")}`).join("");
  const actions = result.actions.length
    ? `<p><b>Suggested next actions</b></p><ul>${result.actions.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>` : "";
  const related = result.status === "insufficient_evidence" && result.fallback?.related.length
    ? `<p><b>Related evidence</b></p>${result.fallback.related.map((item) => evidenceButton(item, item.text)).join("")}` : "";
  box.innerHTML = `
    ${note ? `<p role="status">${esc(note)}</p>` : ""}
    ${messages[result.status] ? `<p><strong>${esc(messages[result.status])}</strong></p>` : ""}
    ${result.task === "conflicts" && !result.conflicts.length ? "<p>No conflicting values were found in the supported fields.</p>" : ""}
    ${result.claims.map(({ citation, text }) => evidenceButton(citation, text)).join("")}
    ${missing}${conflicts}${related}${actions}
    <p><small>${result.generated ? "AI-assisted" : "Deterministic review"} · ${esc(result.ms)} ms total
    ${result.generation_ms === null ? "" : ` · ${esc(result.generation_ms)} ms generation`}</small></p>`;
  for (const button of box.querySelectorAll("[data-assistant-citation]")) {
    button.onclick = () => openReviewCitation(key, sources[Number(button.dataset.assistantCitation)], [4, 5].includes(result.presentation?.contract_revision));
  }
}
