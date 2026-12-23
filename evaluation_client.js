const previousDesk = view;
const previousCaseAnswer = showCaseAnswer;
const previousLab = lab;

view = function (destination) {
  previousDesk(destination);
  const selector = $("assistant-mode");
  if (destination === "desk" && selector) {
    selector.add(new Option("Smart", "smart"));
    selector.value = assistantMode;
  }
};

showCaseAnswer = function (box, key, result) {
  previousCaseAnswer(box, key, result.answer_mode === "cached" ? { ...result, answer_mode: "ai" } : result);
  const metadata = box.querySelector(".case-answer-meta small");
  if (!metadata) return;
  if (result.answer_mode === "cached") metadata.textContent = `Verified answer cache · ${result.ms} ms`;
  if (assistantMode === "smart") metadata.textContent = `Smart · ${metadata.textContent}`;
};

const evaluationStyles = document.createElement("style");
evaluationStyles.textContent = `
  .evaluation-controls { display: flex; flex-wrap: wrap; gap: .8rem; align-items: end; margin: 1rem 0; }
  .evaluation-controls label { display: grid; gap: .2rem; }
  .evaluation-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: .7rem; margin: 1rem 0; }
  .evaluation-cards div { padding: .8rem; border-radius: .5rem; background: #edf7f3; }
  .evaluation-cards strong { display: block; font-size: 1.3rem; }
  .evaluation-plot { display: grid; gap: .5rem; margin: 0 0 1rem; }
  .evaluation-plot div { display: grid; grid-template-columns: 8rem 1fr 6rem; gap: .5rem; align-items: center; }
  .evaluation-plot meter { width: 100%; accent-color: #137d68; }
  .evaluation-failure { border-left: 3px solid #aa6029; padding-left: .5rem; }
  .evaluation-questions summary { padding: .45rem 0; cursor: pointer; }
`;
document.head.append(evaluationStyles);

lab = function () {
  previousLab();
  const page = $("page");
  const legacy = document.createElement("details");
  legacy.className = "panel";
  const legacyLabel = document.createElement("summary");
  legacyLabel.textContent = "Legacy retrieval benchmark";
  legacy.append(legacyLabel, ...page.childNodes);
  page.append(legacy);
  const panel = document.createElement("section");
  panel.className = "panel";
  panel.innerHTML = `<h1>Evaluation dashboard</h1><p role="status">Loading evaluation runs…</p>`;
  page.prepend(panel);
  loadEvaluation(panel);
};

function downloadEvaluation(name, data, mime) {
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(new Blob([data], { type: mime }));
  anchor.download = name;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
}

function csvCell(value) {
  const text = String(value ?? "");
  return '"' + (/^[\s]*[=+@-]/.test(text) ? "'" : "") + text.replaceAll('"', '""') + '"';
}

function percentage(value) {
  return value == null ? "—" : `${(100 * value).toFixed(1)}%`;
}

async function loadEvaluation(panel) {
  try {
    const runs = await api("evaluations");
    if (!panel.isConnected) return;
    if (!runs.length) {
      panel.innerHTML = "<h1>Evaluation dashboard</h1><p>No saved evaluation runs yet.</p>";
      return;
    }
    const polished = document.body.classList.contains("polish");
    const selectionLabel = (run) => polished ? ({ full: "Full dataset", development: "Development split", stratified: "Held-out subset" }[run.scope] || run.scope) : run.scope;
    const options = runs.map((run) => `<option value="${esc(run.id)}">${esc(run.label)} · ${esc(selectionLabel(run))} · ${esc(run.model)}</option>`).join("");
    panel.innerHTML = `<h1>Evaluation dashboard</h1>
      <div class="evaluation-controls">
        <label>Evaluation run<select data-filter="run">${options}</select></label>
        <label>Compare run<select data-filter="compare"><option value="">Choose a run</option>${options}</select></label>
        <label>Category<select data-filter="category"><option value="">All categories</option></select></label>
        <label>Answer mode<select data-filter="mode"><option value="">All paths</option></select></label>
        <label><input type="checkbox" data-filter="failures" checked ${polished ? 'aria-describedby="evaluation-scope-note"' : ""}> Failures only</label>
        <label><input type="checkbox" data-filter="retrieval"> Include retrieval misses</label>
        <button data-export="csv">Export CSV</button><button data-export="json">Export JSON</button>
      </div>${polished ? '<p id="evaluation-scope-note" class="muted">Charts summarize the selected run. Category, answer mode and Failures only filter the question list and exports. Include retrieval misses adds those misses when Failures only is on.</p>' : ""}
      <div data-stats></div><div class="evaluation-questions" data-questions></div>`;
    const filter = (name) => panel.querySelector(`[data-filter="${name}"]`);
    let current, shown = [], loadToken = 0;
    const summarizeRun = (run) => `<tr><td>${esc(run.label)}</td><td>${esc(run.model)}</td>
      <td>${esc(selectionLabel(run))}</td><td>${run.metrics.count}</td><td>${percentage(run.metrics.accuracy)}</td>
      <td>${run.metrics.p50_ms} ms</td><td>${run.metrics.p95_ms} ms</td></tr>`;

    function show() {
      if (!current) return;
      const other = runs.find((run) => run.id === filter("compare").value && run.id !== current.id);
      const m = current.metrics;
      const metrics = [["Questions", m.count], ["Answer accuracy", percentage(m.accuracy)],
        ["Citation correctness", percentage(m.citations)], ["Unsupported answers", percentage(m.unsupported)],
        ["Median latency", `${m.p50_ms} ms`], ["p95 latency", `${m.p95_ms} ms`]];
      const plot = (label, value, limit, rendered) => `<div><span>${esc(label)}</span>
        <meter aria-label="${esc(label)}" value="${value}" max="${limit}"></meter><span>${esc(rendered)}</span></div>`;
      const maxLatency = Math.max(1, m.p95_ms, other?.metrics.p95_ms ?? 0);
      const comparable = other && current.question_fingerprint === other.question_fingerprint;
      const stats = panel.querySelector("[data-stats]");
      stats.innerHTML = `<div class="evaluation-cards">${metrics.map(([label, value]) =>
        `<div><strong>${esc(value)}</strong>${esc(label)}</div>`).join("")}</div>
        <div class="evaluation-plot">
          <h2>Measured performance</h2>${plot("Accuracy", m.accuracy, 1, percentage(m.accuracy))}
          ${plot("p95 latency", m.p95_ms, maxLatency, `${m.p95_ms} ms`)}
          ${other ? plot("Compared p95", other.metrics.p95_ms, maxLatency, `${other.metrics.p95_ms} ms`) : ""}
        </div>
        <h2>Run and model comparison</h2>
        ${other ? `<p>${comparable ? `Accuracy change ${((m.accuracy - other.metrics.accuracy) * 100).toFixed(1)} percentage points`
          : "Different question selections. Use the same selection for regression deltas."}</p>` : ""}
        <div class="scroll"><table><thead><tr><th>Run</th><th>Model</th><th>Selection</th><th>Count</th>
          <th>Accuracy</th><th>Median</th><th>p95</th></tr></thead><tbody>
          ${(other ? [current, other] : runs).map(summarizeRun).join("")}</tbody></table></div>
        <h2>Retrieval strategy comparison</h2>
        <div class="scroll"><table><thead><tr><th>Strategy</th><th>Questions</th><th>Precision@3</th>
          <th>Recall@3</th><th>MRR@3</th><th>nDCG@3</th></tr></thead><tbody>
          ${Object.entries(current.retrieval).map(([name, row]) => `<tr><td>${esc(name)}</td>
            <td>${row.count}</td>${["precision", "recall", "mrr", "ndcg"].map((field) => `<td>${percentage(row[field])}</td>`).join("")}</tr>`).join("")}
        </tbody></table></div>`;
      if (polished) {
        stats.querySelector(".evaluation-plot").remove();
        stats.querySelector(".evaluation-cards").remove();
        stats.insertAdjacentHTML("afterbegin", polishedEvaluation(current, other, comparable));
      }
      shown = current.questions.filter((question) =>
        (!filter("failures").checked || !question.passed || (filter("retrieval").checked
          && Object.values(question.retrieval).some((strategy) => strategy.recall < 1)))
        && (!filter("category").value || question.category === filter("category").value)
        && (!filter("mode").value || question.path === filter("mode").value));
      panel.querySelector("[data-questions]").innerHTML = `<h2>Question inspection</h2><p>${shown.length} ${polished && shown.length === 1 ? "question" : "questions"}</p>
        ${polished && !shown.length ? `<p class="empty-state">${filter("failures").checked && current.questions.every((question) => question.passed)
          ? "No answer failures in this run. Clear Failures only to inspect successful answers." : "No questions match these filters."}</p>` : ""}
        ${shown.map((row) => `<details class="${row.passed ? "" : "evaluation-failure"}"><summary>
          ${row.passed ? "Pass" : "Fail"} · ${esc(row.question)}</summary>
          <p><b>Expected</b> ${esc(JSON.stringify(row.expected))}</p>
          <p><b>Actual</b> ${esc(row.message)}</p>
          <p><b>Observed</b> ${esc(row.status)} · ${esc(row.path)} · ${row.latency_ms} ms</p>
          <p><b>Claims</b> ${esc(row.claims.join(" · "))}</p>
          ${Object.entries(row.retrieval).map(([strategy, scores]) => `<p><b>${esc(strategy)}</b>
            Precision@3 ${percentage(scores.precision)} · Recall@3 ${percentage(scores.recall)}</p>`).join("")}
          ${row.errors.length ? `<p><b>Differences</b> ${esc(row.errors.join(" · "))}</p>` : ""}</details>`).join("")}`;
    }

    async function refresh() {
      const token = ++loadToken;
      const run = await api("evaluations/" + filter("run").value);
      if (!panel.isConnected || token !== loadToken) return;
      current = run;
      for (const [name, field] of [["category", "category"], ["mode", "path"]]) {
        filter(name).replaceChildren(new Option(name === "mode" ? "All paths" : "All categories", ""));
        for (const value of [...new Set(current.questions.map((row) => row[field]))].sort()) {
          filter(name).add(new Option(value, value));
        }
      }
      show();
    }
    filter("run").onchange = () => refresh().catch(fail);
    for (const name of ["category", "mode", "failures", "retrieval", "compare"]) filter(name).onchange = show;
    panel.querySelector('[data-export="json"]').onclick = () => {
      if (current) downloadEvaluation(current.id + ".json", JSON.stringify({ ...current, questions: shown }, null, 2), "application/json");
    };
    panel.querySelector('[data-export="csv"]').onclick = () => {
      if (!current) return;
      const columns = ["id", "split", "category", "question", "expected", "message", "status", "path", "passed", "latency_ms"];
      const lines = shown.map((row) => columns.map((field) =>
        csvCell(field === "expected" ? JSON.stringify(row.expected) : row[field])).join(","));
      downloadEvaluation(current.id + ".csv", [columns.join(","), ...lines].join("\r\n"), "text/csv");
    };
    await refresh();
  } catch (error) {
    if (panel.isConnected) panel.textContent = error.message;
  }
}

function polishedEvaluation(current, other, comparable) {
  const compared = comparable ? [current, other] : [current];
  const metrics = current.metrics;
  const cases = new Set(current.questions.map((item) => item.case).filter(Boolean)).size;
  const scope = { full: "Full dataset", development: "Development split", stratified: "Held-out subset" };
  const measurement = metrics.model_calls ? "Includes measured local inference" : "No local inference calls";
  const cache = metrics.answer_hit_rate == null ? "Answer cache unavailable" : metrics.answer_hit_rate > 0 ? "Includes verified cached answers" : "No verified answer-cache hits";
  const percent = (value) => value == null ? "Unavailable" : percentage(value);
  const bar = (label, value, max, display, color) => `<div class="quality-series"><span>${esc(label)}</span>
    <div class="quality-track" aria-hidden="true"><i class="${color}" style="width:${value == null ? 0 : Math.max(0, Math.min(100, value / max * 100))}%"></i></div><strong>${esc(display)}</strong></div>`;
  const group = (fields, max, formatter) => fields.map(([name, key, advice]) => `<section class="quality-group"><h3>${name}${advice ? ` <small>${advice}</small>` : ""}</h3>
    ${compared.map((run, index) => bar(run.label, run.metrics[key], max, formatter(run.metrics[key]), index ? "comparison" : "selected")).join("")}</section>`).join("");
  const latencyMax = Math.max(1, ...compared.map((run) => run.metrics.p95_ms || 0));
  const countsMax = Math.max(1, ...compared.map((run) => run.metrics.model_calls || 0));
  const tokenMax = Math.max(1, ...compared.map((run) => run.metrics.tokens || 0));
  const usage = compared.map((run, index) => `<section class="quality-group"><h3>${esc(run.label)}</h3>
    ${bar("Model calls", run.metrics.model_calls, countsMax, run.metrics.model_calls ?? "Unavailable", index ? "comparison" : "selected")}
    ${bar("Tokens", run.metrics.tokens, tokenMax, run.metrics.tokens ?? "Unavailable", index ? "comparison" : "selected")}
    ${bar("Context cache", run.metrics.context_hit_rate, 1, percent(run.metrics.context_hit_rate), index ? "comparison" : "selected")}
    ${bar("Answer cache", run.metrics.answer_hit_rate, 1, percent(run.metrics.answer_hit_rate), index ? "comparison" : "selected")}</section>`).join("");
  const retrieval = Object.entries(current.retrieval);
  return `<section class="evaluation-overview"><h2>Synthetic evaluation</h2>
    <p>${esc(scope[current.scope] || current.scope)} · ${metrics.count} questions${cases ? ` across ${cases} evaluated cases` : ""} · ${esc(current.label)}</p>
    <p class="muted">${measurement} · ${cache}</p>
    ${other && !comparable ? `<p class="comparison-notice">These selections contain different questions (${metrics.count} and ${other.metrics.count}). Charts show the selected run. The table lists each run separately.</p>` : ""}</section>
    <div class="performance-charts"><section class="chart-box"><h2>Answer quality</h2><p class="muted">Percentage of evaluated answers or citations</p>
    ${group([["Answer accuracy", "accuracy", "Higher is better"], ["Citation correctness", "citations", "Higher is better"],
      ["Unsupported answer rate", "unsupported", "Lower is better"]], 1, percent)}</section>
    <section class="chart-box"><h2>Response latency</h2><p class="muted">End-to-end duration · Lower is better</p>
    ${group([["Median", "p50_ms"], ["95th percentile", "p95_ms"]], latencyMax, productDuration)}</section></div>
    <details class="chart-box evaluation-extra"><summary>Model usage and cache rates</summary>
    <p class="muted">Counts use a separate scale for each metric. Cache rates are percentages.</p>${usage}</details>
    ${retrieval.length ? `<details class="chart-box evaluation-extra"><summary>Retrieval strategy charts</summary><p class="muted">Top three lines · Higher is better · ${retrieval.map(([label, item]) => `${esc(label)} ${item.count} questions`).join(" · ")}</p>
      ${[["Precision", "precision"], ["Recall", "recall"], ["MRR", "mrr"], ["nDCG", "ndcg"]].map(([label, key]) => `<section class="quality-group"><h3>${label}</h3>
        ${retrieval.map(([name, item], index) => bar(name, item[key], 1, percent(item[key]), index ? "comparison" : "selected")).join("")}</section>`).join("")}</details>` : ""}`;
}
