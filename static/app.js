(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const ICON_PLAY =
    '<svg class="ic-play" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13a1 1 0 0 0 1.53.85l10.2-6.5a1 1 0 0 0 0-1.7L9.53 4.65A1 1 0 0 0 8 5.5z"/></svg>';
  const ICON_PAUSE =
    '<svg class="ic-pause" viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1.2"/><rect x="13.5" y="5" width="4" height="14" rx="1.2"/></svg>';

  const DEFAULTS = { speed: "1", pause: "0.2", cfg: "2", steps: "10", seed: "", control: "" };

  const state = {
    voices: [],
    selected: null,
    ready: false,
    busy: false,
    pending: null, // Blob or File waiting to be saved
    recorder: null,
    chunks: [],
    recStream: null,
    recStart: 0,
    recTimer: null,
    previewAudio: null,
    previewName: null,
    lastProgress: null,
    seeking: false,
  };

  async function api(url, options = {}) {
    const res = await fetch(url, { headers: { "Content-Type": "application/json" }, ...options });
    let data = {};
    try {
      data = await res.json();
    } catch (_) {
      /* not json */
    }
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }

  function setStatus(el, text, kind) {
    el.textContent = text || "";
    el.className = "status-line" + (kind ? " " + kind : "");
  }

  function fmtTime(sec) {
    if (!isFinite(sec) || sec < 0) sec = 0;
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function fmtSpeed(v) {
    return `${Number(v).toFixed(2).replace(/0$/, "")}×`;
  }

  function fmtPause(v) {
    return `${Number(v).toFixed(2)} s`;
  }

  // ------------------------------------------------------------ modal (alert / confirm)
  const modalState = { resolve: null };

  function openModal({ title, message, confirmText = "OK", cancelText = "Cancel", showCancel = false, danger = false, icon = "!" }) {
    return new Promise((resolve) => {
      const dlg = $("modal");
      if (modalState.resolve) {
        const prev = modalState.resolve;
        modalState.resolve = null;
        prev(false);
      }
      modalState.resolve = resolve;
      $("modal-title").textContent = title || "";
      $("modal-message").textContent = message || "";
      const iconEl = $("modal-icon");
      iconEl.textContent = icon;
      iconEl.className = "modal-icon" + (danger ? " danger" : icon === "✓" ? " ok" : "");
      const ok = $("modal-ok");
      ok.textContent = confirmText;
      ok.className = "btn primary" + (danger ? " danger" : "");
      const cancel = $("modal-cancel");
      cancel.textContent = cancelText;
      cancel.classList.toggle("hidden", !showCancel);
      if (!dlg.open) {
        if (typeof dlg.showModal === "function") dlg.showModal();
        else dlg.setAttribute("open", "");
      }
      (showCancel && danger ? cancel : ok).focus();
    });
  }

  function settleModal(value) {
    const dlg = $("modal");
    const resolve = modalState.resolve;
    modalState.resolve = null;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else dlg.removeAttribute("open");
    if (resolve) resolve(value);
  }

  function uiAlert(message, title = "Something went wrong") {
    return openModal({ title, message, confirmText: "OK", showCancel: false, danger: false, icon: "!" });
  }

  function uiConfirm(message, opts = {}) {
    return openModal({
      title: opts.title || "Are you sure?",
      message,
      confirmText: opts.confirmText || "Confirm",
      cancelText: opts.cancelText || "Cancel",
      showCancel: true,
      danger: opts.danger !== false,
      icon: "?",
    });
  }

  // ------------------------------------------------------------ ranges / options
  function paintRange(input) {
    const min = Number(input.min || 0);
    const max = Number(input.max || 100);
    const val = Number(input.value);
    const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
    input.style.setProperty("--fill", `${pct.toFixed(2)}%`);
  }

  function syncChips() {
    const cur = $("emotion").value.trim();
    document.querySelectorAll("#emotion-chips .chip").forEach((chip) => {
      const active = chip.dataset.value === cur;
      chip.classList.toggle("active", active);
      chip.setAttribute("aria-pressed", String(active));
    });
  }

  async function loadPresets() {
    const container = $("emotion-chips");
    try {
      const data = await api("/api/presets");
      const groups = new Map();
      container.replaceChildren();
      for (const preset of data.presets) {
        if (!groups.has(preset.group)) {
          const section = document.createElement("div");
          section.className = "preset-group";
          const title = document.createElement("p");
          title.className = "preset-group-title";
          title.textContent = preset.group;
          const chips = document.createElement("div");
          chips.className = "chips";
          chips.setAttribute("role", "group");
          chips.setAttribute("aria-label", preset.group);
          section.append(title, chips);
          container.append(section);
          groups.set(preset.group, chips);
        }
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "chip";
        chip.textContent = preset.label;
        chip.dataset.value = preset.control;
        chip.dataset.preset = preset.id;
        chip.title = preset.control || "Transcript-assisted Hi-Fi when a reference transcript is available";
        chip.setAttribute("aria-pressed", "false");
        groups.get(preset.group).append(chip);
      }
      syncChips();
    } catch (_) {
      container.textContent = "Presets unavailable. Type a custom emotion hint above instead.";
    }
  }

  function syncOptions() {
    $("speed-val").textContent = fmtSpeed($("speed").value);
    $("pause-val").textContent = fmtPause($("pause").value);
    $("cfg-val").textContent = Number($("cfg").value).toFixed(1);
    $("steps-val").textContent = String($("steps").value);
    ["speed", "pause", "cfg", "steps"].forEach((id) => paintRange($(id)));
    syncChips();
  }

  function resetOptions() {
    $("speed").value = DEFAULTS.speed;
    $("pause").value = DEFAULTS.pause;
    $("cfg").value = DEFAULTS.cfg;
    $("steps").value = DEFAULTS.steps;
    $("seed").value = DEFAULTS.seed;
    $("emotion").value = DEFAULTS.control;
    syncOptions();
  }

  function readOptions() {
    const opts = {
      speed: Number($("speed").value),
      pause: Number($("pause").value),
      cfg_value: Number($("cfg").value),
      inference_timesteps: parseInt($("steps").value, 10),
      control: $("emotion").value.trim(),
    };
    const selected = Array.from(document.querySelectorAll("#emotion-chips .chip"))
      .find((chip) => chip.dataset.value === opts.control);
    if (selected) {
      opts.preset = selected.dataset.preset;
      delete opts.control;
    }
    const seedRaw = $("seed").value.trim();
    if (seedRaw !== "") {
      if (!/^-?\d+$/.test(seedRaw)) throw new Error("Seed must be a whole number — or leave it empty for a random seed.");
      opts.seed = parseInt(seedRaw, 10);
    }
    return opts;
  }

  // ------------------------------------------------------------ generate button state
  function syncGenerate() {
    const btn = $("generate");
    const text = $("text").value.trim();
    btn.disabled = !(state.ready && !state.busy && !!state.selected && text.length > 0);
    btn.classList.toggle("busy", state.busy);
    $("generate-text").textContent = state.busy ? "Generating…" : "Generate speech";
    $("char-count").textContent = `${text.length} character${text.length === 1 ? "" : "s"}`;
  }

  // ------------------------------------------------------------ model status
  async function pollStatus() {
    const pill = $("model-pill");
    try {
      const s = await api("/api/status");
      state.ready = !!s.ready;
      if (s.ready) {
        pill.className = "pill ok";
        pill.textContent = "Ready";
        syncGenerate();
        return;
      }
      if (s.error) {
        pill.className = "pill bad";
        pill.textContent = "Model error";
        pill.title = s.error;
        syncGenerate();
        return;
      }
      pill.className = "pill loading";
      pill.textContent = "Loading model…";
      syncGenerate();
      setTimeout(pollStatus, 1000);
    } catch (_) {
      pill.className = "pill bad";
      pill.textContent = "Offline";
      setTimeout(pollStatus, 2000);
    }
  }

  // ------------------------------------------------------------ voices
  async function loadVoices(selectName) {
    const data = await api("/api/voices");
    state.voices = data.voices || [];
    if (selectName) state.selected = selectName;
    if (state.selected && !state.voices.some((v) => v.name === state.selected)) state.selected = null;
    if (!state.selected && state.voices.length) state.selected = state.voices[0].name;
    renderVoices();
    syncGenerate();
  }

  function refreshPreviewButtons() {
    const a = state.previewAudio;
    const playing = !!a && !a.paused && !a.ended;
    document.querySelectorAll("#voice-list .preview-btn").forEach((btn) => {
      const isPlaying = playing && btn.dataset.voice === state.previewName;
      btn.classList.toggle("playing", isPlaying);
      const label = isPlaying ? `Pause preview of ${btn.dataset.voice}` : `Preview voice ${btn.dataset.voice}`;
      btn.title = isPlaying ? "Pause preview" : "Preview voice";
      btn.setAttribute("aria-label", label);
    });
  }

  function stopPreview() {
    const a = state.previewAudio;
    state.previewAudio = null;
    state.previewName = null;
    if (a) {
      a.pause();
      a.removeAttribute("src");
    }
    refreshPreviewButtons();
  }

  function togglePreview(name) {
    const same = state.previewAudio && state.previewName === name;
    if (same) {
      if (state.previewAudio.paused) {
        state.previewAudio.play().catch(() => {});
      } else {
        state.previewAudio.pause();
      }
      refreshPreviewButtons();
      return;
    }
    stopPreview();
    pauseResult();
    const preview = $("preview");
    if (preview && !preview.paused && !preview.hidden) preview.pause();

    const audio = new Audio(`/api/voices/${encodeURIComponent(name)}/audio?t=${Date.now()}`);
    state.previewAudio = audio;
    state.previewName = name;
    audio.addEventListener("play", refreshPreviewButtons);
    audio.addEventListener("pause", refreshPreviewButtons);
    audio.addEventListener("ended", () => {
      if (state.previewAudio === audio) {
        state.previewAudio = null;
        state.previewName = null;
      }
      refreshPreviewButtons();
    });
    audio.play().catch(() => {
      if (state.previewAudio === audio) {
        state.previewAudio = null;
        state.previewName = null;
        refreshPreviewButtons();
      }
    });
    refreshPreviewButtons();
  }

  async function removeVoice(name) {
    const ok = await uiConfirm(`Delete voice “${name}”?\nIts recording and transcript will be removed.`, {
      title: "Delete voice",
      confirmText: "Delete",
      danger: true,
    });
    if (!ok) return;
    try {
      await api(`/api/voices/${encodeURIComponent(name)}`, { method: "DELETE" });
      if (state.previewName === name) stopPreview();
      if (state.selected === name) state.selected = null;
      await loadVoices();
    } catch (e) {
      await uiAlert(e.message, "Could not delete voice");
    }
  }

  function renderVoices() {
    const list = $("voice-list");
    list.innerHTML = "";
    $("voices-empty").classList.toggle("hidden", state.voices.length > 0);

    for (const v of state.voices) {
      const li = document.createElement("li");
      li.className = "voice" + (v.name === state.selected ? " active" : "");

      const pick = document.createElement("button");
      pick.type = "button";
      pick.className = "voice-pick";
      pick.innerHTML = '<span class="dot"></span><span class="voice-name"></span><span class="voice-meta"></span>';
      pick.querySelector(".voice-name").textContent = v.name;
      const meta = [];
      if (v.duration != null) meta.push(`${Number(v.duration).toFixed(1)}s`);
      meta.push(v.has_transcript ? "hi-fi" : "ref");
      pick.querySelector(".voice-meta").textContent = meta.join(" · ");
      pick.addEventListener("click", () => {
        state.selected = v.name;
        renderVoices();
        syncGenerate();
      });

      const play = document.createElement("button");
      play.type = "button";
      play.className = "icon-btn preview-btn";
      play.dataset.voice = v.name;
      play.title = "Preview voice";
      play.setAttribute("aria-label", `Preview voice ${v.name}`);
      play.innerHTML = ICON_PLAY + ICON_PAUSE;
      play.addEventListener("click", () => togglePreview(v.name));

      const del = document.createElement("button");
      del.type = "button";
      del.className = "icon-btn danger";
      del.title = "Delete voice";
      del.setAttribute("aria-label", `Delete voice ${v.name}`);
      del.textContent = "✕";
      del.addEventListener("click", () => removeVoice(v.name));

      li.append(pick, play, del);
      list.append(li);
    }
    refreshPreviewButtons();
  }

  // ------------------------------------------------------------ recording / upload
  function setRecUi(on) {
    const btn = $("rec-btn");
    btn.textContent = on ? "■ Stop" : "● Record";
    btn.classList.toggle("recording", on);
  }

  function stopStream() {
    if (state.recStream) {
      state.recStream.getTracks().forEach((t) => t.stop());
      state.recStream = null;
    }
  }

  async function toggleRecord() {
    const preview = $("preview");
    if (state.recorder && state.recorder.state === "recording") {
      state.recorder.stop();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
      });
      stopPreview();
      pauseResult();
      if (preview && !preview.paused) preview.pause();
      state.recStream = stream;
      const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find(
        (m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)
      );
      const rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      state.chunks = [];
      rec.ondataavailable = (e) => {
        if (e.data && e.data.size) state.chunks.push(e.data);
      };
      rec.onstop = () => {
        stopStream();
        clearInterval(state.recTimer);
        setRecUi(false);
        const blob = new Blob(state.chunks, { type: rec.mimeType || "audio/webm" });
        state.pending = blob;
        preview.src = URL.createObjectURL(blob);
        preview.hidden = false;
        const secs = ((performance.now() - state.recStart) / 1000).toFixed(1);
        $("rec-time").textContent = `${secs}s`;
        setStatus($("add-status"), `Recorded ${secs}s — add a name (and transcript), then Save voice.`);
      };
      rec.start();
      state.recorder = rec;
      state.recStart = performance.now();
      setRecUi(true);
      $("rec-time").textContent = "0.0s";
      state.recTimer = setInterval(() => {
        const s = (performance.now() - state.recStart) / 1000;
        $("rec-time").textContent = `${s.toFixed(1)}s`;
        if (s >= 30 && state.recorder && state.recorder.state === "recording") state.recorder.stop();
      }, 100);
    } catch (e) {
      setStatus($("add-status"), "Microphone unavailable: " + e.message, "error");
    }
  }

  function handleUploadFile() {
    const f = $("file-input").files[0];
    if (!f) return;
    state.pending = f;
    const preview = $("preview");
    preview.src = URL.createObjectURL(f);
    preview.hidden = false;
    setStatus($("add-status"), `Loaded ${f.name} — add a name (and transcript), then Save voice.`);
    $("file-input").value = "";
  }

  function toDataUrl(blob) {
    return new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.onerror = () => reject(new Error("Could not read the audio file."));
      r.readAsDataURL(blob);
    });
  }

  async function saveVoice() {
    const name = $("voice-name").value.trim();
    const transcript = $("voice-transcript").value.trim();
    if (!state.pending) return setStatus($("add-status"), "Record or upload a voice first.", "error");
    if (!name) return setStatus($("add-status"), "Enter a name for the voice.", "error");

    const btn = $("save-voice");
    btn.disabled = true;
    btn.textContent = "Saving…";
    setStatus($("add-status"), "Saving…");
    try {
      const audio = await toDataUrl(state.pending);
      const res = await api("/api/voices", {
        method: "POST",
        body: JSON.stringify({ name, transcript, audio }),
      });
      state.pending = null;
      $("preview").hidden = true;
      $("preview").removeAttribute("src");
      $("voice-name").value = "";
      $("voice-transcript").value = "";
      $("rec-time").textContent = "0s";
      setStatus($("add-status"), `Saved voice "${res.voice.name}" (${res.voice.duration}s).`, "ok");
      await loadVoices(res.voice.name);
    } catch (e) {
      setStatus($("add-status"), e.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Save voice";
    }
  }

  // ------------------------------------------------------------ result player
  const audio = $("out-audio");

  function syncPlayUi() {
    const playing = !audio.paused && !audio.ended;
    const btn = $("play-btn");
    btn.classList.toggle("playing", playing);
    btn.title = playing ? "Pause" : "Play";
    btn.setAttribute("aria-label", playing ? "Pause audio" : "Play audio");
  }

  function resetPlayer() {
    audio.pause();
    audio.removeAttribute("src");
    state.seeking = false;
    $("seek").value = "0";
    paintRange($("seek"));
    $("cur-time").textContent = "0:00";
    $("dur-time").textContent = "0:00";
    syncPlayUi();
  }

  function pauseResult() {
    if (audio && !audio.paused) audio.pause();
  }

  function toggleResultPlay() {
    if (!audio.getAttribute("src")) return;
    if (audio.paused || audio.ended) {
      stopPreview();
      const preview = $("preview");
      if (preview && !preview.paused && !preview.hidden) preview.pause();
      audio.play().catch((e) => setStatus($("gen-status"), "Playback failed: " + e.message, "error"));
    } else {
      audio.pause();
    }
  }

  function modeLabel(res) {
    const control = res.options && res.options.control;
    if (res.mode === "control") return control ? `control · “${control}”` : "control";
    return res.mode === "hifi" ? "hi-fi" : "reference";
  }

  function renderResult(res) {
    resetPlayer();
    audio.src = res.url;
    audio.load();
    $("download").href = res.url;
    $("download").setAttribute("download", res.filename);
    $("dur-time").textContent = fmtTime(res.duration);
    $("result").classList.remove("hidden");

    const bits = [
      `${res.duration}s audio`,
      `${res.elapsed}s generation`,
      res.voice,
      modeLabel(res),
      `${res.chunks} chunk${res.chunks === 1 ? "" : "s"}`,
    ];
    const o = res.options || {};
    if (o.speed != null && Math.abs(o.speed - 1) > 1e-6) bits.push(`speed ${fmtSpeed(o.speed)}`);
    if (o.pause != null && Math.abs(o.pause - 0.2) > 1e-6) bits.push(`pause ${fmtPause(o.pause)}`);
    $("result-meta").textContent = bits.join(" · ");
    audio.play().catch(() => {});
    syncPlayUi();
  }

  // ------------------------------------------------------------ progress
  function updateProgress(job) {
    state.lastProgress = job;
    const card = $("progress-card");
    card.classList.remove("hidden");
    const failed = job.state === "error";
    card.classList.toggle("error", failed);
    const pct = failed ? 100 : Math.max(0, Math.min(100, Number(job.percent) || 0));
    $("progress-text").textContent = failed ? "Generation failed" : job.message || "Working…";
    $("progress-percent").textContent = failed ? "Failed" : `${Math.round(pct)}%`;
    $("progress-bar").style.width = `${pct}%`;
    $("progress-track").setAttribute("aria-valuenow", String(Math.round(pct)));

    const chunks = job.chunks || 0;
    let detail = "";
    if (failed) detail = "See the message below";
    else if (job.phase === "generating" && chunks) detail = `Chunk ${Math.min(chunks, (job.chunks_done || 0) + 1)} of ${chunks}`;
    else if (job.phase === "waiting") detail = "Queued behind another generation";
    else if (job.phase === "post") detail = "Joining audio and finishing up";
    else if (job.phase === "done") detail = "Finished";
    else if (job.phase === "queued") detail = "Sending to the model";
    $("progress-detail").textContent = detail;
    $("progress-time").textContent = job.elapsed != null ? `${Number(job.elapsed).toFixed(1)}s elapsed` : "";
  }

  function waitForJob(jobId) {
    return new Promise((resolve, reject) => {
      let failures = 0;
      const tick = async () => {
        try {
          const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`);
          failures = 0;
          updateProgress(job);
          if (job.state === "done" && job.result) {
            resolve(job.result);
            return;
          }
          if (job.state === "error") {
            reject(new Error(job.error || "Generation failed."));
            return;
          }
          state.jobTimer = setTimeout(tick, 250);
        } catch (e) {
          failures += 1;
          if (failures >= 8) {
            reject(new Error("Lost connection to the server while generating."));
            return;
          }
          state.jobTimer = setTimeout(tick, 600);
        }
      };
      tick();
    });
  }

  // ------------------------------------------------------------ generate
  async function generate() {
    const text = $("text").value.trim();
    if (!text) return;
    if (!state.selected) return setStatus($("gen-status"), "Choose a voice first.", "error");
    if (state.busy) return;

    let payload;
    try {
      payload = { text, voice: state.selected, ...readOptions() };
    } catch (e) {
      setStatus($("gen-status"), e.message, "error");
      await uiAlert(e.message, "Check your options");
      return;
    }
    stopPreview();
    const preview = $("preview");
    if (preview && !preview.paused && !preview.hidden) preview.pause();

    state.busy = true;
    syncGenerate();
    setStatus($("gen-status"), "");
    $("result").classList.add("hidden");
    resetPlayer();
    updateProgress({ state: "queued", phase: "queued", message: "Starting…", percent: 0, chunks: 0, elapsed: 0 });

    try {
      const job = await api("/api/generate", { method: "POST", body: JSON.stringify(payload) });
      const res = await waitForJob(job.job_id);
      $("progress-card").classList.add("hidden");
      renderResult(res);
      setStatus($("gen-status"), `Done — ${res.duration}s audio in ${res.elapsed}s`, "ok");
    } catch (e) {
      const last = state.lastProgress || {};
      updateProgress({ ...last, state: "error", phase: "error", percent: 100, elapsed: last.elapsed ?? 0 });
      setStatus($("gen-status"), e.message, "error");
      await uiAlert(e.message, "Generation failed");
    } finally {
      state.busy = false;
      syncGenerate();
    }
  }

  // ------------------------------------------------------------ events
  $("generate").addEventListener("click", generate);
  $("text").addEventListener("input", syncGenerate);
  $("save-voice").addEventListener("click", saveVoice);
  $("rec-btn").addEventListener("click", toggleRecord);
  $("upload-btn").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", handleUploadFile);
  $("refresh").addEventListener("click", () =>
    loadVoices().catch((e) => uiAlert(e.message, "Could not refresh voices"))
  );

  // options
  ["speed", "pause", "cfg", "steps"].forEach((id) => $(id).addEventListener("input", syncOptions));
  $("emotion").addEventListener("input", syncChips);
  $("emotion-clear").addEventListener("click", () => {
    $("emotion").value = "";
    syncChips();
    $("emotion").focus();
  });
  $("emotion-chips").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    const val = chip.dataset.value || "";
    $("emotion").value = $("emotion").value.trim() === val ? "" : val;
    syncChips();
  });
  $("reset-options").addEventListener("click", resetOptions);

  // modal
  $("modal-ok").addEventListener("click", () => settleModal(true));
  $("modal-cancel").addEventListener("click", () => settleModal(false));
  $("modal").addEventListener("cancel", (e) => {
    e.preventDefault();
    settleModal(false);
  });
  $("modal").addEventListener("click", (e) => {
    if (e.target === $("modal")) settleModal(false);
  });

  // result player
  $("play-btn").addEventListener("click", toggleResultPlay);
  audio.addEventListener("play", syncPlayUi);
  audio.addEventListener("pause", syncPlayUi);
  audio.addEventListener("ended", () => {
    $("seek").value = "0";
    paintRange($("seek"));
    $("cur-time").textContent = "0:00";
    syncPlayUi();
  });
  audio.addEventListener("loadedmetadata", () => {
    $("dur-time").textContent = fmtTime(audio.duration);
    $("seek").value = "0";
    paintRange($("seek"));
  });
  audio.addEventListener("timeupdate", () => {
    if (state.seeking) return;
    const d = audio.duration || 0;
    if (d > 0) {
      $("seek").value = String(Math.round(Math.min(1, audio.currentTime / d) * 1000));
      paintRange($("seek"));
      $("cur-time").textContent = fmtTime(audio.currentTime);
    }
  });
  const seek = $("seek");
  seek.addEventListener("pointerdown", () => {
    state.seeking = true;
  });
  window.addEventListener("pointerup", () => {
    state.seeking = false;
  });
  seek.addEventListener("input", () => {
    const d = audio.duration;
    const pct = Number(seek.value) / 1000;
    paintRange(seek);
    if (isFinite(d) && d > 0) {
      $("cur-time").textContent = fmtTime(pct * d);
      audio.currentTime = pct * d;
    }
  });
  seek.addEventListener("change", () => {
    state.seeking = false;
  });

  // recording preview
  $("preview").addEventListener("play", () => {
    stopPreview();
    pauseResult();
  });

  // ------------------------------------------------------------ init
  syncOptions();
  syncGenerate();
  loadPresets();
  loadVoices().catch((e) => {
    $("voices-empty").textContent = "Could not load voices: " + e.message;
    $("voices-empty").classList.remove("hidden");
  });
  pollStatus();
})();
