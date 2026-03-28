const form = document.getElementById("analysis-form");
const statusLine = document.getElementById("status-line");
const report = document.getElementById("report");
const resolvedPill = document.getElementById("resolved-pill");
const choicePanel = document.getElementById("choice-panel");
const choiceOptions = document.getElementById("choice-options");
const submitButton = document.getElementById("submit-button");
const retainedStatus = document.getElementById("retained-status");
const refreshStateButton = document.getElementById("refresh-state");
const uploadedFilesInput = document.getElementById("uploaded-files");

function renderMarkdown(markdown) {
  const escaped = markdown.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  let html = escaped.replace(/^### (.*)$/gm, "<h3>$1</h3>").replace(/^## (.*)$/gm, "<h2>$1</h2>").replace(/^# (.*)$/gm, "<h1>$1</h1>").replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\n\n/g, "</p><p>");
  html = `<p>${html}</p>`;
  return html.replace(/<p><\/p>/g, "").replace(/<p>(<h[1-3]>)/g, "$1").replace(/(<\/h[1-3]>)<\/p>/g, "$1");
}

function setStatus(message, isError = false) {
  statusLine.textContent = message;
  statusLine.style.color = isError ? "#9e2f2f" : "";
}

function renderRetainedState(workbooks = {}) {
  const order = ["clients", "inventory", "sales"];
  retainedStatus.innerHTML = order.map((key) => {
    const item = workbooks[key] || {};
    if (!item.present) {
      return `<div class="retained-item missing"><strong>${item.label || key}</strong>No retained file yet.</div>`;
    }
    const updated = item.updated_at ? new Date(item.updated_at).toLocaleString() : "Unknown time";
    return `<div class="retained-item"><strong>${item.label || key}</strong>${item.original_filename || "Stored workbook"}<br>Last updated: ${updated}</div>`;
  }).join("");
}

async function loadRetainedState() {
  try {
    const response = await fetch("/api/state");
    const payload = await response.json();
    if (payload.status === "ok") {
      renderRetainedState(payload.workbooks || {});
    }
  } catch (error) {
    retainedStatus.innerHTML = `<div class="retained-item missing"><strong>State</strong>Could not load retained workbook state.</div>`;
  }
}

function showProductChoices(options) {
  choicePanel.classList.remove("hidden");
  choiceOptions.innerHTML = options.map((option, index) => {
    const label = [option.product_name || "Unnamed product", option.vintage || "", option.hed_code ? `HED ${option.hed_code}` : "", option.producer || ""].filter(Boolean).join(" · ");
    return `<div class="choice-option"><input type="radio" id="choice-${index}" name="selected_option_id" value="${option.option_id}" ${index === 0 ? "checked" : ""}><label for="choice-${index}">${label}</label></div>`;
  }).join("");
}

function clearChoices() {
  choicePanel.classList.add("hidden");
  choiceOptions.innerHTML = "";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  submitButton.disabled = true;
  setStatus("Running analysis...");
  report.classList.remove("empty");
  report.innerHTML = "<p>Building shortlist and asking the model for the final table...</p>";
  const formData = new FormData(form);
  formData.set("enable_internet", document.getElementById("enable-internet").checked ? "true" : "false");
  const checked = choiceOptions.querySelector("input[type='radio']:checked");
  if (checked) formData.set("selected_option_id", checked.value);
  try {
    const response = await fetch("/api/analyze", { method: "POST", body: formData });
    const payload = await response.json();
    if (payload.status === "needs_product_choice") {
      showProductChoices(payload.options || []);
      renderRetainedState(payload.workbooks || {});
      setStatus("Choose the correct product match and submit again.");
      report.innerHTML = "<p>Multiple plausible inventory matches were found. Pick one and rerun the analysis.</p>";
      resolvedPill.classList.add("hidden");
      submitButton.disabled = false;
      return;
    }
    if (payload.status !== "ok") throw new Error(payload.message || "The analysis failed.");
    clearChoices();
    renderRetainedState(payload.workbooks || {});
    if (payload.resolved_product && payload.resolved_product.product_name) {
      resolvedPill.textContent = payload.resolved_product.product_name;
      resolvedPill.classList.remove("hidden");
    }
    report.innerHTML = renderMarkdown(payload.report_markdown || "");
    setStatus(`Analysis complete. Shortlist size: ${payload.shortlist_count}.`);
  } catch (error) {
    report.innerHTML = "<p>The analysis could not be completed.</p>";
    setStatus(error.message || "The analysis failed.", true);
  } finally {
    submitButton.disabled = false;
  }
});

refreshStateButton.addEventListener("click", () => {
  loadRetainedState();
});

uploadedFilesInput.addEventListener("change", () => {
  const count = uploadedFilesInput.files ? uploadedFilesInput.files.length : 0;
  if (!count) {
    setStatus("Using retained workbook files unless you upload replacements.");
    return;
  }
  setStatus(`${count} file${count === 1 ? "" : "s"} selected. Uploaded files with matching names will replace the retained versions.`);
});

loadRetainedState();
