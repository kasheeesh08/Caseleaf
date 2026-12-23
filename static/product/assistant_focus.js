const assistantModelReasons = {
  not_configured: "Local model not configured",
  ollama_unavailable: "Ollama unavailable",
  model_not_local: "Configured model unavailable locally",
  model_unavailable: "Local model connection interrupted",
  model_timeout: "Local model generation timed out",
  model_response_rejected: "The model response could not be verified",
};
let assistantGuideDismissed = false;
try { assistantGuideDismissed = sessionStorage.getItem("caseleaf-assistant-guide") === "hidden"; }
catch { /* The guide can still be dismissed for this page. */ }

const mountAssistantConversation = mountProductConversation;
mountProductConversation = function (key) {
  mountAssistantConversation(key);
  const panel = $("panel-assistant").querySelector(".chat-panel");
  const status = document.createElement("button");
  status.type = "button";
  status.className = "plain assistant-health-link";
  status.textContent = "Check system status";
  status.dataset.assistantGo = "settings";
  $("assistant-health").after(status);
  bindAssistantLinks(panel.querySelector(".chat-header"), key);
  if (assistantGuideDismissed) return;
  const guide = document.createElement("details");
  guide.className = "assistant-guide";
  guide.innerHTML = `<summary>Getting started with a referral packet</summary>
    <ol><li><button type="button" class="plain" data-assistant-go="upload">Upload documents</button></li>
    <li><button type="button" class="plain" data-assistant-go="information">Review extracted information</button></li>
    <li><button type="button" class="plain" data-assistant-go="composer">Ask questions</button></li>
    <li><button type="button" class="plain" data-assistant-go="agent">Open the Case Agent</button></li>
    <li>Review the recommendation and record a decision when ready.</li></ol>
    <button type="button" class="plain" data-guide-dismiss>Dismiss guide</button>`;
  panel.before(guide);
  bindAssistantLinks(guide, key);
  guide.querySelector("[data-guide-dismiss]").onclick = () => {
    assistantGuideDismissed = true;
    try { sessionStorage.setItem("caseleaf-assistant-guide", "hidden"); } catch { /* Optional persistence. */ }
    guide.remove();
    $("question")?.focus();
  };
};

const readLegacyAssistantHealth = checkAssistantHealth;
const assistantHealthRequests = new WeakMap();
checkAssistantHealth = async function (indicator) {
  if (!productFocused) return readLegacyAssistantHealth(indicator);
  const mode = assistantMode;
  const request = Symbol();
  assistantHealthRequests.set(indicator, request);
  const current = () => indicator.isConnected && assistantHealthRequests.get(indicator) === request;
  try {
    const health = await api("health/llm", {signal: AbortSignal.timeout(9000)});
    if (!current()) return;
    indicator.textContent = health.available
      ? mode === "retrieval" ? "Model ready · idle in Retrieval only" : "Local model ready"
      : assistantModelReasons[health.status] || "Local model unavailable";
  } catch {
    if (current()) indicator.textContent = "Model status unavailable";
  }
};

function showAssistantWelcome(node, key) {
  const item = all.find((entry) => entry.id === key);
  if (!item) return;
  const count = item.docs.length;
  const outstanding = item.checks.filter((check) => check.status !== "Present");
  const label = outstanding.map((check) => `${check.kind} form${check.status === "Review" ? " needs review" : " missing"}`).join(" · ");
  node.innerHTML = `<span>${productIcon("sparkle")}</span><h3>What would you like to know?</h3>
    <p><strong>${esc(item.name)}</strong> · ${count} saved ${count === 1 ? "document" : "documents"}<br>
    ${esc(label || "All required forms are complete.")}</p>`;
  const checks = new Map(item.checks.map((check) => [check.kind, check.status]));
  const suggested = $("panel-assistant").querySelectorAll("[data-question]");
  suggested[0].hidden = checks.get("Referral") === "Missing";
  suggested[1].hidden = count === 0;
  suggested[2].hidden = !outstanding.length;
  suggested[4].hidden = count < 2;
}

function bindAssistantLinks(container, key) {
  for (const button of container.querySelectorAll("[data-assistant-go]")) {
    button.onclick = () => {
      if (cur?.id !== key) return;
      const target = button.dataset.assistantGo;
      if (target === "upload") {
        upload();
        if (button.dataset.assistantKind) {
          const kind = $("upload-kind");
          if (kind) {
            kind.value = button.dataset.assistantKind;
            kind.dispatchEvent(new Event("change"));
          }
        }
      }
      else if (target === "settings") productNavigate("settings");
      else if (target === "composer") $("question").focus();
      else openProductTab(target, true);
    };
  }
}

function focusedAssistantCopy(result) {
  const detail = result.presentation;
  if ([2, 3, 4, 5].includes(detail.contract_revision) && typeof detail.copy_text === "string") return detail.copy_text;
  if (detail.answer_groups) return detail.answer_groups.map(({title, rows}) =>
    [title, ...rows.map(({label, value}) => `${label}: ${value}`)].join("\n")).join("\n\n");
  if (detail.rows) return detail.rows.map(({label, value}) => `${label}: ${value}`).join("\n");
  if (detail.format) return result.message;
  const text = [result.message, detail.reason];
  if (result.task === "summarize") {
    text.push(...detail.groups.map(({title, items}) => `${title}\n${items.map((item) =>
      `${item.label}: ${item.value}`).join("\n")}`), detail.readiness, result.recommendation?.text);
  }
  if (result.task !== "actions") text.push(...result.conflicts.map(({field, values}) =>
    `${field}: ${values.map(({value}) => value).join(" / ")}`));
  if (!detail.groups && result.claims.length > 1) text.push(...result.claims.map(({text: claim}) => claim));
  return text.filter(Boolean).join("\n");
}

const renderLegacyProductResult = productResult;
productResult = function (box, key, result, requestedMode, answerModel) {
  if (!productFocused || !result.presentation) {
    renderLegacyProductResult(box, key, result, requestedMode, answerModel);
    return;
  }
  const {task, status, claims, conflicts, related, presentation: detail} = result;
  const limited = ["unsupported_question", "insufficient_evidence", "clarification"].includes(status);
  const missing = (["missing", "completeness", "availability", "form_count", "combined", "blockers"].includes(task) ||
    detail.contract_revision === 5 && task === "inventory") && detail.has_outstanding;
  const kind = status === "clarification" ? "clarification" : status === "partial" ? "partial" :
    status === "conflicting_evidence" ? "conflict" : limited ? "unavailable" : missing ? "outstanding" : "confirmed";
  const label = { conflict: detail.incomplete ? "Conflicting and incomplete" : "Conflicting information", unavailable: "Could not verify",
    clarification: "Clarification needed", partial: "Partially verified",
    outstanding: "Packet requirements", confirmed: detail.format_compliant === false ? "Verified facts · format limited" :
      task === "summarize" ? "Case summary" : "Verified answer" }[kind];
  box.dataset.answerKind = kind;
  const sources = [];
  const cite = (source, text = source.text) => {
    const index = sources.push(source) - 1;
    return `<button type="button" class="assistant-citation" data-focused-source="${index}">${esc(text)}
      <small>${esc(source.name)} · v${esc(source.version)} · Page ${esc(source.page)}, line ${esc(source.line)} ↗</small></button>`;
  };
  const unique = new Map(claims.map(({citation}) => [[citation.id, citation.version, citation.page, citation.line].join("/"), citation]));
  if ([2, 3, 4, 5].includes(detail.contract_revision) && detail.bare_answer) {
    box.innerHTML = `<p class="case-answer-lead">${esc(result.message)}</p>
      ${unique.size ? `<details class="assistant-evidence"><summary>Supporting evidence</summary>${[...unique.values()].map((source) => cite(source)).join("")}</details>` : ""}`;
    for (const button of box.querySelectorAll("[data-focused-source]")) {
      button.onclick = () => openReviewCitation(key, sources[Number(button.dataset.focusedSource)], [4, 5].includes(detail.contract_revision));
    }
    return;
  }
  const simple = task === "question" && status === "ok" && claims.length === 1;
  const grouped = (detail.format ? [] : detail.groups || []).map(({title, items}) => `<section class="assistant-summary-group">
    <h3>${esc(title)}</h3><dl>${items.map(({label: name, value, citation}) =>
      `<div><dt>${esc(name)}</dt><dd>${cite(citation, value)}</dd></div>`).join("")}</dl></section>`).join("");
  const projectedRows = [...(detail.rows || []), ...(detail.answer_groups || []).flatMap(group => group.rows)];
  const separateConflicts = [3, 4, 5].includes(detail.contract_revision) ? conflicts.filter(group =>
    !group.values.every(item => projectedRows.some(row => row.conflict && row.label === group.field && row.value === item.value))) : conflicts;
  const conflictsMarkup = task !== "actions" ? separateConflicts.map(({field, values}) => `<section class="assistant-conflict">
    <h3>${esc(field)}</h3>${values.map(({value, citation}) => cite(citation, value)).join("")}</section>`).join("") : "";
  const chip = (target, text, kind = "") => `<button type="button" data-assistant-go="${target}" data-assistant-kind="${esc(kind)}">${text}</button>`;
  const navigation = [];
  if (missing || task === "summarize") {
    navigation.push(chip("documents", "View checklist"));
    if (detail.has_missing) navigation.push(chip("upload", "Upload missing document", detail.upload_kind || ""));
  }
  if ([task, ...(detail.operations || [])].some((item) => ["actions", "approval"].includes(item))) navigation.push(chip("agent", "Review Case Agent"));
  if (conflicts.length && task === "actions") navigation.push(chip("information", "View case information"));
  if (result.reason) navigation.push(chip("settings", "Check system status"));
  const method = {retrieval: limited ? "Case information checked" : "Case evidence", ai: "Model-assisted · evidence checked",
    cached: result.planner?.cache_hit ? "Saved interpretation · current evidence" : "Verified saved answer",
    fallback: "Answered without the model"}[result.answer_mode];
  const duration = (ms) => ms == null ? "—" : productDuration(ms);
  const metrics = [
    ["Requested mode", {smart: "Smart", ai: "AI-assisted", retrieval: "Retrieval only"}[requestedMode]],
    ["Execution", result.answer_mode], ["Model", answerModel || "Not configured"],
    ["Total time", duration(result.ms)], ["Generation", duration(result.generation_ms)],
    ["Model load", duration(result.model_load_ms)], ["Tokens", result.tokens],
    ["Packet cache", result.cache?.context ? "Hit" : "Miss"], ["Answer cache", result.cache?.answer ? "Hit" : "Miss"],
    ...Object.entries(result.timings || {}).map(([name, value]) => [name.replace(/_ms$/, "").replaceAll("_", " "), duration(value)]),
  ];
  if (detail.interpretation) metrics.unshift(["Question interpretation", detail.interpretation.replaceAll("_", " ")]);
  const values = (detail.rows || []).map(({label: name, value, citation}) => [esc(name), citation ? cite(citation, value) : esc(value)]);
  const groupedRows = (detail.answer_groups || []).map(({title, rows}) => `<section class="assistant-summary-group">
    <h3>${esc(title)}</h3><ul class="assistant-claims">${rows.map(({label: name, value, citation}) =>
      `<li>${esc(name)} · ${citation ? cite(citation, value) : esc(value)}</li>`).join("")}</ul></section>`).join("");
  const formatted = detail.format === "table" && values.length
    ? `<table class="assistant-answer-table"><thead><tr><th scope="col">Field</th><th scope="col">Verified information</th></tr></thead><tbody>${values.map(([name, value]) => `<tr><th scope="row">${name}</th><td>${value}</td></tr>`).join("")}</tbody></table>`
    : detail.format === "bullets" && values.length
      ? `<ul class="assistant-claims">${values.map(([name, value]) => `<li>${name} · ${value}</li>`).join("")}</ul>` : groupedRows;
  box.innerHTML = `<span class="assistant-answer-label">${label}</span>${formatted || `<p class="case-answer-lead">${esc(result.message)}</p>`}
    ${detail.reason ? `<p>${esc(detail.reason)}</p>` : ""}
    ${detail.format_notice ? `<p class="assistant-method">${esc(detail.format_notice)}</p>` : ""}
    ${simple && !formatted ? cite(claims[0].citation, "Open source document") : ""}
    ${grouped}
    ${!detail.format && detail.readiness ? `<section class="assistant-summary-group"><h3>Document readiness</h3><p>${esc(detail.readiness)}</p></section>` : ""}
    ${!detail.format && task === "summarize" && result.recommendation ? `<section class="assistant-summary-group"><h3>Recommended next action</h3>
      <p>${esc(result.recommendation.text)}</p>${chip("agent","Review Case Agent")}</section>` : ""}
    ${conflictsMarkup}
    ${!detail.format && !grouped && !simple && task !== "combined" && claims.length ? `<ul class="assistant-claims">${claims.map((claim) => `<li>${esc(claim.text)}</li>`).join("")}</ul>` : ""}
    ${!formatted && !grouped && unique.size ? `<details class="assistant-evidence"><summary>Supporting evidence</summary>${[...unique.values()].map((source) => cite(source)).join("")}</details>` : ""}
    ${related.length && ![3, 4, 5].includes(detail.contract_revision) ? `<details class="assistant-evidence"><summary>Related information</summary>
      <p>These sources describe a different field.</p>${related.map(({citation}) => cite(citation)).join("")}</details>` : ""}
    ${navigation.length ? `<div class="button-row assistant-links">${navigation.join("")}</div>` : ""}
    <p class="assistant-method">${esc(method)}${result.reason ? ` · ${esc(assistantModelReasons[result.reason] || "Local model unavailable")}` : ""}</p>
    <details class="answer-technical"><summary>Technical details</summary><dl>${metrics.map(([name, value]) =>
      `<div><dt>${esc(name)}</dt><dd>${esc(value ?? "Unavailable")}</dd></div>`).join("")}</dl></details>`;
  for (const button of box.querySelectorAll("[data-focused-source]")) {
    button.onclick = () => openReviewCitation(key, sources[Number(button.dataset.focusedSource)], [4, 5].includes(detail.contract_revision));
  }
  bindAssistantLinks(box, key);
};
