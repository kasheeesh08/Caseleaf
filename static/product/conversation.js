assistantMode = "smart";

const productConversations = new Map();
const productPending = new Map();
const productFocused = document.body.classList.contains("assistant-focused");
const productContextual = document.body.classList.contains("assistant-conversational");
const productConversationScopes = new Map();
const conversationNodes = new WeakMap();
const productPrompts = [
  ["Which clinic?", "Which clinic?"],
  ["Summarize case", "Summarize the complete case."],
  ["Missing documents", "Which documents are missing?"],
  ["Recommended next action", "What should the administrator do next?"],
  ["Check conflicts", "Do the documents contain conflicting information?"],
];

function mountProductConversation(key) {
  const target = $("panel-assistant");
  target.innerHTML = `<section class="panel chat-panel">
    <div class="chat-header"><div><h2>Case assistant</h2><small id="assistant-health" role="status">Checking model availability…</small></div>
      <div class="button-row"><label for="assistant-mode">Answer mode</label>
      <select id="assistant-mode"><option value="smart">Smart</option><option value="retrieval">Retrieval only</option><option value="ai">AI-assisted</option></select>
      <button type="button" id="clear-conversation">Clear conversation</button></div></div>
    ${productPolish ? `<details class="chat-help"><summary>Answer modes and conversation history</summary><dl>
      <div><dt>Smart</dt><dd>Automatically chooses a verified answering method for the question.</dd></div>
      <div><dt>Retrieval only</dt><dd>Uses saved case information and evidence without calling a model.</dd></div>
      <div><dt>AI-assisted</dt><dd>Requests local Qwen and falls back to verified retrieval when needed.</dd></div>
      </dl></details>` : ""}
    <div id="answers" class="chat-thread" data-case-key="${esc(key)}" role="log" aria-live="polite" aria-label="Case conversation"></div>
    <div class="chat-composer"><div class="case-question-options" aria-label="Suggested questions">
      ${productPrompts.map(([label, question]) => `<button type="button" class="chip" data-question="${esc(question)}">${esc(label)}</button>`).join("")}</div>
      <form id="chat-form"><label for="question">Question</label><input id="question" required maxlength="300" placeholder="Ask about this case…" autocomplete="off">
        <button type="submit" id="chat-send" class="primary" aria-label="Send question">${productIcon("arrow")}</button></form>
      ${productPolish ? '<small class="chat-session">This conversation lasts for this browser tab session.</small>' : ""}
    </div></section>`;
  const modeSelect = $("assistant-mode");
  const thread = $("answers");
  modeSelect.value = assistantMode;
  modeSelect.onchange = () => { assistantMode = modeSelect.value; checkAssistantHealth($("assistant-health")); };
  checkAssistantHealth($("assistant-health"));
  const send = (question) => sendProductQuestion(key, question, modeSelect.value);
  $("chat-form").onsubmit = (event) => { event.preventDefault(); send($("question").value); };
  target.querySelectorAll("[data-question]").forEach((button) => {
    button.onclick = () => send(button.dataset.question);
  });
  $("clear-conversation").onclick = () => {
    if (!confirm("Clear the conversation for this case?")) return;
    productPending.get(key)?.abort();
    productPending.delete(key);
    productConversations.delete(key);
    productConversationScopes.delete(key);
    displayProductConversation(key, thread);
    productNotify("Conversation cleared.");
  };
  displayProductConversation(key, thread);
}

function productCopyText(entry) {
  if (productFocused && entry.presentation) return focusedAssistantCopy(entry);
  return [entry.message, ...entry.claims.map((item) => item.text),
    ...(entry.checklist?.forms || []).map((form) => `${form.kind} form · ${form.status}`),
    entry.recommendation?.text].filter(Boolean).join("\n");
}

function productResult(box, key, result, requestedMode, answerModel) {
  const path = result.answer_mode;
  previousCaseAnswer(box, key, path === "cached" ? { ...result, answer_mode: "ai" } : result);
  const metadata = box.querySelector(".case-answer-meta small");
  if (metadata) {
    const requested = { smart: "Smart", ai: "AI-assisted", retrieval: "Retrieval only" }[requestedMode];
    const used = { cached: "Verified cached answer", ai: productPolish ? "Verified local inference" : "AI-assisted", retrieval: "Verified retrieval", fallback: "Deterministic fallback" }[path];
    const modelLabel = ["cached", "ai"].includes(path) && answerModel ? ` · ${answerModel}` : "";
    const generation = result.generation_ms == null ? "" : ` · ${result.generation_ms} ms generation`;
    const route = (!productPolish && requestedMode === "ai" && path === "ai") || (requestedMode === "retrieval" && path === "retrieval")
      ? requested : `${requested} · ${used}`;
    metadata.textContent = productPolish ? `${route}${modelLabel} · ${productDuration(result.ms)}` : `${route}${modelLabel} · ${result.ms} ms${generation}`;
    if (productPolish) {
      const technical = document.createElement("details");
      technical.className = "answer-technical";
      const names = { inference_ms: "Model inference", database_ms: "Database", total_ms: "Server total", provider_check_ms: "Model availability check" };
      const details = [["Tokens", result.tokens], ["Model generation", productDuration(result.generation_ms)],
        ["Context cache", result.cache?.context ? "Hit" : "Miss"], ["Answer cache", result.cache?.answer ? "Hit" : "Miss"],
        ...Object.entries(result.timings || {}).filter(([key]) => key !== "inference_ms")
          .map(([key, value]) => [names[key] || key.replace(/_ms$/, "").replaceAll("_", " "), productDuration(value)])];
      technical.innerHTML = `<summary>Technical details</summary><dl>${details.map(([label, value]) =>
        `<div><dt>${esc(label)}</dt><dd>${esc(value ?? "Unavailable")}</dd></div>`).join("")}</dl>`;
      metadata.closest(".case-answer-meta").after(technical);
    }
  }
  box.querySelectorAll("section").forEach((section) => {
    const heading = section.querySelector(":scope > h3");
    if (!heading || !["Supporting evidence", "Related information"].includes(heading.textContent)) return;
    const details = document.createElement("details"), summary = document.createElement("summary");
    summary.textContent = heading.textContent;
    heading.remove();
    details.append(summary, ...section.childNodes);
    section.replaceChildren(details);
  });
}

function displayProductConversation(key, thread) {
  if (!thread.isConnected || thread.dataset.caseKey !== key) return;
  const entries = productConversations.get(key) || [];
  const nodes = productFocused ? conversationNodes.get(thread) ?? new Map() : new Map();
  const follow = !productFocused || thread.scrollHeight - thread.scrollTop - thread.clientHeight < 65;
  const newQuestion = productFocused && entries.some((entry) => !nodes.has(entry));
  if (!nodes.size || !entries.length) {
    thread.replaceChildren();
    nodes.clear();
  }
  if (productFocused) conversationNodes.set(thread, nodes);
  $("chat-send").disabled = productPending.has(key);
  $("clear-conversation").disabled = !entries.length;
  if (!entries.length) {
    const starter = document.createElement(productFocused || productPolish ? "section" : "p");
    starter.className = productFocused || productPolish ? "chat-starter" : "empty-state";
    if (productFocused) showAssistantWelcome(starter, key);
    else if (productPolish) starter.innerHTML = `<span>${productIcon("sparkle")}</span><h3>What would you like to know?</h3>
      <p>Check referral and coverage details, missing forms, or the next administrative action.</p>`;
    else starter.textContent = "Ask about this case’s documents, referral status, or next action.";
    thread.append(starter);
  }
  for (const entry of entries) {
    let saved = nodes.get(entry);
    const state = entry.result || entry.error || null;
    if (saved && saved.state === state) continue;
    if (!saved) {
      const question = document.createElement("p");
      question.className = "chat-message user-message";
      question.textContent = entry.question;
      const response = document.createElement("div");
      response.className = "chat-message answer-message";
      thread.append(question, response);
      saved = { question, response };
      if (productFocused) nodes.set(entry, saved);
    }
    const { response } = saved;
    saved.state = state;
    response.replaceChildren();
    response.removeAttribute("role");
    if (entry.result) {
      const box = response.appendChild(document.createElement("div"));
      box.className = "case-answer";
      productResult(box, key, entry.result, entry.mode, entry.model);
      const copy = response.appendChild(document.createElement("button"));
      copy.type = "button";
      copy.className = "plain copy-answer";
      copy.textContent = "Copy answer";
      copy.onclick = async () => {
        try {
          await navigator.clipboard.writeText(productCopyText(entry.result));
          productNotify("Answer copied.");
        } catch {
          productNotify("Clipboard unavailable. Select the answer to copy it.");
        }
      };
    } else if (entry.error) {
      response.textContent = entry.error;
      const retry = response.appendChild(document.createElement("button"));
      retry.type = "button";
      retry.className = "plain";
      retry.textContent = "Retry question";
      retry.onclick = () => sendProductQuestion(key, entry.question, entry.mode, entry);
    } else {
      response.setAttribute("role", "status");
      const working = entry.mode === "ai" && (productFocused || productPolish)
        ? "Checking evidence and trying the local model if available…" : "Reviewing the case and checking evidence…";
      response.innerHTML = `<span class="typing" aria-hidden="true"></span> ${working}`;
    }
  }
  if (follow || newQuestion) {
    const last = productFocused && nodes.get(entries.at(-1));
    const above = last?.question.getBoundingClientRect().top;
    if (last && last.response.getBoundingClientRect().bottom - above > thread.clientHeight - 16) {
      thread.scrollTop += above - thread.getBoundingClientRect().top - 8;
    } else {
      thread.scrollTop = thread.scrollHeight;
    }
  }
}

async function sendProductQuestion(key, value, mode, retry) {
  const question = value.trim();
  if (!question || productPending.has(key)) return;
  const request = new AbortController();
  const history = productConversations.get(key) || [];
  const entry = retry || { question, mode, model };
  delete entry.error;
  if (!retry) history.push(entry);
  productConversations.set(key, history);
  productPending.set(key, request);
  $("question").value = "";
  displayProductConversation(key, $("answers"));
  try {
    const previous = history.slice(0, history.indexOf(entry)).findLast((turn) => turn.result?.turn);
    if (productContextual && !productConversationScopes.has(key)) {
      productConversationScopes.set(key, crypto.randomUUID().replaceAll("-", ""));
    }
    const context = productContextual
      ? { conversation: productConversationScopes.get(key), previous_turn: previous?.result.turn } : {};
    const result = await api(key + "/assistant", { ...post({ question, mode, ...context }), signal: request.signal });
    if (!request.signal.aborted && productConversations.get(key) === history) entry.result = result;
  } catch (error) {
    if (!request.signal.aborted) entry.error = error.message;
  } finally {
    if (productPending.get(key) === request) productPending.delete(key);
    const thread = $("answers");
    if (thread?.dataset.caseKey === key) displayProductConversation(key, thread);
  }
}
