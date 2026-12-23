const renderDeskWithAssistant = view;
const agentStatuses = {
  queued: "Queued", running: "Running", awaiting_approval: "Awaiting approval",
  approved: "Approved · simulated", rejected: "Rejected", stale: "Documents changed", failed: "Failed",
};

view = function (destination) {
  renderDeskWithAssistant(destination);
  if (destination === "desk" && cur) mountCaseAgent(cur.id);
};

function mountCaseAgent(key) {
  const polished = document.body.classList.contains("polish");
  const dashboard = $("page").querySelector(".grid");
  dashboard.insertAdjacentHTML("beforebegin", `
    <section class="panel" aria-label="Case agent" id="case-agent">
      <div class="row"><h2>Case agent</h2><span role="status" class="pill" id="agent-status">Checking history…</span>
        <button type="button" class="primary end" id="run-case-agent">Run Case Agent</button></div>
      <p id="agent-feedback" role="status"></p>
      <div id="agent-result"></div>
      <details><summary>Workflow history</summary><ul id="agent-history"></ul></details>
    </section>`);
  const panel = $("case-agent");
  const runButton = panel.querySelector("#run-case-agent");
  const status = panel.querySelector("#agent-status");
  const feedback = panel.querySelector("#agent-feedback");
  const result = panel.querySelector("#agent-result");
  const history = panel.querySelector("#agent-history");
  const path = `${key}/workflows`;
  let run, timer, request = 0, busy = false;

  function active(item) {
    return ["queued", "running"].includes(item?.status);
  }

  function schedule() {
    clearTimeout(timer);
    if (panel.isConnected && (active(run) || run?.status === "awaiting_approval")) {
      timer = setTimeout(poll, active(run) ? 650 : 2300);
    }
  }

  async function poll() {
    if (!panel.isConnected || busy || !run) return;
    const marker = request;
    try {
      const latest = await api(`${path}/${run.id}`);
      if (!panel.isConnected || marker !== request) return;
      const changed = latest.status !== run.status;
      if (latest.revision !== run.revision) render(latest);
      if (changed) await loadHistory();
    } catch (error) {
      if (panel.isConnected && marker === request) feedback.textContent = error.message;
    } finally {
      if (marker === request) schedule();
    }
  }

  async function loadHistory(useLatest = false) {
    const marker = request;
    const entries = await api(path);
    if (!panel.isConnected || marker !== request) return;
    history.replaceChildren();
    for (const entry of entries) {
      const li = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "plain";
      button.textContent = `${new Date(entry.created_at).toLocaleString()} · ${agentStatuses[entry.status]}${polished ? "" : ` · ${entry.id.slice(0, 8)}`}`;
      button.dataset.runId = entry.id;
      button.onclick = () => update(() => api(`${path}/${entry.id}`));
      li.append(button);
      history.append(li);
    }
    if (!entries.length) history.innerHTML = "<li>No workflow runs yet.</li>";
    if (useLatest && entries.length) {
      const latest = await api(`${path}/${entries[0].id}`);
      if (panel.isConnected && marker === request) render(latest);
    } else if (useLatest) {
      status.textContent = "Ready";
    }
    schedule();
  }

  async function update(action) {
    if (busy) return;
    busy = true;
    const marker = ++request;
    clearTimeout(timer);
    runButton.disabled = true;
    result.querySelectorAll("button[data-decision]").forEach((button) => { button.disabled = true; });
    feedback.textContent = "Saving…";
    try {
      const latest = await action();
      if (!panel.isConnected || marker !== request) return;
      render(latest);
      feedback.textContent = "";
      await loadHistory();
      const events = await api(`${key}/activity`);
      if (panel.isConnected && marker === request) {
        const activity = dashboard.querySelector("details");
        if (activity) activity.innerHTML = `<summary>Activity history</summary>${events.map((entry) =>
          `<p class="item">${esc(entry.msg)} <small class="end">${esc(entry.at)} UTC</small></p>`).join("")}`;
      }
    } catch (error) {
      if (!panel.isConnected || marker !== request) return;
      feedback.textContent = error.message;
      if (run) {
        try {
          const latest = await api(`${path}/${run.id}`);
          if (panel.isConnected && marker === request) render(latest);
        } catch { /* Keep the original error visible. */ }
      }
    } finally {
      if (panel.isConnected && marker === request) {
        busy = false;
        runButton.disabled = active(run);
        result.querySelectorAll("button[data-decision]").forEach((button) => { button.disabled = false; });
        schedule();
      }
    }
  }

  function render(item) {
    run = item;
    status.textContent = agentStatuses[item.status];
    if (polished) status.className = `badge ${item.status}`;
    runButton.disabled = busy || active(item);
    const packet = item.packet;
    const sources = [];
    function cite(source, label) {
      const i = sources.push(source) - 1;
      return `<button type="button" class="hit" data-agent-source="${i}">${esc(label)}
        <small>${esc(source.name)} · v${esc(source.version)} · Page ${esc(source.page)}, line ${esc(source.line)} ↗</small></button>`;
    }
    const findings = packet ? `
      ${packet.missing.length ? `<p><b>Missing forms</b> ${esc(packet.missing.join(", "))}</p>` : ""}
      ${packet.field_issues.map((issue) => `<p><b>${esc(issue.kind)}</b> ${esc(issue.issues.join(", "))}</p>`).join("")}
      ${packet.conflicts.map(({field, values, value_count}) => `<p><b>Conflicting ${esc(field)}</b> (${esc(value_count)} values)</p>
        ${values.map((entry) => cite(entry.citation, entry.value)).join("")}`).join("")}
      ${packet.summary.length ? `<details><summary>Case summary and evidence</summary>
        ${packet.summary.map((entry) => cite(entry.citation, entry.text)).join("")}</details>` : ""}` : "";
    const editable = item.status === "awaiting_approval";
    const decision = (name, label) => `<button type="button" data-decision="${name}"${polished && name === "approve" ? ' class="primary"' : ""}>
      ${polished && name === "approve" ? productIcon("check") : polished && name === "reject" ? productIcon("close") : ""}${label}</button>`;
    const draft = item.draft === null ? "" :
      `<label for="agent-draft">Follow-up draft</label><textarea id="agent-draft" rows="5" maxlength="3000"
        ${editable ? "" : "readonly"}>${esc(item.draft)}</textarea>`;
    const controls = editable ? `
      <h3>Human approval</h3><p>Approval records a local simulation.</p>
      ${draft}
      <label for="agent-note">Decision note (optional)</label>
      <input id="agent-note" maxlength="300">
      <div class="row">${decision("approve", "Approve")}${decision("reject", "Reject")}
        ${draft ? decision("edit", "Save draft") + decision("request_revision", "Request revision") : ""}</div>`
      : `${draft}${item.status === "rejected" && draft ? decision("request_revision", "Request revision") : ""}
        ${item.status === "failed" ? decision("retry", "Retry failed workflow") : ""}`;
    const timeline = item.timeline.map((entry) => `<li>
      <b>${esc(entry.step)}</b> · ${esc(entry.tool)}<br>
      <small>${esc(new Date(entry.started_at).toLocaleTimeString())}
      ${entry.finished_at ? `– ${esc(new Date(entry.finished_at).toLocaleTimeString())} · ${esc(entry.duration_ms)} ms` : ""}
      · ${esc(entry.outcome)}${entry.attempt ? ` · Attempt ${esc(entry.attempt)}` : ""}</small>
      ${entry.error ? `<p>${esc(entry.error)}</p>` : ""}
      ${entry.summary ? `<p>${esc(entry.summary)}</p>` : ""}
      ${entry.model?.error ? `<p>Local model fallback (${esc(entry.model.error)}).</p>` : ""}
      ${entry.model?.ms != null ? `<small>Model time ${esc(entry.model.ms)} ms</small>` : ""}
      ${(entry.evidence || []).map((source) => cite(source, source.text)).join("")}</li>`).join("");
    const decisions = item.decisions.map((entry) => `<li>${esc(entry.operation.replaceAll("_", " "))}
      · ${esc(new Date(entry.at).toLocaleString())}${entry.note ? ` · ${esc(entry.note)}` : ""}</li>`).join("");
    const wasOpen = result.querySelector("#agent-timeline")?.open;
    result.innerHTML = polished ? polishedAgentReview(item, { active: active(item), cite, draft, decision, wasOpen, decisions }) : `
      ${active(item) ? "<p>Reviewing the case packet…</p>" : ""}
      ${item.failure ? `<p>${esc(item.failure)}</p>` : ""}
      ${item.plan ? `<h3>Recommended next action</h3><p>${esc(item.plan.recommendation)}</p>` : ""}
      ${findings}${controls}
      ${item.simulated_outcome ? "<p>Approval recorded in case activity.</p>" : ""}
      ${item.workflow_ms != null ? `<p><small>Workflow time ${esc(item.workflow_ms)} ms</small></p>` : ""}
      <details id="agent-timeline" ${wasOpen ? "open" : ""}><summary>Execution timeline</summary><ol>${timeline}</ol>
        ${decisions ? `<h4>Human decisions</h4><ul>${decisions}</ul>` : ""}
        ${item.retry_count ? `<p>Retries ${esc(item.retry_count)}</p>` : ""}</details>
      <details><summary>Document versions used</summary><ul>${item.document_versions.map((doc) =>
        `<li>${esc(doc.name)} · v${esc(doc.version)}</li>`).join("")}</ul></details>`;
    for (const button of result.querySelectorAll("[data-agent-source]")) {
      button.onclick = () => openReviewCitation(key, sources[Number(button.dataset.agentSource)]);
    }
    for (const button of result.querySelectorAll("[data-decision]")) {
      button.onclick = () => {
        const operation = button.dataset.decision;
        const draftInput = result.querySelector("#agent-draft");
        if (operation === "approve" && draftInput && draftInput.value.trim() !== item.draft) {
          feedback.textContent = "Save the draft before approving.";
          return;
        }
        const data = { command_id: crypto.randomUUID(), revision: item.revision, operation,
          note: result.querySelector("#agent-note")?.value || "" };
        if (operation === "edit") data.draft = draftInput.value;
        update(() => api(`${path}/${item.id}/decision`, post(data)));
      };
    }
  }

  runButton.onclick = () => update(() => api(path, post({})));
  loadHistory(true).catch((error) => { if (panel.isConnected) feedback.textContent = error.message; });
}

function polishedAgentReview(item, { active, cite, draft, decision, wasOpen, decisions }) {
  const { packet, plan } = item;
  const editable = item.status === "awaiting_approval";
  const reasons = {
    conflicts: "Current documents contain competing values. Verify which source applies before continuing the handoff.",
    insufficient_evidence: "Some required administrative information could not be verified from the current documents.",
    missing_documents: "The referral packet is missing required forms listed in the packet findings.",
    complete: "All required forms and fields were verified and no conflicting values were found.",
  };
  const findings = packet ? `<section class="agent-section"><h3>Packet findings</h3>
    <p><b>Missing forms</b> ${esc(packet.missing.join(", ") || "None")}</p>
    ${packet.field_issues.map((issue) => `<p><b>${esc(issue.kind)}</b> ${esc(issue.issues.join(", "))}</p>`).join("")}
    ${packet.conflicts.length ? packet.conflicts.map(({field, values, value_count}) =>
      `<h4>Conflicting ${esc(field)} (${esc(value_count)} values)</h4><div class="agent-citations">${values.map((entry) => cite(entry.citation, entry.value)).join("")}</div>`).join("") : '<p><b>Conflicting fields</b> None</p>'}</section>` : "";
  const support = packet?.summary.length ? `<section class="agent-section" aria-label="Supporting evidence">
    <h3>Supporting evidence</h3><div class="agent-citations">${packet.summary.slice(0, 3).map((entry) => cite(entry.citation, entry.text)).join("")}</div>
    ${packet.summary.length > 3 ? `<details><summary>More case evidence</summary><div class="agent-citations">${packet.summary.slice(3).map((entry) => cite(entry.citation, entry.text)).join("")}</div></details>` : ""}</section>` : "";
  const editor = draft ? `<section class="agent-section agent-draft"><h3>Follow-up</h3>${draft}
    ${editable ? `<div class="button-row">${decision("edit", "Save draft")}</div>` : ""}</section>` : "";
  const controls = editable ? `<section class="agent-section agent-decision"><h3>Human decision</h3>
    <p>Approval records a local simulation. No communication is sent.</p>
    <label for="agent-note">Decision note (optional)</label>
    <textarea id="agent-note" rows="2" maxlength="300" placeholder="Record the reason for your decision"></textarea>
    <div class="button-row">${decision("approve", "Approve")}${draft ? decision("request_revision", "Request revision") : ""}${decision("reject", "Reject")}</div></section>`
    : item.status === "rejected" && draft ? `<div class="agent-section">${decision("request_revision", "Request revision")}</div>`
      : item.status === "failed" ? `<div class="agent-section">${decision("retry", "Retry failed workflow")}</div>` : "";
  const labels = { complete: "Complete", running: "Running", failed: "Failed", fallback: "Completed with fallback",
    invalidated: "Invalidated", documents_changed: "Documents changed" };
  const fallbackReasons = {
    deterministic_demo_seed: "This seeded workflow was prepared using the demo rules.",
    not_configured: "No local model is configured.",
    model_not_local: "The configured model is unavailable locally.",
    ollama_unavailable: "The local model service could not be reached.",
    model_timeout: "The local model did not respond in time.",
    model_unavailable: "The local model became unavailable.",
    model_response_rejected: "The local response did not pass the evidence and format checks.",
  };
  const seeded = item.plan?.model?.error === "deterministic_demo_seed";
  const timeline = item.timeline.map((entry) => `<li><b>${esc(entry.step)}</b>
    <span class="step-status" data-outcome="${esc(entry.outcome)}">${esc(entry.model?.error === "deterministic_demo_seed" ? "Seeded simulation" : entry.model?.used ? "Local inference verified" : labels[entry.outcome] || entry.outcome)}</span>
    <p class="muted">${entry.finished_at ? `Completed ${esc(productDate(entry.finished_at))}${seeded ? "" : ` · ${esc(productDuration(entry.duration_ms))}`}` : `Started ${esc(productDate(entry.started_at))}`}</p>
    ${entry.summary ? `<p>${esc(entry.summary.replace(/\b1 missing categories\b/g, "1 missing category").replace(/\b1 documents\b/g, "1 document"))}</p>` : ""}
    <details><summary>Step details</summary><p>${esc(entry.tool)}${entry.attempt ? ` · Attempt ${entry.attempt}` : ""}</p>
    ${entry.error ? `<p>${esc(entry.error)}</p>` : ""}
    ${entry.model?.error ? `<p>${esc(fallbackReasons[entry.model.error] || "The local model result was unavailable. Caseleaf used its verified rules.")}</p>` : ""}
    ${entry.model?.ms != null ? `<p>Model time ${esc(productDuration(entry.model.ms))}${entry.model.tokens == null ? "" : ` · ${entry.model.tokens} tokens`}</p>` : ""}
    ${(entry.evidence || []).map((source) => cite(source, source.text)).join("")}</details></li>`).join("");
  return `${active ? '<p role="status">Reviewing the case packet…</p>' : ""}
    ${item.failure ? `<p class="agent-problem">${esc(item.failure)}</p>` : ""}
    ${plan ? `<section class="agent-section agent-recommendation"><h3>Recommended next action</h3>
      <strong>${esc(plan.recommendation)}</strong><h4>Reason for recommendation</h4><p>${esc(reasons[plan.branch] || "Review the packet findings and supporting evidence.")}</p></section>` : ""}
    ${packet ? `<div class="agent-review-grid">${support}${findings}</div>` : ""}${editor}${controls}
    ${item.simulated_outcome ? '<p class="agent-outcome">Approval recorded in case activity.</p>' : ""}
    <details id="agent-timeline" class="agent-section" ${wasOpen ? "open" : ""}><summary>Execution timeline${seeded ? " · Seeded simulation" : item.workflow_ms == null ? "" : ` · ${esc(productDuration(item.workflow_ms))}`}</summary>
    ${timeline ? `<ol class="connected-timeline">${timeline}</ol>` : "<p>No steps have completed yet.</p>"}
    ${decisions ? `<h4>Human decisions</h4><ul>${decisions}</ul>` : ""}${item.retry_count ? `<p>Retries ${item.retry_count}</p>` : ""}</details>
    <details class="agent-section"><summary>Document versions used</summary><ul>${item.document_versions.map((doc) =>
      `<li>${esc(doc.name)} · v${esc(doc.version)}</li>`).join("")}</ul></details>`;
}
