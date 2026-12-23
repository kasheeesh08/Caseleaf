const renderDeskWithWorkflows = view;
const answerStyles = document.createElement("style");
answerStyles.textContent = `
  .case-question-options { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 10px; }
  .case-answer { border-top: 1px solid #d6e6e0; margin-top: 18px; padding-top: 12px; }
  .case-answer section + section { margin-top: 16px; }
  .case-answer h3 { margin-bottom: 6px; }
  .case-answer-lead { font-size: 1.05rem; font-weight: 600; }
  .case-answer-meta { border-top: 1px solid #d6e6e0; margin-top: 14px; padding-top: 8px; }
`;
document.head.append(answerStyles);

checkAssistantHealth = async function (indicator) {
  const mode = assistantMode;
  try {
    const health = await api("health/llm");
    if (!indicator.isConnected || mode !== assistantMode) return;
    indicator.textContent = health.available
      ? mode === "retrieval" ? "Model available · inactive in Retrieval only" : `${health.model} available`
      : "Local model unavailable";
  } catch {
    if (indicator.isConnected) indicator.textContent = "Local model status unavailable";
  }
};

view = function (destination) {
  renderDeskWithWorkflows(destination);
  if (destination !== "desk" || !$("question")) return;
  const form = $("question").closest("form");
  const panel = form.parentElement;
  const options = document.createElement("div");
  options.className = "case-question-options";
  options.setAttribute("aria-label", "Suggested questions");
  panel.querySelectorAll(":scope > button.chip").forEach((button) => options.append(button));
  $("assistant-tools").remove();
  const prompts = [
    ["Summarize case", "Summarize the complete case."],
    ["Missing documents", "Which documents are missing?"],
    ["Recommended next action", "What should the administrator do next?"],
    ["Check conflicts", "Do the documents contain conflicting information?"],
  ];
  for (const [label, question] of prompts) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chip";
    button.textContent = label;
    button.onclick = () => ask(null, question);
    options.append(button);
  }
  form.after(options);
  $("answers").classList.add("case-answer");
  $("assistant-mode").onchange = () => {
    assistantMode = $("assistant-mode").value;
    pendingAssistant?.abort();
    $("answers").replaceChildren();
    $("answers").removeAttribute("aria-busy");
    checkAssistantHealth($("assistant-health"));
  };
};

ask = async function (event, preset) {
  event?.preventDefault();
  if (preset) $("question").value = preset;
  const question = $("question").value.trim();
  const mode = assistantMode;
  if (!question) return;
  const key = cur.id;
  const box = $("answers");
  pendingAssistant?.abort();
  const request = new AbortController();
  pendingAssistant = request;
  box.setAttribute("aria-live", "polite");
  box.setAttribute("aria-busy", "true");
  box.textContent = mode === "ai" ? "Generating and verifying an answer…" : "Checking the case packet…";
  try {
    const result = await api(key + "/assistant", { ...post({ question, mode }), signal: request.signal });
    if (pendingAssistant === request && !request.signal.aborted && box.isConnected) showCaseAnswer(box, key, result);
  } catch (error) {
    if (pendingAssistant === request && !request.signal.aborted && box.isConnected) box.textContent = error.message;
  } finally {
    if (pendingAssistant === request) box.removeAttribute("aria-busy");
  }
};

function showCaseAnswer(box, key, result) {
  const sources = [];
  function evidence(source) {
    const index = sources.push(source) - 1;
    return `<button type="button" class="hit" data-case-answer-source="${index}">
      ${esc(source.text)}<small>${esc(source.name)} · v${esc(source.version)} ·
      Page ${esc(source.page)}, line ${esc(source.line)} ↗</small></button>`;
  }
  const modelMessages = {
    model_response_rejected: "The local model’s answer could not be verified.",
    model_timeout: "The local model timed out.",
  };
  const modes = { retrieval: "Retrieval only", ai: "AI-assisted", fallback: "Deterministic fallback" };
  const claims = result.claims;
  const checklist = result.checklist;
  const recommendation = result.recommendation;
  const supporting = [...claims.map((claim) => claim.citation),
    ...result.conflicts.flatMap((conflict) => conflict.values.map((value) => value.citation))];
  const seen = new Set();
  const links = supporting.filter((source) => {
    const location = [source.id, source.version, source.page, source.line].join("/");
    if (seen.has(location)) return false;
    seen.add(location);
    return true;
  }).map(evidence).join("");
  const summary = result.task === "summarize" || claims.length > 1 || (claims.length && result.unverified.length)
    ? `<ul>${claims.map((claim) => `<li>${esc(claim.text)}</li>`).join("")}</ul>` : "";
  box.innerHTML = `<section><h3>Answer</h3><p class="case-answer-lead">${esc(result.message)}</p>
      <small>Source: ${esc(result.source)}</small>${summary}
      ${result.conflicts.map(({field, values}) => `<p><b>${esc(field)}</b> ${esc(values.map((item) => item.value).join(" / "))}</p>`).join("")}
    </section>
    ${checklist ? `<section><h3>Packet checklist</h3>
      <p>${esc(checklist.present)} of ${esc(checklist.total)} required forms complete</p>
      <ul>${checklist.forms.map((form) => `<li><b>${esc(form.kind)} form</b> · ${esc(form.status)}</li>`).join("")}</ul></section>` : ""}
    ${recommendation && result.task !== "actions" ? `<section><h3>Recommended next action</h3>
      <p>${esc(recommendation.text)}</p><small>Source: ${esc(recommendation.source)}</small></section>` : ""}
    ${result.workflow ? `<p>${esc(result.workflow.message)} <small>Source: Case Agent workflow</small></p>` : ""}
    ${links ? `<section><h3>Supporting evidence</h3>${links}</section>` : ""}
    ${result.related.length ? `<section><h3>Related information</h3>
      <p>These sources describe a different field.</p>${result.related.map((item) => evidence(item.citation)).join("")}</section>` : ""}
    <footer class="case-answer-meta"><small>${modes[result.answer_mode]} · ${esc(result.ms)} ms total
      ${result.generation_ms === null ? "" : ` · ${esc(result.generation_ms)} ms generation`}</small>
      ${result.reason ? `<p role="status">${esc(modelMessages[result.reason] ?? "Local model unavailable.")}</p>` : ""}
    </footer>`;
  for (const button of box.querySelectorAll("[data-case-answer-source]")) {
    button.onclick = () => openReviewCitation(key, sources[Number(button.dataset.caseAnswerSource)], [4, 5].includes(result.presentation?.contract_revision));
  }
}
