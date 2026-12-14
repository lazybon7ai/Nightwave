/* Nightwave front-end
   The server does the conversion. This file only validates the form, starts a
   job, polls its status, and turns the response into a readable status panel. */

(() => {
  "use strict";

  const formatOptions = JSON.parse(
    document.getElementById("format-options").textContent
  );

  const deck = document.getElementById("converter");
  const form = document.getElementById("convert-form");
  const urlInput = document.getElementById("source-url");
  const demoButton = document.getElementById("demo-button");
  const demoSelected = document.getElementById("demo-selected");
  const demoClear = document.getElementById("demo-clear");
  const demoValue = document.getElementById("demo-value");
  const urlHint = document.getElementById("url-hint");
  const qualityList = document.getElementById("quality-list");
  const rights = document.getElementById("rights");
  const formError = document.getElementById("form-error");
  const convertButton = document.getElementById("convert-button");
  const convertLabel = convertButton.querySelector(".convert-label");
  const statusText = document.querySelector("[data-status-text]");
  const readout = document.querySelector("[data-readout]");
  const timer = document.querySelector("[data-timer]");
  const waveform = document.querySelector("[data-waveform]");
  const pasteButton = document.getElementById("paste-button");

  const jobPanel = document.getElementById("job-panel");
  const jobTitle = document.getElementById("job-title");
  const jobState = document.getElementById("job-state");
  const jobError = document.getElementById("job-error");
  const steps = Array.from(document.querySelectorAll(".step"));
  const result = document.getElementById("result");
  const resultFormat = document.getElementById("result-format");
  const resultName = document.getElementById("result-name");
  const resultMeta = document.getElementById("result-meta");
  const downloadLink = document.getElementById("download-link");
  const resetButton = document.getElementById("reset-button");

  const state = {
    demo: false,
    pollHandle: null,
    timerHandle: null,
    startedAt: null,
    currentJob: null,
    lastStage: "queued",
    pollFailures: 0,
  };

  const jobCopy = {
    queued: ["Waiting in line", "Queued"],
    fetching: ["Listening to the source", "Fetching"],
    converting: ["Extracting the audio", "Converting"],
    finishing: ["Preparing your download", "Finishing"],
    ready: ["Your audio is ready", "Ready"],
    failed: ["That one didn't work", "Failed"],
  };

  /* -----------------------------------------------------------------------
     Waveform: deterministic bars, regenerated on resize.
     ----------------------------------------------------------------------- */

  function buildWaveform() {
    if (!waveform) return;
    const count = window.innerWidth < 640 ? 44 : 72;
    const fragment = document.createDocumentFragment();
    for (let i = 0; i < count; i += 1) {
      const bar = document.createElement("span");
      bar.className = "wave-bar";
      const noise = Math.abs(Math.sin(i * 12.9898) * 43758.5453) % 1;
      const envelope = 0.35 + 0.65 * Math.sin((i / (count - 1)) * Math.PI);
      const height = 12 + envelope * (18 + noise * 62);
      bar.style.setProperty("--h", `${height.toFixed(1)}%`);
      bar.style.setProperty("--o", `${(0.3 + envelope * 0.48).toFixed(2)}`);
      bar.style.setProperty("--i", String(i));
      fragment.appendChild(bar);
    }
    waveform.replaceChildren(fragment);
  }

  let resizeHandle = null;
  window.addEventListener("resize", () => {
    window.clearTimeout(resizeHandle);
    resizeHandle = window.setTimeout(buildWaveform, 180);
  });

  /* -----------------------------------------------------------------------
     Small helpers
     ----------------------------------------------------------------------- */

  function formatSeconds(value) {
    const seconds = Math.max(0, Math.round(Number(value) || 0));
    const minutes = Math.floor(seconds / 60);
    return `${String(minutes).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  }

  function formatBytes(value) {
    const bytes = Number(value) || 0;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function qualityLabel(format, value) {
    const option = formatOptions[format];
    if (!option) return value;
    const match = option.qualities.find((item) => item.value === value);
    return match ? match.label : value;
  }

  function selectedFormat() {
    return form.querySelector('input[name="format"]:checked')?.value || "mp3";
  }

  function selectedQuality() {
    return form.querySelector('input[name="quality"]:checked')?.value || "";
  }

  function setDeckMode(mode) {
    deck.classList.remove("is-busy", "is-ready", "is-error");
    if (mode) deck.classList.add(`is-${mode}`);
  }

  function setStatus(mode) {
    const labels = {
      busy: "Working",
      ready: "Ready",
      error: "Error",
    };
    statusText.textContent = mode ? labels[mode] : "Ready";
    setDeckMode(mode);
  }

  function setFormError(message) {
    formError.textContent = message;
    formError.hidden = false;
    formError.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function clearFormError() {
    formError.textContent = "";
    formError.hidden = true;
  }

  function setFormDisabled(disabled) {
    form.querySelectorAll("input, button").forEach((control) => {
      control.disabled = disabled;
    });
    convertButton.disabled = disabled;
    urlInput.disabled = disabled || state.demo;
    form.setAttribute("aria-busy", disabled ? "true" : "false");
  }

  function renderQualities(format) {
    const option = formatOptions[format];
    if (!option) return;
    const fragment = document.createDocumentFragment();
    option.qualities.forEach((quality, index) => {
      const label = document.createElement("label");
      label.className = "quality-pill";
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "quality";
      input.value = quality.value;
      if (index === 0) input.checked = true;
      const text = document.createElement("span");
      text.textContent = quality.label;
      label.append(input, text);
      fragment.appendChild(label);
    });
    qualityList.replaceChildren(fragment);
  }

  /* -----------------------------------------------------------------------
     Demo clip
     ----------------------------------------------------------------------- */

  function selectDemo() {
    state.demo = true;
    demoValue.value = "true";
    demoSelected.hidden = false;
    demoButton.hidden = true;
    urlInput.value = "";
    urlInput.disabled = true;
    urlInput.placeholder = "Using the built-in demo clip";
    urlHint.textContent =
      "The demo is a 12-second synthetic clip made for this project. No external link is fetched.";
    clearFormError();
  }

  function clearDemo({ focus = true } = {}) {
    if (!state.demo) return;
    state.demo = false;
    demoValue.value = "false";
    demoSelected.hidden = true;
    demoButton.hidden = false;
    urlInput.disabled = false;
    urlInput.placeholder = "https://www.youtube.com/watch?v=…";
    urlHint.textContent =
      "Use a public link, or try the demo below. The source must be one you're permitted to convert.";
    if (focus) urlInput.focus();
  }

  demoButton.addEventListener("click", selectDemo);
  demoClear.addEventListener("click", () => clearDemo());

  urlInput.addEventListener("input", () => {
    if (urlInput.value.trim()) clearDemo({ focus: false });
  });

  pasteButton.addEventListener("click", async () => {
    clearFormError();
    try {
      if (!navigator.clipboard?.readText) throw new Error("Clipboard unavailable");
      const text = await navigator.clipboard.readText();
      if (!text.trim()) throw new Error("Clipboard empty");
      urlInput.value = text.trim();
      clearDemo({ focus: false });
      urlInput.focus();
    } catch {
      urlInput.focus();
      setFormError("Your browser wouldn't share the clipboard. Press Ctrl+V (or ⌘V) in the link field.");
    }
  });

  /* -----------------------------------------------------------------------
     Form validation and submission
     ----------------------------------------------------------------------- */

  function validateUrl() {
    if (state.demo) return "";
    const value = urlInput.value.trim();
    if (!value) return "Paste a video link or choose the demo clip.";
    try {
      const parsed = new URL(value);
      if (!["http:", "https:"].includes(parsed.protocol)) {
        return "Use an http:// or https:// link.";
      }
    } catch {
      return "That doesn't look like a full link. Include https:// at the start.";
    }
    return "";
  }

  function csrfToken() {
    return form.querySelector('[name="csrfmiddlewaretoken"]')?.value || "";
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearFormError();
    if (state.currentJob) return;

    const urlProblem = validateUrl();
    if (urlProblem) {
      setFormError(urlProblem);
      urlInput.focus();
      return;
    }
    if (!rights.checked) {
      setFormError("Confirm you have the right to convert this media.");
      rights.focus();
      return;
    }

    setStatus("busy");
    setFormDisabled(true);
    convertLabel.textContent = "Processing…";
    readout.textContent = "sending request";
    timer.textContent = "00:00";

    const payload = {
      url: state.demo ? "" : urlInput.value.trim(),
      demo: state.demo,
      format: selectedFormat(),
      quality: selectedQuality(),
      rights_confirmed: rights.checked,
    };

    try {
      const response = await fetch("/api/jobs/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken(),
          Accept: "application/json",
        },
        body: JSON.stringify(payload),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.error || "The conversion couldn't start. Please try again.");
      }

      state.currentJob = data.id;
      state.lastStage = data.stage || "queued";
      state.pollFailures = 0;
      showJob(data.stage || "queued");
      startTimer();
      pollJob(data.id);
    } catch (error) {
      failLocally(error.message);
    }
  });

  /* -----------------------------------------------------------------------
     Status panel
     ----------------------------------------------------------------------- */

  function showJob(stage) {
    jobPanel.hidden = false;
    result.hidden = true;
    jobError.hidden = true;
    updateSteps(stage);
    const [title, label] = jobCopy[stage] || jobCopy.queued;
    jobTitle.textContent = title;
    jobState.textContent = label;
    readout.textContent = stage === "queued" ? "queued" : "working";
  }

  function updateSteps(stage) {
    const order = ["fetching", "converting", "finishing"];
    const activeIndex = order.indexOf(stage);
    steps.forEach((step, index) => {
      step.classList.remove("is-active", "is-done", "is-failed");
      if (stage === "ready") {
        step.classList.add("is-done");
      } else if (activeIndex >= 0) {
        if (index < activeIndex) step.classList.add("is-done");
        if (index === activeIndex) step.classList.add("is-active");
      }
    });
    if (stage !== "failed") state.lastStage = stage;
  }

  function startTimer() {
    stopTimer();
    state.startedAt = Date.now();
    timer.textContent = "00:00";
    state.timerHandle = window.setInterval(() => {
      const elapsed = (Date.now() - state.startedAt) / 1000;
      timer.textContent = formatSeconds(elapsed);
    }, 500);
  }

  function stopTimer() {
    if (state.timerHandle) {
      window.clearInterval(state.timerHandle);
      state.timerHandle = null;
    }
  }

  async function pollJob(jobId) {
    if (state.currentJob !== jobId) return;
    try {
      const response = await fetch(`/api/jobs/${jobId}/`, {
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Status request failed");
      const data = await response.json();
      state.pollFailures = 0;
      updateJob(data);
      if (["ready", "failed", "expired"].includes(data.status)) return;
    } catch {
      state.pollFailures += 1;
      if (state.pollFailures >= 5) {
        failLocally("We lost contact with the server. Check your connection and try again.");
        return;
      }
    }
    state.pollHandle = window.setTimeout(() => pollJob(jobId), 900);
  }

  function updateJob(data) {
    if (data.status === "ready") {
      showReady(data);
      return;
    }
    if (data.status === "failed" || data.status === "expired") {
      showFailure(data.error || "The conversion didn't finish. Please try again.");
      return;
    }

    const stage = data.stage || "queued";
    updateSteps(stage);
    const [title, label] = jobCopy[stage] || jobCopy.queued;
    jobTitle.textContent = title;
    jobState.textContent = label;
    readout.textContent = stage === "queued" ? "queued" : "working";
  }

  function showReady(data) {
    stopTimer();
    setStatus("ready");
    state.lastStage = "ready";
    jobTitle.textContent = "Your audio is ready";
    jobState.textContent = "Ready";
    readout.textContent = "download ready";
    jobError.hidden = true;

    const format = data.format || selectedFormat();
    const label = qualityLabel(format, data.quality);
    const duration = data.duration_seconds ? formatSeconds(data.duration_seconds) : "—";
    const size = data.file_size ? formatBytes(data.file_size) : "—";

    resultFormat.textContent = (formatOptions[format]?.label || format).toUpperCase();
    resultName.textContent = data.download_name || `nightwave.${format}`;
    resultMeta.textContent = `${label} · ${duration} · ${size}`;
    downloadLink.href = data.download_url || "#";
    downloadLink.setAttribute("download", data.download_name || `nightwave.${format}`);
    timer.textContent = duration;
    result.hidden = false;
    result.scrollIntoView({ block: "nearest", behavior: "smooth" });
    downloadLink.focus({ preventScroll: true });
  }

  function showFailure(message) {
    stopTimer();
    setStatus("error");
    const failedStep = steps.find((step) => step.classList.contains("is-active"));
    if (failedStep) {
      failedStep.classList.remove("is-active");
      failedStep.classList.add("is-failed");
    }
    jobTitle.textContent = "That one didn't work";
    jobState.textContent = "Failed";
    readout.textContent = "stopped";
    jobError.textContent = message;
    jobError.hidden = false;
    result.hidden = true;
    setFormDisabled(false);
    convertLabel.textContent = "Convert to audio";
    state.currentJob = null;
  }

  function failLocally(message) {
    stopTimer();
    setStatus("error");
    showFailure(message);
    setFormError(message);
  }

  /* -----------------------------------------------------------------------
     Reset
     ----------------------------------------------------------------------- */

  function reset() {
    if (state.pollHandle) {
      window.clearTimeout(state.pollHandle);
      state.pollHandle = null;
    }
    stopTimer();
    state.currentJob = null;
    state.lastStage = "queued";
    state.pollFailures = 0;

    form.reset();
    clearDemo({ focus: false });
    rights.checked = false;
    renderQualities("mp3");
    setFormDisabled(false);
    convertLabel.textContent = "Convert to audio";
    setStatus(null);
    statusText.textContent = "Ready";
    readout.textContent = "standby";
    timer.textContent = "00:00";
    jobPanel.hidden = true;
    result.hidden = true;
    jobError.hidden = true;
    steps.forEach((step) => step.classList.remove("is-active", "is-done", "is-failed"));
    clearFormError();
    urlInput.focus();
  }

  resetButton.addEventListener("click", reset);

  /* -----------------------------------------------------------------------
     Init
     ----------------------------------------------------------------------- */

  buildWaveform();
  renderQualities(selectedFormat());

  form.querySelectorAll('input[name="format"]').forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) renderQualities(input.value);
    });
  });
})();
