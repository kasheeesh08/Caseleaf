const standardDialog = dialog;
let originalFileUrl;

function releaseOriginalFile() {
  if (originalFileUrl) URL.revokeObjectURL(originalFileUrl);
  originalFileUrl = undefined;
}

$("modal").addEventListener("close", releaseOriginalFile);
dialog = function (title, content) {
  releaseOriginalFile();
  delete $("modal").dataset.wide;
  standardDialog(title, content);
};

function productNotify(message) {
  clearTimeout(timer);
  $("toast").textContent = message;
  timer = setTimeout(() => { $("toast").textContent = ""; }, 3600);
}

newCase = function () {
  dialog("New synthetic case", `
    <form id="product-new-case">
      <label for="name">Case name</label>
      <input id="name" name="name" maxlength="45" required placeholder="Enter a fictional name" autocomplete="off">
      <div class="button-row"><button class="primary" type="submit">Create case</button>
        <button type="button" data-cancel>Cancel</button></div>
    </form>`);
  const form = $("product-new-case");
  form.querySelector("[data-cancel]").onclick = () => $("modal").close();
  form.onsubmit = async (event) => {
    event.preventDefault();
    const button = form.querySelector("[type=submit]");
    button.disabled = true;
    try {
      const key = await api("new", post({ name: $("name").value }));
      if (form.isConnected && $("modal").open) $("modal").close();
      await load(key);
      productNotify("Case created.");
    } catch (error) {
      fail(error);
    } finally {
      button.disabled = false;
    }
  };
  $("name").focus();
};

upload = function () {
  const key = cur.id;
  const first = cur.checks.find((entry) => entry.status !== "Present")?.kind;
  dialog("Upload document", `
    <p>Add a synthetic referral, coverage, or intake document for <b>${esc(cur.name)}</b>.</p>
    <form id="product-upload">
      <label for="upload-kind">Document type</label>
      <select id="upload-kind" name="kind">${cur.checks.map(({kind}) =>
        `<option ${kind === first ? "selected" : ""}>${esc(kind)}</option>`).join("")}</select>
      <div class="dropzone" id="upload-dropzone">
        <label for="upload-file">${productIcon("upload")} Drop a document here or choose a file</label>
        <input type="file" id="upload-file" name="file" required accept=".pdf,.png,.jpg,.jpeg,.txt">
        <small>PDF, PNG, JPG or TXT · Up to 5 MB and 10 pages</small>
      </div>
      <details><summary>Required document labels</summary><pre id="hint"></pre></details>
      <div class="button-row"><button class="primary" type="submit">Extract and check</button>
        <button type="button" data-cancel>Cancel</button></div>
    </form>`);
  const form = $("product-upload");
  const dropzone = $("upload-dropzone");
  const input = $("upload-file");
  const kind = $("upload-kind");
  hint(kind.value);
  kind.onchange = () => hint(kind.value);
  form.querySelector("[data-cancel]").onclick = () => $("modal").close();
  dropzone.ondragover = (event) => { event.preventDefault(); dropzone.dataset.dragging = "true"; };
  dropzone.ondragleave = () => { delete dropzone.dataset.dragging; };
  dropzone.ondrop = (event) => {
    event.preventDefault();
    delete dropzone.dataset.dragging;
    if (event.dataTransfer.files.length !== 1) {
      fail(Error("Upload one document at a time."));
      return;
    }
    input.files = event.dataTransfer.files;
    $("feedback").textContent = "";
  };
  form.onsubmit = async (event) => {
    event.preventDefault();
    const file = input.files[0];
    if (!file) return;
    const button = form.querySelector("[type=submit]");
    button.disabled = true;
    button.textContent = "Extracting and checking…";
    $("feedback").textContent = "Processing the document. Image pages may require OCR.";
    try {
      const preview = await api(`${key}/upload/preview?include_preview=true`, {
        method: "POST", body: new FormData(form),
      });
      if (form.isConnected && $("modal").open) productReviewUpload(key, preview, file);
    } catch (error) {
      if (form.isConnected && $("modal").open) fail(error);
    } finally {
      button.disabled = false;
      button.textContent = "Extract and check";
    }
  };
};

function productReviewUpload(key, preview, file) {
  const thumbnails = preview.page_previews || [];
  const imageFile = /\.(?:png|jpe?g)$/i.test(file.name);
  const textFile = /\.txt$/i.test(file.name);
  const canPreview = thumbnails.length || imageFile || textFile;
  dialog("Review extracted text", `
    <p><b>${esc(preview.name)}</b> · ${esc(preview.kind)} · ${preview.pages.length} ${preview.pages.length === 1 ? "page" : "pages"}</p>
    <p class="muted">Verify the text before saving. Keep the matching Case ID: ${esc(key)} line.</p>
    ${productPolish ? '<p class="muted">The original preview lasts for this review. Caseleaf retains the extracted and reviewed text, page references, and saved versions.</p>' : ""}
    ${preview.issues.length ? `<div class="review-issues"><strong>Fields to review</strong>
      <ul>${preview.issues.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>` : '<p class="muted">Initial field checks passed.</p>'}
    <div class="${canPreview ? "review-split" : ""}">
      ${canPreview ? `<section class="review-original" aria-label="Original document">
        <h3>Original document</h3><div id="product-original-pages"></div></section>` : ""}
      <section aria-label="Extracted text"><h3>Extracted text</h3>${editorMarkup(preview.pages, "Save document", "Choose another file")}</section>
    </div>`);
  if (canPreview) $("modal").dataset.wide = "true";
  const original = $("product-original-pages");
  if (thumbnails.length) {
    thumbnails.forEach((thumbnail, index) => {
      const img = document.createElement("img");
      img.alt = `Original page ${index + 1}`;
      img.src = `data:image/jpeg;base64,${thumbnail}`;
      original.append(img);
    });
  } else if (imageFile) {
    originalFileUrl = URL.createObjectURL(file);
    const img = document.createElement("img");
    img.alt = "Original uploaded image";
    img.src = originalFileUrl;
    original.append(img);
  } else if (textFile) {
    const pre = original.appendChild(document.createElement("pre"));
    file.text().then((text) => { pre.textContent = text; }, (error) => { pre.textContent = error.message; });
  }
  bindEditor(preview.pages, (pages) => api(key + "/upload/confirm", post({ token: preview.token, pages })), async () => {
    $("modal").close();
    await load(key);
    productNotify("Document saved.");
  }, upload);
}

const standardCorrectText = correctText;
correctText = function (key, id, version) {
  standardCorrectText(key, id, version);
  const form = $("review-form");
  const submit = form.onsubmit;
  form.onsubmit = async (event) => {
    await submit(event);
    if (!form.isConnected && $("version-history")) productNotify("Correction saved as a new version.");
  };
};

const standardHistory = showHistory;
showHistory = async function (key, id, name) {
  await standardHistory(key, id, name);
  const history = $("modal");
  const heading = $("dialog-title");
  const versions = [...history.querySelectorAll("[data-version]")].map((button) => Number(button.dataset.version));
  if (heading?.textContent !== "Version history" || versions.length < 2) return;
  const button = history.appendChild(document.createElement("button"));
  button.type = "button";
  button.className = "primary";
  button.textContent = "Compare versions";
  button.onclick = () => compareProductVersions(key, id, name, versions);
};

function alignProductLines(before, after) {
  const edits = [];
  const same = (a, b) => ({ kind: "Unchanged", old: a, new: b });
  let start = 0, endA = before.length, endB = after.length;
  while (start < endA && start < endB && before[start] === after[start]) {
    edits.push(same(start, start));
    start++;
  }
  while (endA > start && endB > start && before[endA - 1] === after[endB - 1]) {
    endA--; endB--;
  }
  const height = endA - start, width = endB - start;
  if (height * width > 2_000_000) return null;
  const lcs = Array.from({ length: height + 1 }, () => new Uint16Array(width + 1));
  for (let i = height - 1; i >= 0; i--) {
    for (let j = width - 1; j >= 0; j--) {
      lcs[i][j] = before[start + i] === after[start + j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }
  let i = 0, j = 0, removed = [], added = [];
  function flush() {
    // Only pair replacements when adjacent blocks have the same line count.
    if (removed.length === added.length) {
      edits.push(...removed.map((old, index) => ({ kind: "Modified", old, new: added[index] })));
    } else {
      edits.push(...removed.map((old) => ({ kind: "Removed", old })));
      edits.push(...added.map((next) => ({ kind: "Added", new: next })));
    }
    removed = []; added = [];
  }
  while (i < height || j < width) {
    if (i < height && j < width && before[start + i] === after[start + j]) {
      flush(); edits.push(same(start + i++, start + j++));
    } else if (i < height && (j === width || lcs[i + 1][j] >= lcs[i][j + 1])) {
      removed.push(start + i++);
    } else added.push(start + j++);
  }
  flush();
  while (endA < before.length) edits.push(same(endA++, endB++));
  return edits;
}

function showProductDiff(selected, lines) {
  const edits = alignProductLines(...lines);
  if (!edits) return `<p>This comparison has too many changed lines to align. Both saved versions are shown below.</p>` +
    selected.map((item, index) => `<section><h3>Version ${item.number}</h3><pre>${esc(lines[index].join("\n"))}</pre></section>`).join("");
  const counts = Object.fromEntries(["Added", "Removed", "Modified"].map((kind) => [kind, edits.filter((edit) => edit.kind === kind).length]));
  return `<p class="diff-summary">${counts.Added || counts.Removed || counts.Modified ?
    `${counts.Added} added · ${counts.Removed} removed · ${counts.Modified} modified` : "No line changes."}</p>` +
    selected.map((item, column) => `<section><h3>Version ${item.number}</h3><ol class="diff-lines">${edits.map((edit) => {
      const line = column ? edit.new : edit.old;
      if (line === undefined) return '<li class="diff-gap" aria-hidden="true"></li>';
      const changed = edit.kind !== "Unchanged";
      return `<li class="diff-${edit.kind.toLowerCase()}"><span class="diff-number">${line + 1}</span><span>${changed ?
        `<b>${edit.kind}</b> <mark>${esc(lines[column][line])}</mark>` : esc(lines[column][line])}</span></li>`;
    }).join("")}</ol></section>`).join("");
}

function compareProductVersions(key, id, name, versions) {
  const options = versions.map((version) => `<option value="${version}">Version ${version}</option>`).join("");
  dialog("Compare document versions", `<p><b>${esc(name)}</b></p>
    <div class="product-toolbar ${productPolish ? "version-selectors" : ""}"><label>Earlier version<select id="compare-first">${options}</select></label>
    <label>Later version<select id="compare-second">${options}</select></label>
    <button type="button" id="compare-back">Version history</button></div>
    <p class="muted">${productPolish ? "Compare saved text. The numbers below are line positions in each version." : "Highlights show lines that differ at the same position."}</p>
    <div id="compare-output" class="compare-grid" aria-live="polite"></div>`);
  $("modal").dataset.wide = "true";
  const first = $("compare-first"), second = $("compare-second"), output = $("compare-output");
  first.value = versions[1];
  second.value = versions[0];
  $("compare-back").onclick = () => showHistory(key, id, name);
  let comparison = 0;
  async function refresh() {
    const token = ++comparison;
    if (productPolish && Number(first.value) > Number(second.value)) {
      output.textContent = "Choose an earlier version on the left.";
      return;
    }
    output.textContent = "Loading saved versions…";
    try {
      const selected = await Promise.all([first.value, second.value].map((version) => api(`${versionsPath(key, id)}/${version}`)));
      if (!output.isConnected || token !== comparison) return;
      const lines = selected.map((item) => item.body.replaceAll("\f", "\n").split("\n"));
      if (productPolish) { output.innerHTML = showProductDiff(selected, lines); return; }
      output.innerHTML = selected.map((item, column) => `<section><h3>Version ${item.number}</h3>
        <pre>${lines[column].map((line, index) => line !== lines[1 - column][index]
          ? `<mark>${esc(line)}</mark>` : esc(line)).join("\n")}</pre></section>`).join("");
    } catch (error) {
      if (output.isConnected && token === comparison) output.textContent = error.message;
    }
  }
  first.onchange = second.onchange = refresh;
  refresh();
}
