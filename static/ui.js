const $ = (id) => document.getElementById(id),
  esc = (s) =>
    String(s)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
const paths = {
  cases: "M3 6h7l2 3h9v11H3z",
  chart: "M4 4v16h17M9 15v-4m5 4V5m5 10V8",
  upload: "M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6",
  doc: "M5 3h10l4 4v14H5zM14 3v6h5M9 13h6m-6 4h5",
  ask: "M12 2Q12 12 2 12Q12 12 12 22Q12 12 22 12Q12 12 12 2Z",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  add: "M12 4v16M4 12h16",
  check: "m5 12 4 4 10-10",
};
const icon = (k) =>
  `<svg width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24"><path d="${paths[k]}"/></svg>`;
document
  .querySelectorAll("i")
  .forEach((i) => (i.innerHTML = icon(i.dataset.icon)));
let all = [],
  cur,
  model,
  mode = "desk",
  timer,
  results = [],
  selected = 3;
async function api(path, opts) {
  let r = await fetch("/api/" + path, opts),
    v = await r.json();
  if (!r.ok)
    throw Error(
      typeof v.detail == "string" ? v.detail : "Check the entered values.",
    );
  return v;
}
const post = (data) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});
function fail(e) {
  if ($("modal").open) {
    $("feedback").textContent = e.message;
    return;
  }
  clearTimeout(timer);
  $("toast").textContent = e.message;
  timer = setTimeout(() => ($("toast").textContent = ""), 4500);
}
window.onunhandledrejection = (e) => fail(e.reason);
async function load(id) {
  let data = await api("cases");
  all = data.cases;
  model = data.model;
  cur = all.find((c) => c.id == id) || all[0];
  view("desk");
}
function people(q = "") {
  $("people").innerHTML = all
    .map((c, i) =>
      (c.name + c.id).toLowerCase().includes(q.toLowerCase())
        ? `<button class="${cur.id == c.id ? "active" : ""}" onclick="cur=all[${i}];view('desk')"><span class="avatar a${i % 3}">${esc(
            c.name
              .split(/\s+/)
              .slice(0, 2)
              .map((s) => s[0])
              .join(""),
          )}</span><span>${esc(c.name)}<br><small>${c.id}</small></span></button>`
        : "",
    )
    .join("");
}
function view(m) {
  mode = m;
  for (let i of ["desk", "lab"]) $(i).className = m == i ? "active" : "";
  $("rail").innerHTML =
    '<div class="label">CASE QUEUE</div><input aria-label="Find case" placeholder="Find a case" oninput="people(this.value)"><div id="people"></div>';
  people();
  $("bar").innerHTML =
    `Workspace &nbsp; / &nbsp; <b>${m == "desk" ? "Cases" : "Evaluation"}</b><span class="end pill">Synthetic demo</span>`;
  if (m == "lab") {
    lab();
    return;
  }
  let c = cur,
    done = c.checks.filter((x) => x.status == "Present").length,
    issues = c.checks.flatMap((x) => x.issues);
  $("page").innerHTML =
    `<div class="row"><div><h1>${esc(c.name)}</h1><small>${c.id} &nbsp; · &nbsp; Referral packet</small></div><button class="end" onclick="newCase()">${icon("add")}New case</button><button class="primary" onclick="upload()">${icon("upload")}Upload</button></div>
 <div class="hero"><div class="ring" style="--p:${(done * 100) / 3}%"><b>${done} / 3</b></div><div style="max-width:65%;z-index:1"><h2>${issues.length ? issues.length + " item" + (issues.length > 1 ? "s" : "") + " to resolve" : "Ready for human review"}</h2><p>${esc(issues[0] || "All required fields are present.")}</p><button class="plain" onclick="draft()">Review handoff ${icon("arrow")}</button></div>
 <svg class="art" viewBox="0 0 180 145"><rect x="40" y="24" width="102" height="134" rx="10" fill="#86baaa" transform="rotate(-12 91 91)"/><g transform="rotate(11 97 84)"><rect x="55" y="12" width="96" height="132" rx="8" fill="#fffef8" stroke="#96bfb1"/><path d="M70 35h36M70 55h65M70 65h56M70 75h60" stroke="#afcbbc" stroke-width="5" stroke-linecap="round"/></g><path d="M8 80q0-7 7-7h48l14 15h82l-12 60H21Z" fill="#338476"/><path d="M20 145l12-48q2-6 9-6h118q7 0 5 7l-13 47" fill="#52a08b"/><circle cx="139" cy="93" r="20" fill="#ffdc8d"/><path d="m130 93 6 6 12-13" fill="none" stroke="#21554c" stroke-width="4"/></svg></div>
 <div class="grid"><div><section class="panel"><h2 class="title">Packet checklist</h2>${c.checks.map((x, i) => `<div class="item"><span class="icon">${icon(x.status == "Present" ? "check" : "doc")}</span><div class="stack"><h3>${x.kind} form</h3><small>${esc(x.issues.join(", ") || "Required fields found")}</small></div><span class="end pill ${x.status}">${x.status}</span></div>`).join("")}</section>
 <section class="panel"><h2>Documents <small> &nbsp;${c.docs.length}</small></h2>${c.docs.map((d) => `<div class="item"><span class="icon">${icon("doc")}</span><div class="stack">${esc(d.name)}<br><small>${esc(d.kind)} · ${d.body.split("\f").length} page(s)${d.version ? ` · v${d.version}` : ""}</small></div><button class="plain end" onclick="source(${esc(JSON.stringify(d.id))})">View</button></div>`).join("") || "<p>No documents yet.</p>"}</section>
 <details class="panel"><summary>Activity history</summary>${c.events.map((x) => `<p class="item">${esc(x.msg)} <small class="end">${x.at} UTC</small></p>`).join("")}</details></div>
 <div><section class="panel"><div class="row title"><span class="icon">${icon("ask")}</span><h2>Ask this case</h2></div><p class="muted">Find supporting lines in this packet. Verify every match against its source.</p>
 ${model ? '<select id="engine"><option value="off">Local retrieval</option><option value="strict">Ollama · strict</option><option value="short">Ollama · short</option></select>' : ""}
 <form class="ask" onsubmit="ask(event)"><input id="question" aria-label="Question" maxlength="300" required placeholder="Ask about a document…"><button class="primary" aria-label="Search">${icon("arrow")}</button></form>
 ${["Which clinic?", "What plan is listed?", "What service was requested?"].map((q) => `<button class="chip" onclick="ask(null,this.textContent)">${q}</button>`).join("")}<div id="answers"></div></section>
 <section class="panel"><h2>Extracted details</h2><small>Select a value to inspect its source.</small><div class="fields">${
   c.checks
     .flatMap((x) => Object.entries(x.values))
     .filter(([k]) => k != "Case ID")
     .map(
       ([k, [v, id]]) =>
         `<div class="stack"><small>${k}</small><button class="plain" onclick="source(${esc(JSON.stringify(id))})">${esc(v)} ↗</button></div>`,
     )
     .join("") || "No fields yet"
 }</div></section>
 ${c.id == "CL-1042" ? '<section class="panel"><h3>Try the demo</h3><p class="muted">Upload the sample intake as Intake using <a href="/samples/Kashish-intake.txt" download>TXT</a>, <a href="/samples/Kashish-intake.pdf" download>PDF</a>, or a <a href="/samples/Kashish-intake-scan.png" download>PNG scan</a>. Then try the <a href="/samples/Kashish-conflict.txt" download>conflicting intake</a>.</p></section>' : ""}</div></div>`;
}
function dialog(title, html) {
  $("modal").innerHTML =
    `<div class="row"><h2 id="dialog-title">${esc(title)}</h2><button class="plain end" aria-label="Close" onclick="$('modal').close()">✕</button></div>${html}<p id="feedback" role="status"></p>`;
  if (!$("modal").open) $("modal").showModal();
}
const versionLabels = {
  extracted: "Original extracted text",
  reviewed: "Reviewed upload",
  uploaded: "Saved by direct upload",
  existing: "First known saved text",
  corrected: "Correction",
};
const versionsPath = (key, id) => `${encodeURIComponent(key)}/documents/${encodeURIComponent(id)}/versions`;

async function source(id, pg = 1, number = null) {
  const key = cur.id;
  const document = cur.docs.find((d) => d.id === id);
  if (number === null && !document?.version) {
    if (!document) throw Error("Document unavailable. Refresh the case.");
    showSource(key, id, document, pg);
    return;
  }
  dialog(document?.name || "Document evidence", '<p role="status">Loading version…</p>');
  const pending = $("feedback");
  try {
    const version = await api(`${versionsPath(key, id)}/${number ?? document.version}`);
    if (pending.isConnected && $("modal").open) showSource(key, id, version, pg);
  } catch (err) {
    if (pending.isConnected && $("modal").open) fail(err);
  }
}

function showSource(key, id, version, pg) {
  const current = version.number === version.current_version;
  dialog(
    version.name,
    (version.number ? `<p><b>Version ${version.number}</b> &middot; ${esc(versionLabels[version.origin])}${current ? " &middot; Current saved version" : ""}</p>` : "") +
    version.body
      .split("\f")
      .map(
        (s, i) => {
          const { method, warning } = version.pages[i];
          return `<small id="pg${i + 1}">Page ${i + 1} &middot; ${esc(method)}</small>
            ${warning ? `<p class="bad">${esc(warning)}</p>` : ""}<pre>${esc(s)}</pre>`;
        },
      )
      .join("") +
      (version.number ? '<button id="version-history">Version history</button>' : "") +
      (version.number && current ? '<button id="correct-text" class="primary">Correct text</button>' : "") +
      (current ? '<button id="remove-document">Remove document</button>' : ""),
  );
  if ($("version-history")) $("version-history").onclick = () => showHistory(key, id, version.name);
  if ($("correct-text")) $("correct-text").onclick = () => correctText(key, id, version);
  if ($("remove-document")) $("remove-document").onclick = () => removeDoc(key, id);
  if (pg > 1) $("pg" + pg)?.scrollIntoView();
}

async function showHistory(key, id, name) {
  dialog("Version history", '<p role="status">Loading history…</p>');
  const pending = $("feedback");
  try {
    const { current_version, versions } = await api(versionsPath(key, id));
    if (!pending.isConnected || !$("modal").open) return;
    dialog("Version history", `<p><b>${esc(name)}</b></p>${versions.map((version) => `
      <div class="item"><div class="stack"><b>Version ${version.number}</b><br>
      <small>${esc(versionLabels[version.origin])}${version.number === current_version ? " &middot; Current saved version" : ""}</small></div>
      <button class="plain end" data-version="${version.number}">View version ${version.number}</button></div>`).join("")}`);
    $("modal").querySelectorAll("[data-version]").forEach((button) => {
      button.onclick = () => source(id, 1, Number(button.dataset.version));
    });
  } catch (err) {
    if (pending.isConnected && $("modal").open) fail(err);
  }
}

function correctText(key, id, version) {
  const pages = version.body.split("\f").map((text, i) => ({ ...version.pages[i], text }));
  dialog("Correct document text", `<p><b>${esc(version.name)}</b> &middot; Version ${version.number}</p>
    <p>Keep the matching <b>Case ID: ${esc(key)}</b> line. Saving a correction keeps the previous text in version history.</p>
    ${editorMarkup(pages, "Save correction", "Cancel")}`);
  bindEditor(pages, async (text) => {
    const saved = await api(versionsPath(key, id), post({ expected_version: version.number, pages: text }));
    return saved.version;
  }, async (number) => {
    await load(key);
    await source(id, 1, number);
  }, async () => {
    await load(key);
    await source(id);
  });
}

async function removeDoc(key, id) {
  if (!confirm("Remove this document from the case?")) return;
  await api(encodeURIComponent(key) + "/" + encodeURIComponent(id), { method: "DELETE" });
  $("modal").close();
  load(key);
}
function newCase() {
  dialog(
    "New synthetic case",
    '<form onsubmit="create(event)"><input required maxlength="45" id="name" placeholder="Fictional name"><button class="primary">Create case</button></form>',
  );
}
async function create(e) {
  e.preventDefault();
  let key = await api("new", post({ name: $("name").value }));
  $("modal").close();
  load(key);
}
function upload() {
  dialog(
    "Add document",
    `<p>Synthetic documents only. Include the line <b>Case ID: ${cur.id}</b>.</p><form onsubmit="send(event)"><select name="kind" onchange="hint(this.value)">${cur.checks.map((x) => `<option ${x == cur.checks.find((t) => t.status != "Present") ? "selected" : ""}>${x.kind}</option>`).join("")}</select><pre id="hint"></pre><input required type="file" name="file" accept=".png,.jpg,.jpeg,.pdf,.txt"><small>PDF, PNG, JPG or TXT · 5 MB · 10 pages maximum</small><button class="primary">Extract and check</button></form>`,
  );
  hint(document.querySelector("[name=kind]").value);
}
function hint(k) {
  $("hint").textContent =
    "Case ID: " +
    cur.id +
    "\n" +
    {
      Intake: "Contact preference: Email\nConsent recorded: Yes",
      Referral: "Destination: Cedar Clinic\nRequested service: Records review",
      Coverage: "Plan: Harbor Plus\nMember ID: DEMO-123",
    }[k];
}
async function send(e) {
  e.preventDefault();
  const key = cur.id;
  const form = e.currentTarget;
  const btn = form.querySelector("button");
  btn.disabled = true;
  btn.textContent = "Extracting…";
  $("feedback").textContent = "";
  try {
    const preview = await api(key + "/upload/preview", {
      method: "POST",
      body: new FormData(form),
    });
    if (form.isConnected && $("modal").open) reviewUpload(key, preview);
  } catch (err) {
    if (form.isConnected && $("modal").open) fail(err);
  } finally {
    btn.disabled = false;
    btn.textContent = "Extract and check";
  }
}
function reviewUpload(key, preview) {
  dialog(
    "Review extracted text",
    `<p><b>${esc(preview.name)}</b> &middot; ${esc(preview.kind)} &middot; ${preview.pages.length} ${preview.pages.length === 1 ? "page" : "pages"}</p>
    <p>Check the text against your document. Keep the matching <b>Case ID: ${esc(key)}</b> line.</p>
    ${preview.issues.length ? `<div class="review-issues"><strong>Initial field checks</strong><ul>${preview.issues.map((issue) => `<li>${esc(issue)}</li>`).join("")}</ul></div>` : ""}
    ${editorMarkup(preview.pages, "Save document", "Choose another file")}`,
  );
  bindEditor(preview.pages, (pages) => api(key + "/upload/confirm", post({ token: preview.token, pages })), async () => {
    $("modal").close();
    await load(key);
  }, upload);
}

function editorMarkup(pages, saveLabel, cancelLabel) {
  return `<form id="review-form">${pages.map((page) => `
      <label for="review-page-${page.page}">Page ${page.page} &middot; ${esc(page.method)}</label>
      ${page.warning ? `<p class="bad">${esc(page.warning)}</p>` : ""}
      <textarea id="review-page-${page.page}" name="page" rows="5" maxlength="40000" spellcheck="false"></textarea>`).join("")}
      <button class="primary">${esc(saveLabel)}</button><button type="button">${esc(cancelLabel)}</button>
    </form>`;
}

function bindEditor(pages, submit, onSaved, onCancel) {
  const form = $("review-form");
  const inputs = [...form.querySelectorAll("textarea")];
  inputs.forEach((input, i) => {
    input.value = pages[i].text;
    input.rows = Math.max(5, Math.min(14, input.value.split("\n").length));
  });
  const [save, cancel] = form.querySelectorAll("button");
  cancel.onclick = onCancel;
  form.onsubmit = async (event) => {
    event.preventDefault();
    save.disabled = true;
    cancel.disabled = true;
    $("feedback").textContent = "";
    try {
      const response = await submit(inputs.map((input) => input.value));
      if (form.isConnected && $("modal").open) await onSaved(response);
    } catch (err) {
      if (form.isConnected && $("modal").open) fail(err);
      else if (!$("modal").open) fail(err);
    } finally {
      save.disabled = false;
      cancel.disabled = false;
    }
  };
}
function draft() {
  dialog(
    "Handoff draft",
    `<p>For human review only. Nothing is sent.</p><pre id="draft">${esc(
      [
        cur.id + " · " + cur.name,
        ...cur.checks.map(
          (x) =>
            x.kind +
            " — " +
            x.status +
            "\n" +
            [
              ...x.issues,
              ...Object.entries(x.values)
                .filter(([k]) => k != "Case ID")
                .map(([k, [v]]) => k + ": " + v),
            ].join("\n"),
        ),
      ].join("\n\n"),
    )}</pre><button onclick="navigator.clipboard.writeText($('draft').textContent).then(()=>this.textContent='Copied')">Copy draft</button>`,
  );
}
async function ask(e, q) {
  e?.preventDefault();
  if (q) $("question").value = q;
  let box = $("answers");
  box.textContent = "Searching…";
  try {
    let r = await api(
      cur.id + "/ask",
      post({
        question: $("question").value,
        prompt: $("engine")?.value || "off",
      }),
    );
    if (!$("answers") || box != $("answers")) return;
    box.innerHTML =
      (r.hits.length > 1
        ? "<p>Multiple matches. Check for conflicting values.</p>"
        : "") +
      '<p style="margin-top:14px"><small>' +
      r.ms +
      " ms · " +
      (r.tokens ? r.tokens + " tokens" : "Local retrieval") +
      "</small></p>" +
      (r.hits
        .map(
          (h) =>
            `<button class="hit" onclick="source(${esc(JSON.stringify(h.id))},${h.page},${h.version ?? "null"})">${esc(h.text)}<small>${esc(h.name ?? cur.docs.find((d) => d.id == h.id)?.name ?? "Document")}${h.version ? ` · v${h.version}` : ""} · p. ${h.page} ↗</small></button>`,
        )
        .join("") || "No supporting line found.");
  } catch (err) {
    box.textContent = err.message;
  }
}
const names = {
  bm25: "BM25",
  hybrid: "Hybrid",
  rerank: "Hybrid + rules",
  guarded: "Field checks",
  short: "Short prompt",
  strict: "Strict prompt",
};
function lab() {
  $("page").innerHTML =
    `<div class="row title"><h1>Retrieval evaluation</h1><button class="primary end" onclick="bench()">Run benchmark</button></div><section class="panel"><p>16 questions · 1 fixed synthetic packet · 3 unanswerable questions</p><p class="muted">Compare keyword search with character TF-IDF fusion and field-aware rules. This development set is separate from the case queue.</p>${model ? '<button onclick="bench(true)">Compare two Ollama prompts</button>' : ""}</section><div id="score"></div>`;
  if (results.length) show();
  else bench();
}
async function bench(llm = false) {
  let node = $("score");
  node.textContent = "Running…";
  try {
    results = await api("eval");
    if (llm)
      for (let p of ["short", "strict"])
        results.push(...(await api("eval?prompt=" + p)));
    selected = results.length - 1;
    if (node == $("score")) show();
  } catch (e) {
    node.textContent = e.message;
  }
}
function show() {
  let r = results[selected];
  $("score").innerHTML =
    `<section class="panel scroll"><table><thead><tr>${["Method", "P@1", "Recall@3", "MRR", "nDCG@3", "Task pass", "ms / query", "Tokens"].map((x) => "<th>" + x + "</th>").join("")}</tr></thead><tbody>${results.map((v, i) => `<tr style="background:${i == selected ? "#e7f6ef" : "white"}"><td><button class="plain" onclick="selected=${i};show()">${names[v.mode]}</button></td>${["precision", "recall", "mrr", "ndcg", "completion"].map((k) => "<td>" + v[k].toFixed(2) + "</td>").join("")}<td>${v.ms}</td><td>${v.tokens}</td></tr>`).join("")}</tbody></table><details><summary>How to read these scores</summary><p>Precision counts correct first results among answered questions. Recall, MRR and nDCG use answerable questions with one relevant field. Prompt modes return at most one line. Task pass includes correct abstentions. Times include indexing. Local runs incur no paid API fees. Compute costs are excluded.</p></details></section>
 <section class="panel scroll"><div class="row title"><h2>${names[r.mode]} · Case review</h2><label class="end"><input type="checkbox" onchange="document.querySelectorAll('.pass').forEach(x=>x.hidden=this.checked)"> Failures only</label><button onclick="download()">Export JSON</button></div><table><thead><tr><th>Question</th><th>Expected field</th><th>First result</th><th>Outcome</th></tr></thead><tbody>${r.rows.map((x) => `<tr class="${x.ok ? "pass" : ""}"><td>${esc(x.q)}</td><td>${esc(x.label)}</td><td>${esc(x.top)}</td><td class="${x.ok ? "good" : "bad"}">${x.ok ? "Pass" : "Miss"}</td></tr>`).join("")}</tbody></table></section>`;
}
function download() {
  let a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(results, null, 2)], { type: "application/json" }),
  );
  a.download = "caseleaf-evaluation.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
load();
