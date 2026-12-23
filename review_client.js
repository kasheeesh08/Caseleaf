const reviewOutcomes = {
  answer_found: "Answer found",
  requested_fact_unverified: "Requested fact unverified",
  conflicting_evidence: "Conflicting evidence",
};

// Inline DOM handlers can resolve `all` as document.all when switching cases.
const renderCaseQueue = people;
people = function (filter) {
  renderCaseQueue(filter);
  for (const button of $("people").querySelectorAll("button")) {
    const key = button.querySelector("small").textContent;
    button.onclick = () => {
      cur = all.find((entry) => entry.id === key);
      view("desk");
    };
  }
};

let pendingReview;
ask = async function (event, question) {
  event?.preventDefault();
  if (question) $("question").value = question;
  const key = cur.id;
  const box = $("answers");
  const request = (pendingReview = Symbol());
  box.setAttribute("aria-live", "polite");
  box.textContent = "Searching…";
  try {
    const result = await api(key + "/ask", post({
      question: $("question").value,
      prompt: $("engine")?.value || "off",
    }));
    if (box !== $("answers") || request !== pendingReview) return;
    const { outcome, answers, related } = result.review;
    const citations = [];
    function citationButton(citation, value) {
      const index = citations.push(citation) - 1;
      const location = `${citation.name} · v${citation.version} · Page ${citation.page}, line ${citation.line}`;
      return `<button type="button" class="hit" data-review-citation="${index}">
        ${value ? `<b>${esc(value)}</b><small>${esc(citation.text)}</small>` : esc(citation.text)}
        <small>${esc(location)} ↗</small></button>`;
    }
    box.innerHTML = `<p><strong>${reviewOutcomes[outcome]}</strong></p>
      ${answers.map(({ citation, value }) => citationButton(citation, value)).join("")}
      ${related.length ? '<p><b>Related evidence</b></p>' + related.map((citation) => citationButton(citation)).join("") : ""}
      <p><small>${esc(result.ms)} ms · ${result.tokens ? esc(result.tokens) + " tokens" : "Local retrieval"}</small></p>`;
    box.querySelectorAll("[data-review-citation]").forEach((button) => {
      button.onclick = () => openReviewCitation(key, citations[Number(button.dataset.reviewCitation)]);
    });
  } catch (error) {
    if (box === $("answers") && request === pendingReview) box.textContent = error.message;
  }
};

async function openReviewCitation(key, citation, excerptOnly = false) {
  dialog(citation.name, '<p role="status">Loading cited version…</p>');
  const pending = $("feedback");
  try {
    if (excerptOnly) {
      const excerpt = await api(`${versionsPath(key, citation.id)}/${citation.version}/pages/${citation.page}/lines/${citation.line}`);
      if (!pending.isConnected || !$("modal").open) return;
      if (excerpt.text !== citation.text) throw Error("The cited line could not be located in this version.");
      dialog(citation.name, `<p>Version ${esc(excerpt.version)} · Page ${esc(excerpt.page)} · Line ${esc(excerpt.line)}</p>
        <pre><mark id="cited-line">${esc(excerpt.text)}</mark></pre>`);
      return;
    }
    const version = await api(`${versionsPath(key, citation.id)}/${citation.version}`);
    if (!pending.isConnected || !$("modal").open) return;
    const pageText = version.body.split("\f")[citation.page - 1];
    const lines = pageText?.split(/\r\n|[\n\r\v\x1c-\x1e\x85\u2028\u2029]/);
    const lineIndex = citation.line - 1;
    if (lines?.[lineIndex]?.trim() !== citation.text) {
      throw Error("The cited line could not be located in this version.");
    }
    showSource(key, citation.id, version, citation.page);
    const header = $("pg" + citation.page);
    header.append(` · Cited line ${citation.line}`);
    const documentText = $("modal").querySelectorAll("pre")[citation.page - 1];
    const mark = document.createElement("mark");
    mark.id = "cited-line";
    mark.textContent = lines[lineIndex];
    documentText.replaceChildren(
      lines.slice(0, lineIndex).join("\n") + (lineIndex ? "\n" : ""),
      mark,
      lines.length > lineIndex + 1 ? "\n" + lines.slice(lineIndex + 1).join("\n") : "",
    );
    mark.scrollIntoView({ block: "center" });
  } catch (error) {
    if (pending.isConnected && $("modal").open) fail(error);
  }
}
