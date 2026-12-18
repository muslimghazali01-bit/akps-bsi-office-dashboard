/* ==========================================================================
   AKPS BSI PC Admin Control Panel Controller
   Full CRUD for Tasks, 1-click Staff Attendance, Malaysia Radio Control,
   Announcements, Settings & Google Calendar iCal Sync.
   ========================================================================== */

(() => {
  "use strict";

  const STATUS_OPTIONS = [
    { key: "hadir", label: "Hadir", cls: "status-hadir" },
    { key: "cuti", label: "Cuti", cls: "status-cuti" },
    { key: "ctr", label: "Cuti Tanpa Rekod (CTR)", cls: "status-ctr" },
    { key: "mc", label: "MC", cls: "status-mc" },
    { key: "luar", label: "Tugas Luar", cls: "status-luar" },
    { key: "kursus", label: "Kursus", cls: "status-kursus" },
    { key: "kkp", label: "Kebenaran Keluar Pejabat (KKP)", cls: "status-kkp" },
    { key: "time_off", label: "Time Off", cls: "status-time_off" },
    { key: "tidak_hadir", label: "Tidak Hadir", cls: "status-tidak_hadir" },
  ];

  const CATEGORY_LABELS = {
    mesyuarat: "Mesyuarat",
    program: "Program",
    tugasan: "Tugasan",
    penting: "Penting",
    cuti: "Cuti",
  };

  const state = {
    tasks: [],
    staff: [],
    announcements: [],
    stations: [],
    radioState: {},
    settings: {},
    zones: [],
    radioCategory: "Semua",
    toastTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.add("is-visible");
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => t.classList.remove("is-visible"), 2800);
  }

  async function api(url, method = "GET", body = null) {
    const opts = {
      method,
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
    };
    if (body !== null) opts.body = JSON.stringify(body);
    const resp = await fetch(url, opts);
    if (!resp.ok) {
      let detail = `Ralat pelayan (${resp.status})`;
      try {
        const err = await resp.json();
        if (err.detail) detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail);
      } catch (_) {}
      throw new Error(detail);
    }
    return resp.json();
  }

  /* ---------- Navigation Tabs ---------- */

  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("is-active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("is-active", p.id === `tab-${target}`));
      if (target === "settings") loadSystemInfo();
    });
  });

  /* ---------- 1. Tasks & Hybrid Calendar ---------- */

  function setDefaultTaskDate() {
    const now = new Date(Date.now() + 8 * 3600 * 1000);
    const iso = now.toISOString().slice(0, 10);
    if (!$("task-start-date").value) $("task-start-date").value = iso;
  }

  function renderTasks() {
    const q = ($("task-search").value || "").trim().toLowerCase();
    const list = state.tasks.filter(
      (t) =>
        !q ||
        t.title.toLowerCase().includes(q) ||
        (t.location || "").toLowerCase().includes(q) ||
        (t.start_date || "").includes(q)
    );

    if (list.length === 0) {
      $("tasks-list").innerHTML = `<div class="card-sub" style="padding:12px 4px;">Tiada tugasan ditemui.</div>`;
      return;
    }

    $("tasks-list").innerHTML = list
      .map((t) => {
        const catCls = `cat-${t.category || "tugasan"}`;
        const catLabel = CATEGORY_LABELS[t.category] || "Tugasan";
        const dateStr = t.end_date && t.end_date !== t.start_date ? `${t.start_date} → ${t.end_date}` : t.start_date;
        const timeStr = t.start_time ? (t.end_time ? `${t.start_time} – ${t.end_time}` : t.start_time) : "Sepanjang Hari";
        const metaParts = [dateStr, timeStr, t.location, t.notes].filter(Boolean);

        return `
          <div class="list-row">
            <div class="list-row-main">
              <div class="list-row-title">
                <span class="badge ${catCls}">${escapeHtml(catLabel)}</span>
                <span>${escapeHtml(t.title)}</span>
              </div>
              <div class="list-row-meta tabular">${escapeHtml(metaParts.join(" · "))}</div>
            </div>
            <div class="btn-row">
              <button class="btn btn-sm" type="button" data-edit-task="${t.id}">Edit</button>
              <button class="btn btn-sm btn-danger" type="button" data-del-task="${t.id}">Padam</button>
            </div>
          </div>`;
      })
      .join("");
  }

  async function loadTasks() {
    const res = await api("/api/tasks");
    state.tasks = res.items || [];
    renderTasks();
  }

  function resetTaskForm() {
    $("task-id").value = "";
    $("task-form").reset();
    setDefaultTaskDate();
    $("task-form-heading").textContent = "Tambah Tugasan / Acara Baru";
    $("btn-task-submit").textContent = "Simpan ke Kalendar TV";
    $("btn-task-cancel-edit").style.display = "none";
  }

  $("btn-task-cancel-edit").addEventListener("click", resetTaskForm);
  $("task-search").addEventListener("input", renderTasks);

  $("task-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("task-id").value;
    const payload = {
      title: $("task-title").value.trim(),
      start_date: $("task-start-date").value,
      end_date: $("task-end-date").value || $("task-start-date").value,
      start_time: $("task-start-time").value,
      end_time: $("task-end-time").value,
      category: $("task-category").value,
      location: $("task-location").value.trim(),
      notes: $("task-notes").value.trim(),
    };
    try {
      if (id) {
        await api(`/api/tasks/${id}`, "PUT", payload);
        showToast("Tugasan dikemaskini di TV.");
      } else {
        await api("/api/tasks", "POST", payload);
        showToast("Tugasan ditambah ke kalendar TV.");
      }
      resetTaskForm();
      await loadTasks();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("tasks-list").addEventListener("click", async (e) => {
    const editBtn = e.target.closest("[data-edit-task]");
    if (editBtn) {
      const id = Number(editBtn.dataset.editTask);
      const t = state.tasks.find((x) => x.id === id);
      if (!t) return;
      $("task-id").value = t.id;
      $("task-title").value = t.title;
      $("task-start-date").value = t.start_date;
      $("task-end-date").value = t.end_date || "";
      $("task-start-time").value = t.start_time || "";
      $("task-end-time").value = t.end_time || "";
      $("task-category").value = t.category || "tugasan";
      $("task-location").value = t.location || "";
      $("task-notes").value = t.notes || "";
      $("task-form-heading").textContent = "Kemaskini Tugasan";
      $("btn-task-submit").textContent = "Kemaskini Tugasan";
      $("btn-task-cancel-edit").style.display = "inline-flex";
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }

    const delBtn = e.target.closest("[data-del-task]");
    if (delBtn) {
      const id = Number(delBtn.dataset.delTask);
      try {
        await api(`/api/tasks/${id}`, "DELETE");
        showToast("Tugasan dipadam.");
        await loadTasks();
      } catch (err) {
        showToast(err.message);
      }
    }
  });

  $("btn-sync-gcal").addEventListener("click", async () => {
    try {
      showToast("Menyelaras Google Calendar...");
      const res = await api("/api/calendar/sync", "POST");
      if (res.feeds === 0) {
        showToast("Tiada pautan Google Calendar iCal. Tambah di tab Tetapan.");
      } else if (res.errors && res.errors.length > 0) {
        showToast(`Sync selesai (${res.synced} acara) dengan amaran.`);
      } else {
        showToast(`Berjaya sync ${res.synced} acara Google Calendar!`);
      }
      await loadSettings();
    } catch (err) {
      showToast(err.message);
    }
  });

  /* ---------- 2. Staff Attendance ---------- */

  function renderStaff() {
    $("admin-staff-count").textContent = state.staff.length;
    const q = ($("staff-search")?.value || "").trim().toLowerCase();
    const filtered = state.staff.filter(
      (st) => !q || st.name.toLowerCase().includes(q) || (st.role || "").toLowerCase().includes(q)
    );

    if (filtered.length === 0) {
      $("staff-admin-list").innerHTML = `<div class="card-sub">Tiada pegawai ditemui.</div>`;
      return;
    }

    $("staff-admin-list").innerHTML = filtered
      .map((st) => {
        const pills = STATUS_OPTIONS.map(
          (opt) => `
            <button
              type="button"
              class="status-chip-btn ${opt.cls} ${st.status === opt.key ? "is-selected" : ""}"
              data-staff-status="${st.id}"
              data-val="${opt.key}"
            >${opt.label}</button>`
        ).join("");

        return `
          <div class="staff-admin-card" data-staff-card="${st.id}">
            <div class="staff-admin-top">
              <div>
                <div class="list-row-title">${escapeHtml(st.name)}</div>
                <div class="list-row-meta">${escapeHtml(st.role || "Unit Komunikasi dan Korporat")}</div>
              </div>
              <div class="btn-row">
                <button class="btn btn-sm" type="button" data-toggle-edit-staff="${st.id}">Edit Nama</button>
                <button class="btn btn-sm btn-danger" type="button" data-del-staff="${st.id}">Padam</button>
              </div>
            </div>
            <div class="js-staff-edit-box staff-note-bar" style="display:none;">
              <input type="text" class="js-edit-staff-name" placeholder="Nama penuh pegawai" value="${escapeHtml(st.name)}" />
              <input type="text" class="js-edit-staff-role" placeholder="Jawatan / Bahagian" value="${escapeHtml(st.role || "")}" />
              <input type="number" class="js-edit-staff-order" title="Susunan" min="1" max="999" value="${st.sort_order ?? 10}" />
              <button class="btn btn-sm btn-success" type="button" data-save-staff-profile="${st.id}">Simpan Nama</button>
            </div>
            <div class="staff-status-pills">${pills}</div>
            <div class="staff-note-bar">
              <input type="text" class="js-staff-note" placeholder="Catatan ringkas (cth: Lokasi tugas luar / KKP / Time Off / klinik)" value="${escapeHtml(st.note || "")}" />
              <input type="date" class="js-staff-start" title="Tarikh mula cuti/tugas" value="${escapeHtml(st.leave_start || "")}" />
              <input type="date" class="js-staff-end" title="Tarikh tamat cuti/tugas" value="${escapeHtml(st.leave_end || "")}" />
              <button class="btn btn-sm btn-primary" type="button" data-save-staff-note="${st.id}">Simpan Nota</button>
            </div>
          </div>`;
      })
      .join("");
  }

  $("staff-search")?.addEventListener("input", renderStaff);

  async function loadStaff() {
    const res = await api("/api/staff");
    state.staff = res.items || [];
    renderStaff();
  }

  $("staff-admin-list").addEventListener("click", async (e) => {
    const toggleEditBtn = e.target.closest("[data-toggle-edit-staff]");
    if (toggleEditBtn) {
      const card = toggleEditBtn.closest("[data-staff-card]");
      const box = card.querySelector(".js-staff-edit-box");
      if (box) {
        const showing = box.style.display !== "none";
        box.style.display = showing ? "none" : "grid";
        toggleEditBtn.textContent = showing ? "Edit Nama" : "Tutup";
      }
      return;
    }

    const saveProfileBtn = e.target.closest("[data-save-staff-profile]");
    if (saveProfileBtn) {
      const id = Number(saveProfileBtn.dataset.saveStaffProfile);
      const st = state.staff.find((x) => x.id === id);
      const card = saveProfileBtn.closest("[data-staff-card]");
      const newName = card.querySelector(".js-edit-staff-name").value.trim();
      if (!newName) {
        showToast("Nama pegawai tidak boleh kosong.");
        return;
      }
      try {
        await api(`/api/staff/${id}`, "PUT", {
          name: newName,
          role: card.querySelector(".js-edit-staff-role").value.trim(),
          sort_order: parseInt(card.querySelector(".js-edit-staff-order").value || "10", 10),
          status: st ? st.status : "hadir",
          note: card.querySelector(".js-staff-note").value.trim(),
          leave_start: card.querySelector(".js-staff-start").value,
          leave_end: card.querySelector(".js-staff-end").value,
        });
        showToast("Maklumat pegawai dikemaskini di TV.");
        await loadStaff();
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const statusBtn = e.target.closest("[data-staff-status]");
    if (statusBtn) {
      const id = Number(statusBtn.dataset.staffStatus);
      const status = statusBtn.dataset.val;
      const card = statusBtn.closest("[data-staff-card]");
      const note = card.querySelector(".js-staff-note").value.trim();
      const leave_start = card.querySelector(".js-staff-start").value;
      const leave_end = card.querySelector(".js-staff-end").value;
      try {
        await api(`/api/staff/${id}/status`, "POST", {
          status,
          note: status === "hadir" ? "" : note,
          leave_start: status === "hadir" ? "" : leave_start,
          leave_end: status === "hadir" ? "" : leave_end,
        });
        showToast("Status kehadiran dikemaskini di TV.");
        await loadStaff();
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const saveNoteBtn = e.target.closest("[data-save-staff-note]");
    if (saveNoteBtn) {
      const id = Number(saveNoteBtn.dataset.saveStaffNote);
      const st = state.staff.find((x) => x.id === id);
      const card = saveNoteBtn.closest("[data-staff-card]");
      try {
        await api(`/api/staff/${id}/status`, "POST", {
          status: st ? st.status : "hadir",
          note: card.querySelector(".js-staff-note").value.trim(),
          leave_start: card.querySelector(".js-staff-start").value,
          leave_end: card.querySelector(".js-staff-end").value,
        });
        showToast("Catatan kehadiran disimpan.");
        await loadStaff();
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const delBtn = e.target.closest("[data-del-staff]");
    if (delBtn) {
      const id = Number(delBtn.dataset.delStaff);
      try {
        await api(`/api/staff/${id}`, "DELETE");
        showToast("Staf dipadam.");
        await loadStaff();
      } catch (err) {
        showToast(err.message);
      }
    }
  });

  $("staff-add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/staff", "POST", {
        name: $("new-staff-name").value.trim(),
        role: $("new-staff-role").value.trim(),
        sort_order: parseInt($("new-staff-order").value || "10", 10),
        status: "hadir",
      });
      $("staff-add-form").reset();
      $("new-staff-order").value = "10";
      showToast("Staf baru ditambah.");
      await loadStaff();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btn-reset-attendance").addEventListener("click", async () => {
    try {
      const res = await api("/api/staff/reset", "POST");
      showToast(`Kehadiran direset (${res.changed} staf dikembalikan ke Hadir).`);
      await loadStaff();
    } catch (err) {
      showToast(err.message);
    }
  });

  /* ---------- 3. Radio Malaysia ---------- */

  function renderRadioConsole() {
    const r = state.radioState || {};
    if (r.is_playing && r.station_name) {
      $("admin-radio-title").textContent = r.station_name;
      $("admin-radio-sub").textContent = r.muted
        ? `${r.station_frequency || r.station_category} · Disenyapkan`
        : `${r.station_frequency || r.station_category} · Sedang dimainkan`;
    } else {
      $("admin-radio-title").textContent = "Radio Dimatikan";
      $("admin-radio-sub").textContent = "Pilih mana-mana stesen radio Malaysia di bawah";
    }
    const vol = r.volume ?? 65;
    $("radio-volume-slider").value = vol;
    $("radio-volume-val").textContent = `${vol}%`;
    $("btn-radio-mute").textContent = r.muted ? "Nyahsenyap (Unmute)" : "Senyap (Mute)";

    const isBrowserMode = r.audio_mode === "tv_browser";
    $("btn-mode-mpv")?.classList.toggle("btn-primary", !isBrowserMode);
    $("btn-mode-browser")?.classList.toggle("btn-primary", isBrowserMode);

    if (r.error) {
      $("radio-backend-note").textContent = `Ralat Audio: ${r.error}`;
      $("radio-backend-note").style.color = "var(--accent-coral)";
    } else {
      $("radio-backend-note").style.color = "";
      if (isBrowserMode) {
        $("radio-backend-note").textContent = "Mod Browser TV (Chromium) aktif — bunyi radio dimainkan terus melalui pelayar di TV.";
      } else if (r.backend === "mpv") {
        $("radio-backend-note").textContent = "Enjin audio Pi 3 (mpv · PipeWire/ALSA) aktif — audio keluar terus ke TV HDMI / bicu 3.5mm.";
      } else {
        $("radio-backend-note").textContent = "Mod pelayan pembangunan (mpv tidak dipasang di mesin ini).";
      }
    }
  }

  function renderAudioSinks(sinks) {
    const box = $("audio-sinks-list");
    if (!box) return;
    if (!sinks || sinks.length === 0) {
      box.innerHTML = `<span class="card-sub">Tiada output PipeWire dikesan (bukan Pi / tiada wpctl).</span>`;
      return;
    }
    box.innerHTML = sinks
      .map((s) => {
        const shortName = s.name.includes("HDMI")
          ? `HDMI TV (${s.volume_pct}%)`
          : s.name.includes("Stereo")
            ? `Audio Jack 3.5mm (${s.volume_pct}%)`
            : `${s.name} (${s.volume_pct}%)`;
        return `<button type="button" class="btn btn-sm ${s.is_default ? "btn-primary" : ""}" data-sink-id="${s.id}" data-sink-name="${escapeHtml(s.name)}">${escapeHtml(shortName)}</button>`;
      })
      .join("");
  }

  async function loadAudioSinks() {
    try {
      const res = await api("/api/radio/outputs");
      renderAudioSinks(res.sinks || []);
    } catch (_) {
      renderAudioSinks([]);
    }
  }

  function renderRadioStations() {
    const cats = ["Semua", ...new Set(state.stations.map((s) => s.category))];
    $("radio-cat-filters").innerHTML = cats
      .map(
        (c) => `
          <button type="button" class="cat-filter-btn ${state.radioCategory === c ? "is-active" : ""}" data-rcat="${escapeHtml(c)}">
            ${escapeHtml(c)}
          </button>`
      )
      .join("");

    const q = ($("radio-search").value || "").trim().toLowerCase();
    const filtered = state.stations.filter((s) => {
      const matchCat = state.radioCategory === "Semua" || s.category === state.radioCategory;
      const matchQ = !q || s.name.toLowerCase().includes(q) || (s.frequency || "").toLowerCase().includes(q);
      return matchCat && matchQ;
    });

    const curId = state.radioState.is_playing ? state.radioState.station_id : null;

    $("stations-grid").innerHTML = filtered
      .map((s) => {
        const active = curId === s.id;
        return `
          <div class="station-card ${active ? "is-playing" : ""}">
            <div class="station-card-top">
              <div>
                <div class="station-name">${escapeHtml(s.name)}</div>
                <div class="station-meta">${escapeHtml(s.category)}${s.frequency ? " · " + escapeHtml(s.frequency) : ""}</div>
              </div>
              ${active ? `<span class="badge cat-program">LIVE</span>` : ""}
            </div>
            <div class="station-actions">
              <button class="btn btn-sm ${active ? "btn-success" : "btn-primary"}" type="button" data-play-station="${s.id}">
                ${active ? "Sedang Main" : "Main di TV"}
              </button>
              <button class="btn btn-sm" type="button" data-preview-station="${s.id}" title="Uji bunyi di PC">Uji PC</button>
              <button class="btn btn-sm btn-danger" type="button" data-del-station="${s.id}" title="Padam stesen">×</button>
            </div>
          </div>`;
      })
      .join("");
  }

  async function loadRadio() {
    const res = await api("/api/radio/state");
    state.radioState = res.state || {};
    state.stations = res.stations || [];
    renderRadioConsole();
    renderRadioStations();
    loadAudioSinks();
  }

  $("btn-mode-mpv")?.addEventListener("click", async () => {
    try {
      state.radioState = await api("/api/radio/mode", "POST", { mode: "mpv" });
      renderRadioConsole();
      showToast("Mod audio ditukar ke Enjin Pi (mpv).");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btn-mode-browser")?.addEventListener("click", async () => {
    try {
      state.radioState = await api("/api/radio/mode", "POST", { mode: "tv_browser" });
      renderRadioConsole();
      showToast("Mod audio ditukar ke Browser TV (Chromium).");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btn-test-tv-sound")?.addEventListener("click", async () => {
    try {
      showToast("Menghantar bunyi ujian ke speaker TV...");
      const res = await api("/api/radio/test-sound", "POST");
      showToast(res.ok ? res.detail : `Gagal: ${res.detail}`);
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btn-audio-debug")?.addEventListener("click", async () => {
    const box = $("audio-debug-box");
    if (!box) return;
    if (box.style.display === "block") {
      box.style.display = "none";
      return;
    }
    box.style.display = "block";
    box.textContent = "Memuatkan diagnostik audio Raspberry Pi 3...";
    try {
      const dbg = await api("/api/radio/debug");
      const propsStr = dbg.mpv_props && Object.keys(dbg.mpv_props).length
        ? JSON.stringify(dbg.mpv_props)
        : "Tiada";
      const lines = [
        `Backend: ${dbg.state?.backend} | Mod: ${dbg.state?.audio_mode} (${dbg.state?.mpv_mode || "ipc"}) | mpv hidup: ${dbg.state?.mpv_alive}`,
        `Stesen: ${dbg.state?.station_name || "-"} | Main: ${dbg.state?.is_playing} | Ralat: ${dbg.state?.error || "Tiada"}`,
        `Output PipeWire: ${(dbg.sinks || []).map((s) => `${s.is_default ? "*" : ""}${s.id}. ${s.name} [${s.volume_pct}%]`).join(" | ") || "Tiada dikesan"}`,
        `Target Sink: ${dbg.target_sink_node || "(lalai sistem)"} | Status mpv: ${propsStr}`,
        `Env: XDG=${dbg.env?.XDG_RUNTIME_DIR || "-"} | PULSE=${dbg.env?.PULSE_SERVER || "-"}`,
        "--- mpv.log ---",
        dbg.mpv_log_tail || "(log kosong)",
      ];
      box.textContent = lines.join("\n");
    } catch (err) {
      box.textContent = `Gagal memuatkan log: ${err.message}`;
    }
  });

  $("audio-sinks-list")?.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-sink-id]");
    if (!btn) return;
    const sinkId = Number(btn.dataset.sinkId);
    const sinkName = btn.dataset.sinkName || "";
    try {
      const res = await api("/api/radio/output", "POST", { sink_id: sinkId, sink_name: sinkName });
      renderAudioSinks(res.sinks || []);
      showToast(res.detail || "Output audio Pi 3 ditukar & volume ditetapkan ke 100%.");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("radio-cat-filters").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-rcat]");
    if (!btn) return;
    state.radioCategory = btn.dataset.rcat;
    renderRadioStations();
  });

  $("radio-search").addEventListener("input", renderRadioStations);

  $("stations-grid").addEventListener("click", async (e) => {
    const playBtn = e.target.closest("[data-play-station]");
    if (playBtn) {
      const id = Number(playBtn.dataset.playStation);
      try {
        state.radioState = await api("/api/radio/play", "POST", { station_id: id });
        renderRadioConsole();
        renderRadioStations();
        showToast(`Memainkan ${state.radioState.station_name} di TV.`);
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const prevBtn = e.target.closest("[data-preview-station]");
    if (prevBtn) {
      const id = Number(prevBtn.dataset.previewStation);
      const st = state.stations.find((x) => x.id === id);
      if (st) {
        const audio = $("pc-preview-audio");
        audio.src = st.stream_url;
        audio.play().catch(() => {});
        showToast(`Uji strim ${st.name} di browser PC.`);
      }
      return;
    }

    const delBtn = e.target.closest("[data-del-station]");
    if (delBtn) {
      const id = Number(delBtn.dataset.delStation);
      try {
        await api(`/api/radio/stations/${id}`, "DELETE");
        showToast("Stesen radio dipadam.");
        await loadRadio();
      } catch (err) {
        showToast(err.message);
      }
    }
  });

  $("btn-radio-stop").addEventListener("click", async () => {
    try {
      state.radioState = await api("/api/radio/stop", "POST");
      const audio = $("pc-preview-audio");
      audio.pause();
      renderRadioConsole();
      renderRadioStations();
      showToast("Radio dimatikan.");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btn-radio-mute").addEventListener("click", async () => {
    try {
      const nextMute = !state.radioState.muted;
      state.radioState = await api("/api/radio/mute", "POST", { muted: nextMute });
      renderRadioConsole();
      showToast(nextMute ? "Radio disenyapkan." : "Bunyi radio dipulihkan.");
    } catch (err) {
      showToast(err.message);
    }
  });

  let volDebounce = null;
  $("radio-volume-slider").addEventListener("input", (e) => {
    const val = Number(e.target.value);
    $("radio-volume-val").textContent = `${val}%`;
    if (volDebounce) clearTimeout(volDebounce);
    volDebounce = setTimeout(async () => {
      try {
        state.radioState = await api("/api/radio/volume", "POST", { volume: val });
      } catch (_) {}
    }, 120);
  });

  $("station-add-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/radio/stations", "POST", {
        name: $("st-name").value.trim(),
        category: $("st-category").value,
        frequency: $("st-freq").value.trim(),
        stream_url: $("st-url").value.trim(),
      });
      $("station-add-form").reset();
      showToast("Stesen radio baru ditambah.");
      await loadRadio();
    } catch (err) {
      showToast(err.message);
    }
  });

  /* ---------- 4. Announcements ---------- */

  function renderNotices() {
    if (state.announcements.length === 0) {
      $("notices-admin-list").innerHTML = `<div class="card-sub">Tiada pengumuman disimpan.</div>`;
      return;
    }

    $("notices-admin-list").innerHTML = state.announcements
      .map((n) => {
        const pCls = n.priority === "segera" ? "cat-penting" : n.priority === "penting" ? "cat-tugasan" : "cat-mesyuarat";
        const pLabel = n.priority === "segera" ? "Segera" : n.priority === "penting" ? "Penting" : "Biasa";
        const statusTag = n.active ? "Aktif di TV" : "Disembunyikan";
        const expText = n.expires_at ? ` · Tamat: ${n.expires_at}` : "";
        return `
          <div class="list-row">
            <div class="list-row-main">
              <div class="list-row-title">
                <span class="badge ${pCls}">${pLabel}</span>
                <span>${escapeHtml(n.title)}</span>
                <span class="badge">${statusTag}</span>
              </div>
              <div class="list-row-meta">${escapeHtml(n.body)}${escapeHtml(expText)}</div>
            </div>
            <div class="btn-row">
              <button class="btn btn-sm" type="button" data-toggle-notice="${n.id}">${n.active ? "Sembunyi" : "Aktifkan"}</button>
              <button class="btn btn-sm" type="button" data-edit-notice="${n.id}">Edit</button>
              <button class="btn btn-sm btn-danger" type="button" data-del-notice="${n.id}">Padam</button>
            </div>
          </div>`;
      })
      .join("");
  }

  async function loadNotices() {
    const res = await api("/api/announcements");
    state.announcements = res.items || [];
    renderNotices();
  }

  function resetNoticeForm() {
    $("notice-id").value = "";
    $("notice-form").reset();
    $("notice-form-heading").textContent = "Cipta Pengumuman Baru";
    $("btn-notice-submit").textContent = "Papar di TV";
    $("btn-notice-cancel-edit").style.display = "none";
  }

  $("btn-notice-cancel-edit").addEventListener("click", resetNoticeForm);

  $("notice-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("notice-id").value;
    const payload = {
      title: $("notice-input-title").value.trim(),
      body: $("notice-input-body").value.trim(),
      priority: $("notice-input-priority").value,
      expires_at: $("notice-input-expires").value || "",
      active: true,
    };
    try {
      if (id) {
        await api(`/api/announcements/${id}`, "PUT", payload);
        showToast("Pengumuman dikemaskini.");
      } else {
        await api("/api/announcements", "POST", payload);
        showToast("Pengumuman dipaparkan di TV.");
      }
      resetNoticeForm();
      await loadNotices();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("notices-admin-list").addEventListener("click", async (e) => {
    const toggleBtn = e.target.closest("[data-toggle-notice]");
    if (toggleBtn) {
      const id = Number(toggleBtn.dataset.toggleNotice);
      const n = state.announcements.find((x) => x.id === id);
      if (!n) return;
      try {
        await api(`/api/announcements/${id}`, "PUT", {
          title: n.title,
          body: n.body,
          priority: n.priority,
          expires_at: n.expires_at || "",
          active: !n.active,
        });
        showToast(!n.active ? "Pengumuman diaktifkan." : "Pengumuman disembunyikan.");
        await loadNotices();
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const editBtn = e.target.closest("[data-edit-notice]");
    if (editBtn) {
      const id = Number(editBtn.dataset.editNotice);
      const n = state.announcements.find((x) => x.id === id);
      if (!n) return;
      $("notice-id").value = n.id;
      $("notice-input-title").value = n.title;
      $("notice-input-body").value = n.body;
      $("notice-input-priority").value = n.priority;
      $("notice-input-expires").value = n.expires_at || "";
      $("notice-form-heading").textContent = "Kemaskini Pengumuman";
      $("btn-notice-submit").textContent = "Simpan Perubahan";
      $("btn-notice-cancel-edit").style.display = "inline-flex";
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }

    const delBtn = e.target.closest("[data-del-notice]");
    if (delBtn) {
      const id = Number(delBtn.dataset.delNotice);
      try {
        await api(`/api/announcements/${id}`, "DELETE");
        showToast("Pengumuman dipadam.");
        await loadNotices();
      } catch (err) {
        showToast(err.message);
      }
    }
  });

  /* ---------- 5. Settings, JAKIM Zones & Pi System Info ---------- */

  async function loadZones() {
    const res = await api("/api/zones");
    state.zones = res.zones || [];
    const grouped = {};
    for (const z of state.zones) {
      if (!grouped[z.state]) grouped[z.state] = [];
      grouped[z.state].push(z);
    }
    $("set-prayer-zone").innerHTML = Object.entries(grouped)
      .map(
        ([st, list]) =>
          `<optgroup label="${escapeHtml(st)}">${list
            .map((z) => `<option value="${z.code}">${z.code} — ${escapeHtml(z.name)}</option>`)
            .join("")}</optgroup>`
      )
      .join("");
  }

  async function loadSettings() {
    state.settings = await api("/api/settings");
    const s = state.settings;
    $("set-office-name").value = s.office_name || "";
    $("set-office-subtitle").value = s.office_subtitle || "";
    $("set-prayer-zone").value = s.prayer_zone || "JHR02";
    $("set-notice-rotate").value = s.notice_rotate_seconds || "10";
    $("set-azan-mins").value = s.azan_mute_minutes || "5";
    $("set-ical-urls").value = s.google_ical_urls || "";
    $("set-clock-24h").checked = s.clock_24h === "true";
    $("set-auto-reset").checked = s.auto_reset_attendance !== "false";
    $("set-auto-mute-azan").checked = s.auto_mute_azan === "true";

    $("gcal-sync-status").textContent = s.last_ical_sync
      ? `Sync terakhir Google Calendar: ${s.last_ical_sync}`
      : "Mod Hybrid sedia (masukkan pautan .ics di tab Tetapan jika ingin sync Google Calendar)";

    renderAdminLogoPreview(s.logo_url || "");
  }

  function renderAdminLogoPreview(url) {
    const img = $("admin-logo-preview");
    const empty = $("admin-logo-empty");
    if (!img || !empty) return;
    if (url) {
      img.onload = () => {
        img.style.display = "block";
        empty.style.display = "none";
      };
      img.onerror = () => {
        img.style.display = "none";
        empty.style.display = "inline";
      };
      img.src = url;
    } else {
      img.style.display = "none";
      empty.style.display = "inline";
    }
  }

  $("btn-upload-logo").addEventListener("click", () => $("logo-file-input").click());

  $("logo-file-input").addEventListener("change", (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      showToast("Saiz fail logo mesti di bawah 2MB.");
      e.target.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await api("/api/logo", "POST", { data_url: reader.result });
        renderAdminLogoPreview(res.logo_url || "");
        showToast("Logo unit dikemaskini di skrin TV!");
      } catch (err) {
        showToast(err.message);
      } finally {
        e.target.value = "";
      }
    };
    reader.readAsDataURL(file);
  });

  $("btn-reset-logo").addEventListener("click", async () => {
    try {
      const res = await api("/api/logo", "DELETE");
      renderAdminLogoPreview(res.logo_url || "");
      showToast("Logo tersuai dipadam.");
    } catch (err) {
      showToast(err.message);
    }
  });

  async function loadSystemInfo() {
    try {
      const info = await api("/api/system/info");
      const urls = (info.admin_urls || []).length ? info.admin_urls.join(", ") : window.location.origin + "/admin";
      $("sys-info-grid").innerHTML = `
        <div class="sys-box">
          <div class="sys-label">URL Panel Admin LAN</div>
          <div class="sys-val">${escapeHtml(urls)}</div>
        </div>
        <div class="sys-box">
          <div class="sys-label">Hostname</div>
          <div class="sys-val">${escapeHtml(info.hostname || "-")}</div>
        </div>
        <div class="sys-box">
          <div class="sys-label">Enjin Audio Radio</div>
          <div class="sys-val">${info.radio_backend === "mpv" ? "mpv (Aktif · HDMI/3.5mm)" : "Mod Web Preview"}</div>
        </div>
        <div class="sys-box">
          <div class="sys-label">Suhu CPU Pi</div>
          <div class="sys-val tabular">${info.cpu_temp_c !== null ? info.cpu_temp_c + " °C" : "Tidak tersedia (Bukan Pi)"}</div>
        </div>
      `;
    } catch (_) {}
  }

  $("settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await api("/api/settings", "PUT", {
        office_name: $("set-office-name").value.trim(),
        office_subtitle: $("set-office-subtitle").value.trim(),
        prayer_zone: $("set-prayer-zone").value,
        notice_rotate_seconds: parseInt($("set-notice-rotate").value || "10", 10),
        azan_mute_minutes: parseInt($("set-azan-mins").value || "5", 10),
        google_ical_urls: $("set-ical-urls").value.trim(),
        clock_24h: $("set-clock-24h").checked,
        auto_reset_attendance: $("set-auto-reset").checked,
        auto_mute_azan: $("set-auto-mute-azan").checked,
      });
      state.settings = res.settings || state.settings;
      if (res.ical_sync && res.ical_sync.feeds > 0) {
        showToast(`Tetapan disimpan & ${res.ical_sync.synced} acara Google Calendar disync!`);
      } else {
        showToast("Semua tetapan disimpan dan dikemaskini di TV.");
      }
      await loadSettings();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("btn-refresh-prayer").addEventListener("click", async () => {
    try {
      const z = $("set-prayer-zone").value;
      const res = await api(`/api/prayer?zone=${encodeURIComponent(z)}&force=true`);
      showToast(`Waktu Solat ${res.zone} (${res.hijri_full}) dimuat semula.`);
    } catch (err) {
      showToast(err.message);
    }
  });

  /* ---------- Bootstrap Admin ---------- */

  async function init() {
    setDefaultTaskDate();
    try {
      await loadZones();
      await Promise.all([loadSettings(), loadTasks(), loadStaff(), loadRadio(), loadNotices(), loadSystemInfo()]);
    } catch (err) {
      showToast("Gagal memuatkan data: " + err.message);
    }
  }

  init();
})();
