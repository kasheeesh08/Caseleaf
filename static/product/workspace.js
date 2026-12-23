const productGlyphs = {
  overview: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z"/>',
  workflow: '<rect x="3" y="3" width="6" height="6" rx="1"/><rect x="15" y="15" width="6" height="6" rx="1"/><path d="M6 9v9h9m3-3V6H9"/>',
  chart: '<path d="M3 3v18h18M8 15v-4m5 4V7m5 8v-7"/>',
  settings: '<path d="m9 3-1 3-3 1-2 3 2 2v3l2 3 3-1 2 2 3-1 1-3 3-1 2-3-2-2V7l-2-3-3 1-2-2Z"/><circle cx="12" cy="11" r="3"/>',
  menu: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  shield: '<path d="M12 22s7-3 7-10V5l-7-3-7 3v7c0 7 7 10 7 10Z"/><path d="m9 12 2 2 4-4"/>',
  add: '<path d="M12 5v14m-7-7h14"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v6l4 2"/>',
  alert: '<path d="M12 4 3 20h18L12 4Zm0 5v5m0 3h.01"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  file: '<path d="M6 3h7l4 4v14H6zM13 3v5h4M9 13h5m-5 4h5"/>',
  upload: '<path d="M12 16V4m-5 5 5-5 5 5M4 16v4h16v-4"/>',
  pulse: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  sparkle: '<path d="M12 3c0 5 4 9 9 9-5 0-9 4-9 9 0-5-4-9-9-9 5 0 9-4 9-9Z"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
};

function productIcon(name) {
  return `<svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${productGlyphs[name] || ""}</svg>`;
}

document.querySelectorAll("[data-product-icon]").forEach((node) => {
  node.innerHTML = productIcon(node.dataset.productIcon);
});

const productTabs = { documents: "Documents", information: "Case information", assistant: "Assistant",
  agent: "Agent activity", history: "History" };
const productPolish = document.body.classList.contains("polish");
const productPages = { overview: "Overview", cases: "Cases", agents: "Agent workflows", lab: "Evaluation", settings: productPolish ? "System status" : "Settings" };
if (productPolish) {
  $("nav-settings").setAttribute("aria-label", productPages.settings);
  $("nav-settings").lastElementChild.textContent = productPages.settings;
}
let productRoute = { page: "overview" };
let productWorkflows = null;
let productRender = 0;
let productAgentObserver;
const productCaseFilters = { query: "", completion: "", review: "", sort: "updated" };
let productWorkflowFilter = "";
const productMobile = matchMedia("(max-width: 760px)");

function productTime(value) {
  if (typeof value === "number") return Math.abs(value) >= 1e12 ? value : value * 1000;
  return Date.parse(value?.includes("T") ? value : value?.replace(" ", "T") + "Z") || 0;
}

function productDate(value) {
  const timestamp = productTime(value);
  return timestamp ? new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(timestamp) : "No activity";
}

function productDuration(value) {
  if (value == null || !Number.isFinite(value)) return "Unavailable";
  if (value < 1000) return `${Number(value.toFixed(1))} ms`;
  if (value < 60000) return `${Number((value / 1000).toFixed(2))} sec`;
  const seconds = Math.floor(value / 1000) % 60;
  return `${Math.floor(value / 60000)} min${seconds ? ` ${seconds} sec` : ""}`;
}

function pack(caseItem) {
  const total = caseItem.checks.length;
  const done = caseItem.checks.filter((item) => item.status === "Present").length;
  return { done, total, complete: total > 0 && done === total };
}

function productProgress(caseItem) {
  const { done, total } = pack(caseItem);
  return `<div class="case-progress">
    <div class="progress-track" role="progressbar" aria-label="Packet completion" aria-valuenow="${done}" aria-valuemax="${total || 1}"><span style="width:${total ? done * 100 / total : 0}%"></span></div>
    <small>${done} of ${total} forms complete</small>
  </div>`;
}

function productStatus(status) {
  return `<span class="badge ${Object.hasOwn(agentStatuses, status) ? esc(status) : ""}">${esc(agentStatuses[status] || "No workflow")}</span>`;
}

function productCaseBadge(caseItem) {
  return pack(caseItem).complete ? '<span class="badge complete">Complete</span>' :
    '<span class="badge incomplete">Needs attention</span>';
}

function productCaseLabel(caseItem) {
  const initials = caseItem.name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("");
  return `<div class="case-label"><span class="avatar" aria-hidden="true">${esc(initials)}</span><div><b>${esc(caseItem.name)}</b>
    <small>${esc(caseItem.id)}</small></div></div>`;
}

function productHeading(title, description, actions = "") {
  return `<div class="page-heading"><div><h1>${esc(title)}</h1>${description ? `<p>${esc(description)}</p>` : ""}</div>
    ${actions ? `<div class="heading-actions">${actions}</div>` : ""}</div>`;
}

function productMenu(open) {
  if (productMobile.matches) {
    document.body.dataset.menu = open ? "open" : "closed";
    $("menu-backdrop").hidden = !open;
    $("sidebar-toggle").setAttribute("aria-expanded", String(open));
    if (open) document.querySelector("#product-sidebar nav button.active")?.focus();
  } else {
    document.body.dataset.rail = open ? "full" : "compact";
    $("sidebar-toggle").setAttribute("aria-expanded", String(open));
  }
}

$("sidebar-toggle").onclick = () => productMenu($("sidebar-toggle").getAttribute("aria-expanded") !== "true");
$("menu-backdrop").onclick = () => { productMenu(false); $("sidebar-toggle").focus(); };
productMobile.addEventListener("change", () => {
  document.body.dataset.menu = "closed";
  $("menu-backdrop").hidden = true;
  productMenu(!productMobile.matches && document.body.dataset.rail !== "compact");
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.dataset.menu === "open") {
    productMenu(false);
    $("sidebar-toggle").focus();
  }
});
productMenu(!productMobile.matches);

function readProductRoute() {
  const [page, key, tab, run] = location.hash.slice(1).split("/");
  if (page === "case" && all.some((item) => item.id === key)) {
    return { page, key, tab: Object.hasOwn(productTabs, tab) ? tab : "documents", run };
  }
  return { page: Object.hasOwn(productPages, page) ? page : "overview" };
}

function productNavigate(page, key, tab = "documents", run) {
  const hash = page === "case" ? `case/${key}/${tab}${run ? "/" + run : ""}` : page;
  if (location.hash !== "#" + hash) history.pushState(null, "", "#" + hash);
  if (productMobile.matches) productMenu(false);
  renderProduct(readProductRoute(), true);
}

function showProductError(target, error) {
  target.textContent = error.message;
  target.classList.add("load-error");
}

async function productRefresh(route = productRoute) {
  const data = await api("cases");
  all = data.cases;
  model = data.model;
  renderProduct(route);
}

load = async function (key) {
  const preserve = productRoute.page === "case" && productRoute.key === key;
  const route = key ? { page: "case", key, tab: preserve ? productRoute.tab : "documents" } : productRoute;
  if (key && location.hash !== `#case/${key}/${route.tab}`) history.replaceState(null, "", `#case/${key}/${route.tab}`);
  await productRefresh(route);
};

view = function () { renderProduct(readProductRoute()); };
window.addEventListener("popstate", () => renderProduct(readProductRoute(), true));
document.querySelectorAll("#product-sidebar [data-destination]").forEach((button) => {
  button.onclick = () => productNavigate(button.dataset.destination);
});

function productListRows(items, makeRow, empty) {
  return items.length ? items.map(makeRow).join("") : `<p class="empty-state">${esc(empty)}</p>`;
}

function productRunRow(run) {
  const caseItem = all.find((item) => item.id === run.case_id);
  return `<div class="overview-row"><div class="stack"><b>${esc(caseItem?.name || run.case_id)}</b><br>
    <small>${esc(productDate(run.updated_at))}</small></div>${productStatus(run.status)}
    <button type="button" class="plain" data-case="${esc(run.case_id)}" data-tab="agent" data-run="${esc(run.id)}"
      aria-label="Open workflow for ${esc(caseItem?.name || run.case_id)}">${productIcon("arrow")}</button></div>`;
}

function productActivity(items, empty) {
  return productListRows(items, (item) => `<div class="activity-entry"><i>${productIcon("pulse")}</i>
    <span>${esc(item.caseName ? item.caseName + " · " : "")}${esc(productPolish ? item.msg.replace(/^Case agent [a-f0-9]{8} /, "Case agent ") : item.msg)}<small>${esc(productDate(item.at))}</small></span></div>`, empty);
}

function overview() {
  const complete = all.filter((item) => pack(item).complete).length;
  const pending = productWorkflows?.filter((item) => item.status === "awaiting_approval").length;
  const items = all.flatMap((caseItem) => caseItem.events.map((entry) => ({ ...entry, caseName: caseItem.name })))
    .sort((a, b) => productTime(b.at) - productTime(a.at)).slice(0, 6);
  const attention = all.filter((item) => !pack(item).complete).slice(0, 4);
  const metrics = [["folder", "Total cases", all.length], ["check", "Complete packets", complete],
    ["alert", "Incomplete cases", all.length - complete], ["clock", "Pending approvals", pending ?? "—"]];
  return productHeading("Overview", "Track referral packets, review activity, and approvals.",
    `<button type="button" class="primary" data-new>${productIcon("add")} New case</button>`) +
    `<div class="metrics-strip">${metrics.map(([glyph, name, count], index) => {
      const content = `<span>${productIcon(glyph)} ${name}</span><strong>${count}</strong>`;
      if (!productPolish) return `<div class="panel metric">${content}</div>`;
      const emphasis = index >= 2 && typeof count === "number" && count > 0 ? " metric-attention" : "";
      const route = index === 3 ? 'data-page="agents" data-pending' : `data-page="cases" data-completion="${["", "complete", "incomplete"][index]}"`;
      return `<button type="button" class="panel metric${emphasis}" ${route}>${content}${productIcon("arrow")}</button>`;
    }).join("")}</div>
    <div class="overview-grid"><div class="stack">
      <section class="panel"><div class="panel-title"><h2>Cases requiring attention</h2>
        <button type="button" class="plain" data-page="cases">View cases ${productIcon("arrow")}</button></div>
        ${productListRows(attention, (caseItem) => `<div class="overview-row"><div class="stack">${productCaseLabel(caseItem)}</div>
          ${productProgress(caseItem)}<button class="plain" type="button" data-case="${esc(caseItem.id)}" aria-label="Open ${esc(caseItem.name)}">${productIcon("arrow")}</button></div>`, "All current referral packets are complete.")}
      </section>
      <section class="panel"><h2>Recent activity</h2>${productActivity(items, "No case activity yet.")}</section>
    </div><div class="stack">
      <section class="panel"><h2>Packet readiness</h2>
        <div class="progress-track overview-progress" role="progressbar" aria-label="Complete referral packets" aria-valuenow="${complete}" aria-valuemax="${all.length || 1}"><span style="width:${all.length ? complete * 100 / all.length : 0}%"></span></div>
        <small>${complete} of ${all.length} packets complete</small></section>
      <section class="panel"><div class="panel-title"><h2>Recent agent executions</h2>
        <button type="button" class="plain" data-page="agents">View workflows ${productIcon("arrow")}</button></div>
        ${productWorkflows ? productListRows(productWorkflows.slice(0, 5), productRunRow, "No agent runs yet.") : '<p role="status">Loading workflows…</p>'}</section>
      <section class="panel"><h2>Quick actions</h2><div class="button-row">
        <button type="button" data-page="agents" data-pending>Review approvals</button>
        <button type="button" data-page="cases">Open case queue</button></div></section>
    </div></div>`;
}

function updateProductCases() {
  const target = $("product-case-results");
  if (!target) return;
  const { query, completion, review, sort } = productCaseFilters;
  const latest = new Map();
  for (const run of productWorkflows || []) if (!latest.has(run.case_id)) latest.set(run.case_id, run);
  const updated = (item) => Math.max(productTime(item.events[0]?.at), productTime(latest.get(item.id)?.updated_at));
  const matches = all.filter((item) => {
    const status = latest.get(item.id)?.status;
    return (item.name + " " + item.id).toLowerCase().includes(query.trim().toLowerCase())
      && (!completion || (completion === "complete") === pack(item).complete)
      && (!review || status === review || (review === "none" && !status));
  });
  matches.sort((a, b) => sort === "name" ? a.name.localeCompare(b.name)
    : sort === "completion" ? pack(b).done - pack(a).done || a.name.localeCompare(b.name)
    : updated(b) - updated(a) || a.id.localeCompare(b.id));
  target.innerHTML = matches.length ? `<div class="table-wrap"><table class="product-table">
    <thead><tr><th>Case</th><th>${productPolish ? "Packet status" : "Status"}</th><th>${productPolish ? "Form progress" : "Packet"}</th><th>${productPolish ? "Workflow review" : "Review"}</th><th>Last updated</th><th>Workspace</th></tr></thead><tbody>
    ${matches.map((item) => `<tr><td>${productCaseLabel(item)}</td><td>${productCaseBadge(item)}</td>
      <td>${productProgress(item)}</td><td>${productWorkflows ? productStatus(latest.get(item.id)?.status) : "—"}</td>
      <td><small>${esc(productDate(updated(item)))}</small></td><td><button type="button" class="plain" data-case="${esc(item.id)}" aria-label="Open ${esc(item.name)}">Open ${productIcon("arrow")}</button></td></tr>`).join("")}
    </tbody></table></div>` : '<p class="empty-state">No cases match these filters.</p>';
  $("product-case-count").textContent = `${matches.length} of ${all.length} cases`;
}

function casesPage() {
  return productHeading("Cases", "Find and review synthetic referral packets.",
    `<button type="button" data-new class="primary">${productIcon("add")} New case</button>`) +
    `<section class="panel">
      <div class="product-toolbar">
        <label class="search">Find a case<input type="search" id="case-search" placeholder="Search by name or case ID" value="${esc(productCaseFilters.query)}"></label>
        <label>${productPolish ? "Packet completeness" : "Completion"}<select id="case-completion"><option value="">All statuses</option><option value="complete">Complete</option><option value="incomplete">Incomplete</option></select></label>
        <label>Review status<select id="case-review"><option value="">Any review status</option>
          ${Object.entries(agentStatuses).map(([status, label]) => `<option value="${status}">${esc(label)}</option>`).join("")}<option value="none">No workflow</option></select></label>
        <label>Sort<select id="case-sort"><option value="updated">Last updated</option><option value="name">Name</option><option value="completion">Packet completion</option></select></label>
      </div>
      <p id="product-case-count" class="muted" aria-live="polite"></p><div id="product-case-results"></div>
    </section>`;
}

function agentsPage() {
  return productHeading("Agent workflows", "Review execution status and open runs that need a human decision.") +
    `<section class="panel"><div class="product-toolbar"><label>Workflow status<select id="workflow-status">
      <option value="">All workflows</option><option value="active">Active</option><option value="awaiting_approval">Awaiting approval</option>
      <option value="completed">Completed</option><option value="failed">Failed</option><option value="stale">Documents changed</option></select></label>
      <button type="button" data-refresh-workflows>Refresh</button></div><div id="product-workflow-results" aria-live="polite"></div></section>`;
}

function updateWorkflows() {
  const target = $("product-workflow-results");
  if (!target) return;
  if (!productWorkflows) {
    target.textContent = "Loading workflows…";
    return;
  }
  const filter = productWorkflowFilter;
  const matches = productWorkflows.filter(({ status }) => !filter || status === filter
    || (filter === "active" && ["queued", "running"].includes(status))
    || (filter === "completed" && ["approved", "rejected"].includes(status)));
  target.innerHTML = productListRows(matches, productRunRow, "No workflows match this status.");
}

function workspace(caseItem) {
  const docsList = productListRows(caseItem.docs, (document) => `<div class="document-row">
    <span class="icon">${productIcon("file")}</span><div class="stack"><b>${esc(document.name)}</b><br>
    <small>${esc(document.kind)} · ${document.pages.length} page${document.pages.length !== 1 ? "s" : ""} · v${document.version}</small></div>
    <div class="button-row"><button type="button" class="plain" data-doc="${esc(document.id)}">View</button>
    <button type="button" data-versions="${esc(document.id)}">Versions</button></div></div>`, "No documents have been saved to this case.");
  const rows = caseItem.checks.map((item) => `<div class="document-row"><div class="stack"><b>${esc(item.kind)} form</b><br>
    <small>${esc(item.issues.join(" · ") || "Required fields found")}</small></div><span class="pill ${esc(item.status)}">${esc(item.status)}</span></div>`).join("");
  const extracted = caseItem.checks.flatMap((item) => Object.entries(item.values)).filter(([label]) => label !== "Case ID");
  return `<section class="workspace-header">${productHeading(caseItem.name, `${caseItem.id} · Referral packet`,
    `<button type="button" data-start-agent>${productIcon("workflow")} Run Case Agent</button>
    <button type="button" class="primary" data-upload>${productIcon("upload")} Upload document</button>`)}
    <div class="workspace-progress">${productCaseBadge(caseItem)} ${productProgress(caseItem)}</div></section>
    ${productPolish ? '<small class="workspace-scroll-hint">Scroll for more tabs ↔</small>' : ""}
    <div class="workspace-tabs" role="tablist" aria-label="Case workspace">
    ${Object.entries(productTabs).map(([key, label]) => `<button type="button" role="tab" id="tab-${key}"
      aria-controls="panel-${key}" aria-selected="false" data-workspace-tab="${key}">${label}</button>`).join("")}</div>
    <div class="workspace-content grid">
      <section role="tabpanel" id="panel-documents" aria-labelledby="tab-documents"><div class="documents-layout">
        <section class="panel"><div class="panel-title"><h2>Document library</h2><small>${caseItem.docs.length} saved</small></div>${docsList}
        ${caseItem.id === "CL-1042" ? `<div class="sample-files"><b>${productPolish ? "Synthetic demo downloads" : "Sample intake"}</b>
          <a href="/samples/Kashish-intake.pdf" download>Intake PDF</a> · <a href="/samples/Kashish-intake-scan.png" download>Intake scan</a> · <a href="/samples/Kashish-intake.txt" download>Intake TXT</a> · <a href="/samples/Kashish-conflict.txt" download>Conflicting intake TXT</a></div>` : ""}</section>
        <section class="panel"><h2>Packet checklist</h2>${rows}</section>
      </div></section>
      <section role="tabpanel" id="panel-information" aria-labelledby="tab-information" class="panel">
        <div class="panel-title"><h2>Extracted information</h2><button type="button" data-handoff>Review handoff</button></div>
        <dl class="status-list"><div><dt>Case ID</dt><dd>${esc(caseItem.id)}</dd></div><div><dt>Case name</dt><dd>${esc(caseItem.name)}</dd></div>
          ${extracted.map(([label, [value, id]]) => `<div><dt>${esc(label)}</dt><dd><button type="button" class="plain" data-doc="${esc(id)}">${esc(value)} ${productIcon("arrow")}</button></dd></div>`).join("")}</dl>
      </section>
      <section role="tabpanel" id="panel-history" aria-labelledby="tab-history"><details class="panel" open><summary>Activity history</summary>
        ${productActivity(caseItem.events, "No activity yet.")}</details></section>
      <section role="tabpanel" id="panel-agent" aria-labelledby="tab-agent"></section>
      <section role="tabpanel" id="panel-assistant" aria-labelledby="tab-assistant"></section>
    </div>`;
}

function selectProductTab(tab, { focus = false } = {}) {
  productRoute.tab = tab;
  const page = $("page");
  page.querySelectorAll("[data-workspace-tab]").forEach((button) => {
    const selected = button.dataset.workspaceTab === tab;
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
    if (selected && focus) button.focus({ preventScroll: productPolish });
    if (productPolish && selected && productMobile.matches) {
      const list = button.parentElement;
      const tab = button.getBoundingClientRect();
      const bounds = list.getBoundingClientRect();
      if (tab.left < bounds.left + 4 || tab.right > bounds.right - 4) {
        list.scrollLeft += (tab.left + tab.right - bounds.left - bounds.right) / 2;
      }
    }
    $("panel-" + button.dataset.workspaceTab).hidden = !selected;
  });
}

function bindProductWorkspace(route) {
  mountCaseAgent(cur.id);
  const agentPanel = $("case-agent");
  $("panel-agent").append(agentPanel);
  const primary = $("run-case-agent");
  const start = $("page").querySelector("[data-start-agent]");
  primary.hidden = true;
  productAgentObserver = new MutationObserver(() => { start.disabled = primary.disabled; });
  productAgentObserver.observe(primary, { attributes: true, attributeFilter: ["disabled"] });
  $("page").querySelector(".workspace-tabs").addEventListener("keydown", (event) => {
    const tabs = Object.keys(productTabs);
    const next = { ArrowLeft: (tabs.indexOf(productRoute.tab) + tabs.length - 1) % tabs.length,
      ArrowRight: (tabs.indexOf(productRoute.tab) + 1) % tabs.length, Home: 0, End: tabs.length - 1 };
    if (next[event.key] === undefined) return;
    event.preventDefault();
    openProductTab(tabs[next[event.key]], true);
  });
  if (route.run) {
    const historyList = $("agent-history");
    const observer = new MutationObserver(() => {
      const target = [...historyList.querySelectorAll("button")].find((button) =>
        button.dataset.runId === route.run);
      if (target) {
        observer.disconnect();
        historyList.closest("details").open = true;
        target.click();
      }
    });
    observer.observe(historyList, { childList: true });
    setTimeout(() => observer.disconnect(), 6000);
  }
  selectProductTab(route.tab);
  mountProductConversation(cur.id);
}

function openProductTab(tab, focus = false) {
  selectProductTab(tab, { focus });
  history.replaceState(null, "", `#case/${cur.id}/${tab}`);
}

async function updateProductWorkflowData(token) {
  try {
    const data = await api("workspace/workflows");
    if (token !== productRender) return;
    const caseIds = new Set(all.map((item) => item.id));
    if (data.some((run) => !caseIds.has(run.case_id))) {
      const workspace = await api("cases");
      if (token !== productRender) return;
      all = workspace.cases;
      model = workspace.model;
    }
    productWorkflows = data;
    if (productRoute.page === "overview") $("page").innerHTML = overview();
    else if (productRoute.page === "cases") updateProductCases();
    else if (productRoute.page === "agents") updateWorkflows();
  } catch (error) {
    if (token !== productRender) return;
    if (productRoute.page === "agents" && $("product-workflow-results")) showProductError($("product-workflow-results"), error);
    else fail(error);
  }
}

async function renderSettings(token) {
  const refresh = $("page").querySelector("[data-refresh-health]");
  if (refresh) { refresh.disabled = true; refresh.textContent = "Checking health…"; }
  const requests = await Promise.allSettled([api("workspace/settings"), api("health/ocr"), api("health/llm")]);
  if (token !== productRender) return;
  const [settings, ocr, llm] = requests.map((request) => request.status === "fulfilled" ? request.value : null);
  if (refresh) {
    refresh.disabled = false;
    refresh.textContent = "Refresh health";
    updateSidebarHealth(ocr, llm);
    const healthy = settings?.application === "ready" && ocr?.available && llm?.available;
    $("product-settings").innerHTML = `<section class="panel"><div class="panel-title"><h2>Services</h2>
      <span class="badge ${healthy ? "complete" : "incomplete"}" role="status">${healthy ? "Healthy" : settings ? "Degraded" : "Unavailable"}</span></div>
      <dl class="status-list">${[
        ["Application", settings?.application === "ready" ? "Ready" : "Unavailable"],
        ["Database backend", settings?.database_backend === "sqlite" ? "SQLite · connection verified" : settings?.database_backend ?? "Unavailable"],
        ["OCR", ocr?.available ? ocr.detail : "Unavailable"],
        ["Ollama", llm?.available ? "Connected · local model ready" :
          { not_configured: "Model not configured", model_not_local: "Configured model unavailable locally", ollama_unavailable: "Connection unavailable" }[llm?.status] || "Unavailable"],
      ].map(([label, value]) => `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl></section>
      <section class="panel"><h2>Assistant configuration</h2><dl class="status-list">${[
        ["Active model", llm?.available ? llm.model : "Unavailable"],
        ["Configured model", settings?.model.name ?? "Not configured"],
        ["Inference timeout", settings?.model.timeout_seconds == null ? "Unavailable" : productDuration(settings.model.timeout_seconds * 1000)],
        ["Execution device", settings?.model.cpu_only ? "CPU" : settings ? "Ollama default" : "Unavailable"],
        ["Supported answer modes", settings?.answer_modes.join(", ") ?? "Unavailable"],
      ].map(([label, value]) => `<div><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl></section>`;
    return;
  }
  const groups = [
    ["Application and services", [["Application", settings?.application === "ready" ? "Ready" : "Unavailable"],
      ["Database backend", settings?.database_backend === "sqlite" ? "SQLite" : settings?.database_backend ?? "Unavailable"],
      ["OCR", ocr?.available ? ocr.detail : "Unavailable"], ["Ollama", llm?.available ? "Connected · model ready" : llm?.status === "model_not_local" ? "Connected · model unavailable" : "Unavailable"]]],
    ["Assistant configuration", [["Active model", settings?.model.name ?? "Not configured"],
      ["Inference timeout", settings?.model.timeout_seconds != null ? `${settings.model.timeout_seconds} seconds` : "Unavailable"],
      ["Execution device", settings?.model.cpu_only === true ? "CPU" : settings ? "Ollama default" : "Unavailable"],
      ["Answer modes", settings?.answer_modes.join(", ") ?? "Unavailable"]]],
  ];
  $("product-settings").innerHTML = groups.map(([title, rows]) => `<section class="panel"><h2>${esc(title)}</h2><dl class="status-list">
    ${rows.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl></section>`).join("");
}

function renderProduct(route, focus = false) {
  const token = ++productRender;
  productAgentObserver?.disconnect();
  productAgentObserver = null;
  productRoute = route;
  const page = $("page");
  if (route.page === "case") {
    cur = all.find((item) => item.id === route.key);
    if (!cur) return renderProduct({ page: "cases" }, focus);
  }
  for (const button of document.querySelectorAll("#product-sidebar [data-destination]")) {
    const selected = button.dataset.destination === (route.page === "case" ? "cases" : route.page);
    button.classList.toggle("active", selected);
    if (selected) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  $("breadcrumbs").innerHTML = route.page === "case"
    ? `<button type="button" class="plain" onclick="productNavigate('cases')">Cases</button>${productIcon("chevron")}<strong>${esc(cur.name)}</strong>`
    : `<strong>${esc(productPages[route.page])}</strong>`;
  document.title = `Caseleaf · ${route.page === "case" ? cur.name : productPages[route.page]}`;
  if (route.page === "lab") lab();
  else if (route.page === "case") {
    page.innerHTML = workspace(cur);
    bindProductWorkspace(route);
  } else if (route.page === "overview") {
    page.innerHTML = overview();
    updateProductWorkflowData(token);
  } else if (route.page === "cases") {
    page.innerHTML = casesPage();
    const ids = { "case-search": "query", "case-completion": "completion", "case-review": "review", "case-sort": "sort" };
    for (const [id, field] of Object.entries(ids)) {
      const input = $(id);
      input.value = productCaseFilters[field];
      input.addEventListener(id === "case-search" ? "input" : "change", () => {
        productCaseFilters[field] = input.value;
        updateProductCases();
      });
    }
    updateProductCases();
    updateProductWorkflowData(token);
  } else if (route.page === "agents") {
    page.innerHTML = agentsPage();
    $("workflow-status").value = productWorkflowFilter;
    $("workflow-status").onchange = () => { productWorkflowFilter = $("workflow-status").value; updateWorkflows(); };
    updateWorkflows();
    updateProductWorkflowData(token);
  } else if (route.page === "settings") {
    page.innerHTML = productHeading(productPages.settings, "Check local services and assistant configuration.",
      productPolish ? '<button type="button" data-refresh-health>Refresh health</button>' : "") +
      '<div id="product-settings" class="overview-grid"><p role="status">Loading settings…</p></div>';
    renderSettings(token);
  }
  if (focus) {
    page.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

$("page").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  if (data.page) {
    if ("pending" in data) productWorkflowFilter = "awaiting_approval";
    if ("completion" in data) Object.assign(productCaseFilters, { completion: data.completion, query: "", review: "" });
    productNavigate(data.page);
  } else if (data.case) productNavigate("case", data.case, data.tab, data.run);
  else if (data.workspaceTab) openProductTab(data.workspaceTab);
  else if ("new" in data) newCase();
  else if ("upload" in data) upload();
  else if ("handoff" in data) draft();
  else if (data.doc) source(data.doc);
  else if (data.versions) showHistory(cur.id, data.versions, cur.docs.find((item) => item.id === data.versions)?.name);
  else if ("startAgent" in data) { openProductTab("agent"); $("run-case-agent").click(); }
  else if ("refreshWorkflows" in data) updateProductWorkflowData(productRender);
  else if ("refreshHealth" in data) renderSettings(productRender);
});

function updateSidebarHealth(ocr, llm) {
  const productOnline = llm?.available;
  const ocrReady = ocr?.available;
  $("sidebar-dot").dataset.offline = String(!productOnline || !ocrReady);
  $("sidebar-health").textContent = `OCR ${ocrReady ? "ready" : "unavailable"} · Model ${productOnline ? "ready" : "unavailable"}`;
}

Promise.allSettled([api("health/ocr"), api("health/llm")]).then(([ocr, llm]) => {
  updateSidebarHealth(ocr.value, llm.value);
});

const standardEvaluationPanel = loadEvaluation;
loadEvaluation = async function (panel) {
  await standardEvaluationPanel(panel);
  const runSelect = panel.querySelector('[data-filter="run"]');
  if (!runSelect || !panel.isConnected) return;
  let reports;
  try {
    reports = await api("evaluations");
  } catch (error) {
    if (panel.isConnected) fail(error);
    return;
  }
  if (!panel.isConnected) return;
  const scopeLabels = { full: "All splits", development: "Development split", stratified: "Held-out subset" };
  const label = document.createElement("label");
  label.textContent = "Dataset selection";
  const scope = document.createElement("select");
  scope.append(new Option("Any selection", ""));
  for (const value of new Set(reports.map((run) => run.scope))) {
    scope.append(new Option(scopeLabels[value] || value, value));
  }
  label.append(scope);
  runSelect.closest("label").before(label);
  const metricsPanel = document.createElement("section");
  const stats = panel.querySelector("[data-stats]");
  stats.after(metricsPanel);
  const labelComparisonCells = () => stats.querySelectorAll("table").forEach((table) => {
    const headers = [...table.querySelectorAll("thead th")].map((cell) => cell.textContent);
    table.querySelectorAll("tbody tr").forEach((row) => [...row.cells].forEach((cell, index) => {
      cell.dataset.metricLabel = headers[index] ?? "";
    }));
  });
  new MutationObserver(labelComparisonCells).observe(stats, { childList: true });
  labelComparisonCells();
  const update = () => {
    if (productPolish) return;
    const report = reports.find((run) => run.id === runSelect.value);
    if (!report) return;
    const { metrics, scope: selection } = report;
    const formatRate = (value) => value == null ? "Unavailable" : `${(value * 100).toFixed(1)}%`;
    const cells = [["Tokens", metrics.tokens], ["Model calls", metrics.model_calls],
      ["Context cache hit rate", formatRate(metrics.context_hit_rate)],
      ["Answer cache hit rate", formatRate(metrics.answer_hit_rate)]];
    metricsPanel.innerHTML = `<h2>Execution and cache usage</h2>
      <p class="muted">${esc(scopeLabels[selection] || selection)} · ${metrics.count} synthetic questions ·
        ${metrics.model_calls ? "Measured local inference" : "Deterministic evaluation"}</p>
      <div class="evaluation-cards">${cells.map(([name, value]) =>
        `<div><strong>${esc(value ?? "Unavailable")}</strong>${esc(name)}</div>`).join("")}</div>`;
  };
  scope.onchange = () => {
    const selected = runSelect.value;
    const filtered = reports.filter((run) => !scope.value || run.scope === scope.value);
    runSelect.replaceChildren(...filtered.map((run) => new Option(
      `${run.label} · ${scopeLabels[run.scope] || run.scope} · ${run.model}`, run.id)));
    if (filtered.some((run) => run.id === selected)) runSelect.value = selected;
    runSelect.dispatchEvent(new Event("change"));
  };
  runSelect.addEventListener("change", update);
  update();
};
