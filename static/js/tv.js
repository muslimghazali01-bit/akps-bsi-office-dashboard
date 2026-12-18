/* ==========================================================================
   AKPS BSI TV Dashboard Controller
   Real-time SSE updates, live MYT clock, dual Gregorian/Hijri monthly grid,
   prayer countdown, staff roster auto-scroll, and rotating announcements.
   ========================================================================== */

(() => {
  "use strict";

  const DAYS_MY = ["Ahad", "Isnin", "Selasa", "Rabu", "Khamis", "Jumaat", "Sabtu"];
  const DAYS_SHORT_MY = ["Ahd", "Isn", "Sel", "Rab", "Kha", "Jum", "Sab"];
  const MONTHS_MY = [
    "Januari", "Februari", "Mac", "April", "Mei", "Jun",
    "Julai", "Ogos", "September", "Oktober", "November", "Disember",
  ];
  const MONTHS_SHORT_MY = [
    "Jan", "Feb", "Mac", "Apr", "Mei", "Jun",
    "Jul", "Ogo", "Sep", "Okt", "Nov", "Dis",
  ];

  const STATUS_META = {
    hadir: { label: "Hadir", cls: "status-hadir" },
    cuti: { label: "Cuti", cls: "status-cuti" },
    ctr: { label: "CTR", cls: "status-ctr" },
    mc: { label: "MC", cls: "status-mc" },
    luar: { label: "Tugas Luar", cls: "status-luar" },
    kursus: { label: "Kursus", cls: "status-kursus" },
    kkp: { label: "KKP", cls: "status-kkp" },
    time_off: { label: "Time Off", cls: "status-time_off" },
    tidak_hadir: { label: "Tidak Hadir", cls: "status-tidak_hadir" },
  };

  const PRIORITY_META = {
    segera: { label: "Segera", cls: "prio-segera" },
    penting: { label: "Penting", cls: "prio-penting" },
    biasa: { label: "Makluman", cls: "prio-biasa" },
  };

  const state = {
    viewYear: null,
    viewMonth: null,
    isCustomMonth: false,
    settings: {},
    prayer: null,
    calendar: null,
    agenda: null,
    attendance: null,
    announcements: [],
    noticeIdx: 0,
    noticeTimer: null,
    radioState: null,
    serverOffsetMs: 0,
    lastDayRendered: "",
    scrollers: {
      staff: [],
      agenda: [],
      calendar: [],
      notice: [],
    },
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getNowMYT() {
    // Convert corrected UTC epoch to Asia/Kuala_Lumpur (UTC+8)
    const nowUtc = Date.now() + state.serverOffsetMs;
    return new Date(nowUtc + 8 * 3600 * 1000);
  }

  function formatShortDate(iso) {
    if (!iso || iso.length < 10) return "";
    const parts = iso.split("-");
    return `${parseInt(parts[2], 10)} ${MONTHS_SHORT_MY[parseInt(parts[1], 10) - 1] || ""}`;
  }

  function formatTime12(hhmm) {
    if (!hhmm || !hhmm.includes(":")) return "";
    const [hStr, mStr] = hhmm.split(":");
    let h = parseInt(hStr, 10);
    if (Number.isNaN(h)) return hhmm;
    if (state.settings.clock_24h === "true") {
      return `${String(h).padStart(2, "0")}:${mStr}`;
    }
    const suffix = h >= 12 ? "PM" : "AM";
    h = h % 12 || 12;
    return `${h}:${mStr} ${suffix}`;
  }

  /* ---------- Clock & Live Prayer Countdown ---------- */

  function tickClock() {
    const d = getNowMYT();
    const hh = d.getUTCHours();
    const mm = d.getUTCMinutes();
    const ss = d.getUTCSeconds();
    const dayName = DAYS_MY[d.getUTCDay()];
    const dayNum = d.getUTCDate();
    const monthIdx = d.getUTCMonth();
    const year = d.getUTCFullYear();

    const use24 = state.settings.clock_24h === "true";
    if (use24) {
      $("clock-hm").textContent = `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
      $("clock-ampm").textContent = "MYT";
    } else {
      const h12 = hh % 12 || 12;
      $("clock-hm").textContent = `${String(h12).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
      $("clock-ampm").textContent = hh >= 12 ? "PM" : "AM";
    }
    $("clock-sec").textContent = String(ss).padStart(2, "0");
    $("date-gregorian").textContent = `${dayName}, ${dayNum} ${MONTHS_MY[monthIdx]} ${year}`;

    // Midnight rollover detection -> reload full bootstrap cleanly
    const todayKey = `${year}-${String(monthIdx + 1).padStart(2, "0")}-${String(dayNum).padStart(2, "0")}`;
    if (state.lastDayRendered && state.lastDayRendered !== todayKey) {
      state.isCustomMonth = false;
      fetchBootstrap();
    }
    state.lastDayRendered = todayKey;

    updatePrayerCountdown(hh, mm);
  }

  function updatePrayerCountdown(nowH, nowM) {
    if (!state.prayer || !state.prayer.times) return;
    const nowMins = nowH * 60 + nowM;
    let currentKey = "isha";
    let nextItem = null;

    for (const p of state.prayer.times) {
      const parts = String(p.time || "").split(":");
      if (parts.length < 2) continue;
      const pMins = parseInt(parts[0], 10) * 60 + parseInt(parts[1], 10);
      if (nowMins >= pMins) {
        currentKey = p.key;
      } else if (!nextItem) {
        nextItem = { ...p, diff: pMins - nowMins };
      }
    }

    if (!nextItem && state.prayer.times.length > 0) {
      const fajr = state.prayer.times[0];
      const [fh, fm] = fajr.time.split(":").map(Number);
      nextItem = { ...fajr, diff: 1440 - nowMins + (fh * 60 + fm) };
    }

    if (nextItem) {
      const hrs = Math.floor(nextItem.diff / 60);
      const mins = nextItem.diff % 60;
      const text = hrs > 0 ? `${nextItem.label} · ${hrs}j ${mins}m lagi` : `${nextItem.label} · ${mins} min lagi`;
      $("prayer-countdown").textContent = text;
    }

    // Highlight tiles
    const tiles = $("prayer-grid").querySelectorAll(".prayer-tile");
    tiles.forEach((el) => {
      const k = el.dataset.key;
      el.classList.toggle("is-next", Boolean(nextItem && k === nextItem.key));
      el.classList.toggle("is-current", k === currentKey && (!nextItem || k !== nextItem.key));
    });
  }

  /* ---------- Renderers ---------- */

  function renderSettings() {
    const s = state.settings;
    if (s.office_name) $("office-name").textContent = s.office_name;
    if (s.office_subtitle) $("office-subtitle").textContent = s.office_subtitle;

    const emblem = $("brand-emblem");
    const img = $("office-logo");
    const fallback = $("office-logo-fallback");
    if (s.logo_url && img && emblem && fallback) {
      img.onload = () => {
        img.style.display = "block";
        fallback.style.display = "none";
        emblem.classList.add("has-logo");
      };
      img.onerror = () => {
        img.style.display = "none";
        fallback.style.display = "block";
        emblem.classList.remove("has-logo");
      };
      img.src = s.logo_url;
    } else if (img && emblem && fallback) {
      img.style.display = "none";
      fallback.style.display = "block";
      emblem.classList.remove("has-logo");
    }
  }

  let _tvAudioUrl = "";
  let _tvAudioRetryTimer = null;
  let _tvAudioListenersBound = false;

  function scheduleTvAudioRetry() {
    if (_tvAudioRetryTimer) return;
    _tvAudioRetryTimer = setTimeout(() => {
      _tvAudioRetryTimer = null;
      const r = state.radioState;
      const audio = $("tv-browser-audio");
      if (!audio || !r || r.audio_mode !== "tv_browser" || !r.is_playing || !r.stream_url) return;
      _tvAudioUrl = r.stream_url;
      audio.src = r.stream_url;
      audio.load();
      audio.play().catch(() => scheduleTvAudioRetry());
    }, 4000);
  }

  function ensureTvAudioListeners(audio) {
    if (_tvAudioListenersBound || !audio) return;
    _tvAudioListenersBound = true;
    ["error", "stalled", "ended"].forEach((evt) => {
      audio.addEventListener(evt, () => {
        const r = state.radioState;
        if (r && r.audio_mode === "tv_browser" && r.is_playing && r.stream_url) {
          scheduleTvAudioRetry();
        }
      });
    });
  }

  function syncTvBrowserAudio(r) {
    const audio = $("tv-browser-audio");
    if (!audio) return;
    ensureTvAudioListeners(audio);

    if (!r || r.audio_mode !== "tv_browser" || !r.is_playing || !r.stream_url) {
      if (_tvAudioRetryTimer) {
        clearTimeout(_tvAudioRetryTimer);
        _tvAudioRetryTimer = null;
      }
      if (!audio.paused) audio.pause();
      if (_tvAudioUrl) {
        audio.removeAttribute("src");
        audio.load();
        _tvAudioUrl = "";
      }
      return;
    }

    audio.volume = Math.max(0, Math.min(1, (r.volume ?? 65) / 100));
    audio.muted = Boolean(r.muted || r.azan_muted);
    if (_tvAudioUrl !== r.stream_url) {
      if (_tvAudioRetryTimer) {
        clearTimeout(_tvAudioRetryTimer);
        _tvAudioRetryTimer = null;
      }
      _tvAudioUrl = r.stream_url;
      audio.src = r.stream_url;
      audio.play().catch(() => scheduleTvAudioRetry());
    } else if (audio.paused) {
      audio.play().catch(() => scheduleTvAudioRetry());
    }
  }

  function renderRadio(r) {
    if (!r) return;
    state.radioState = r;
    const cap = $("radio-capsule");
    cap.classList.toggle("is-playing", Boolean(r.is_playing && !r.muted && !r.azan_muted));
    cap.classList.toggle("is-muted", Boolean(r.is_playing && (r.muted || r.azan_muted)));

    if (r.is_playing && r.station_name) {
      $("radio-station-name").textContent = r.station_name;
      if (r.azan_muted) {
        $("radio-station-sub").textContent = "Disenyapkan sementara · Waktu Solat";
      } else if (r.muted) {
        $("radio-station-sub").textContent = `${r.station_frequency || r.station_category} · Senyap`;
      } else if (r.error) {
        $("radio-station-sub").textContent = r.error;
      } else {
        $("radio-station-sub").textContent = r.station_frequency
          ? `${r.station_frequency} · Siaran Langsung`
          : `${r.station_category || "Radio Malaysia"} · Langsung`;
      }
    } else {
      $("radio-station-name").textContent = "Radio Pejabat";
      $("radio-station-sub").textContent = "Dimatikan · Kawal dari PC Admin";
    }
    $("radio-vol-badge").textContent = r.muted || r.azan_muted ? "MUTE" : `${r.volume ?? 65}%`;
    syncTvBrowserAudio(r);
  }

  function renderPrayer() {
    const p = state.prayer;
    if (!p) return;
    $("date-hijri").textContent = p.hijri_full || "";
    const shortArea = (p.zone_name || "").split(",")[0];
    $("prayer-zone-title").textContent = `Waktu Solat · ${shortArea} (${p.zone})`;

    const html = (p.times || [])
      .map(
        (t) => `
        <div class="prayer-tile" data-key="${escapeHtml(t.key)}">
          <span class="prayer-name">${escapeHtml(t.label)}</span>
          <span class="prayer-time tabular">${escapeHtml(t.time)}</span>
        </div>`
      )
      .join("");
    $("prayer-grid").innerHTML = html;

    const now = getNowMYT();
    updatePrayerCountdown(now.getUTCHours(), now.getUTCMinutes());
  }

  function registerScrollers(group, elements, opts) {
    const list = [];
    elements.forEach((el) => {
      if (!el) return;
      el.scrollTop = 0;
      list.push({
        el,
        pos: 0,
        dir: 1,
        pause: opts.initialPause ?? opts.pauseTop ?? 70,
        speed: opts.speed ?? 0.6,
        pauseTop: opts.pauseTop ?? 70,
        pauseBottom: opts.pauseBottom ?? 60,
      });
    });
    state.scrollers[group] = list;
  }

  function formatAgendaDayLabel(dayObj) {
    const shortDate = formatShortDate(dayObj.date);
    if (dayObj.day_offset === 0) return `Hari Ini · ${shortDate}`;
    if (dayObj.day_offset === 1) return `Esok · ${shortDate}`;
    if (dayObj.day_offset === 2) return `Lusa · ${shortDate}`;
    const dt = new Date(`${dayObj.date}T00:00:00Z`);
    const shortDay = Number.isNaN(dt.getTime()) ? "" : DAYS_SHORT_MY[dt.getUTCDay()];
    return shortDay ? `${shortDay} · ${shortDate}` : shortDate;
  }

  function renderCalendar() {
    const cal = state.calendar;
    if (!cal) return;
    state.viewYear = cal.year;
    state.viewMonth = cal.month;

    $("cal-month-title").textContent = `${MONTHS_MY[cal.month - 1]} ${cal.year}`;
    $("cal-hijri-range").textContent = cal.hijri_header || "";

    const cellsHtml = (cal.cells || [])
      .map((cell) => {
        const classes = ["cal-cell"];
        if (!cell.in_month) classes.push("is-outside");
        if (cell.is_weekend) classes.push("is-weekend");
        if (cell.is_today) classes.push("is-today");

        const isFirstHijri = cell.hijri_day === 1;
        const hijriText = isFirstHijri ? `1 ${cell.hijri_month_short}` : String(cell.hijri_day);

        // Render all events for this date; cells with overflowing events auto-scroll smoothly
        const allEvents = cell.events || [];
        const chipsHtml = allEvents
          .map((ev) => {
            const catCls = `cat-${ev.category || "tugasan"}`;
            const timePart = ev.start_time
              ? `<span class="cal-event-time tabular">${escapeHtml(ev.start_time)}</span>`
              : "";
            return `
              <div class="cal-event-chip ${catCls}" title="${escapeHtml(ev.title)}">
                <span class="cal-event-bar"></span>
                ${timePart}
                <span class="cal-event-title">${escapeHtml(ev.title)}</span>
              </div>`;
          })
          .join("");

        return `
          <div class="${classes.join(" ")}" data-date="${cell.date}">
            <div class="cell-top">
              <span class="cell-greg tabular">${cell.day}</span>
              <span class="cell-hijri tabular ${isFirstHijri ? "is-first-hijri" : ""}" title="${escapeHtml(cell.hijri_full)}">${escapeHtml(hijriText)}</span>
            </div>
            <div class="cell-events">
              ${chipsHtml}
            </div>
          </div>`;
      })
      .join("");

    const gridEl = $("cal-grid");
    gridEl.innerHTML = cellsHtml;
    registerScrollers("calendar", Array.from(gridEl.querySelectorAll(".cell-events")), {
      speed: 0.45,
      initialPause: 85,
      pauseTop: 85,
      pauseBottom: 70,
    });

    const syncMeta = cal.last_ical_sync
      ? `Sync Google Calendar: ${cal.last_ical_sync}`
      : "Mod Kalendar Hybrid (Lokal + Google iCal)";
    $("footer-sync-meta").textContent = syncMeta;
  }

  function renderAgenda() {
    const ag = state.agenda;
    if (!ag) return;
    const todayList = ag.today || [];
    const days = Array.isArray(ag.days) ? ag.days.slice(0, 3) : [];
    const totalCount = days.reduce((acc, d) => acc + (d.events || []).length, 0);

    $("agenda-heading").textContent = "Agenda 3 Hari";
    $("agenda-count").textContent = `${totalCount} Aktiviti`;
    if ($("agenda-sub")) {
      $("agenda-sub").textContent =
        todayList.length > 0 ? `${todayList.length} Hari Ini` : "Hari Ini · Terdekat";
    }

    const listEl = $("agenda-list");
    if (days.length === 0) {
      listEl.innerHTML = `<div class="agenda-empty">Tiada tugasan dijadualkan. Tambah tugasan di Panel Admin PC.</div>`;
      registerScrollers("agenda", [], {});
      return;
    }

    listEl.innerHTML = days
      .map((dayObj) => {
        const evs = dayObj.events || [];
        const dayLabel = formatAgendaDayLabel(dayObj);
        const countBadge =
          evs.length > 1 ? `<span class="agenda-day-badge tabular">${evs.length} Agenda</span>` : "";

        const itemsHtml =
          evs.length > 0
            ? evs
                .map((ev) => {
                  const catCls = `cat-${ev.category || "tugasan"}`;
                  const timeStr = ev.start_time
                    ? ev.end_time
                      ? `${formatTime12(ev.start_time)} – ${formatTime12(ev.end_time)}`
                      : formatTime12(ev.start_time)
                    : "Sepanjang Hari";
                  const locStr =
                    ev.location || (ev.source === "google" ? "Google Calendar" : "Pejabat UKK AKPS BSI");
                  return `
                    <div class="agenda-item ${catCls}">
                      <span class="agenda-time-tag tabular">${escapeHtml(timeStr)}</span>
                      <div class="agenda-card-title">${escapeHtml(ev.title)}</div>
                      <div class="agenda-card-loc">${escapeHtml(locStr)}</div>
                    </div>`;
                })
                .join("")
            : `<div class="agenda-day-empty">Tiada agenda dijadualkan</div>`;

        return `
          <div class="agenda-day-card ${dayObj.is_today ? "is-today" : ""}" data-date="${escapeHtml(dayObj.date)}">
            <div class="agenda-day-head">
              <span class="agenda-day-title">${escapeHtml(dayLabel)}</span>
              ${countBadge}
            </div>
            <div class="agenda-day-viewport">
              <div class="agenda-day-list">${itemsHtml}</div>
            </div>
          </div>`;
      })
      .join("");

    registerScrollers("agenda", Array.from(listEl.querySelectorAll(".agenda-day-viewport")), {
      speed: 0.55,
      initialPause: 75,
      pauseTop: 75,
      pauseBottom: 65,
    });
  }

  function renderAttendance() {
    const att = state.attendance;
    if (!att) return;
    const counts = att.counts || {};
    const hadir = counts.hadir || 0;
    const cuti = counts.cuti || 0;
    const ctr = counts.ctr || 0;
    const mc = counts.mc || 0;
    const other =
      (counts.luar || 0) +
      (counts.kursus || 0) +
      (counts.kkp || 0) +
      (counts.time_off || 0) +
      (counts.tidak_hadir || 0);

    $("attendance-ratio").textContent = `${hadir} / ${att.total || 0} Hadir`;
    $("stat-hadir").textContent = hadir;
    $("stat-cuti").textContent = cuti;
    if ($("stat-ctr")) $("stat-ctr").textContent = ctr;
    $("stat-mc").textContent = mc;
    $("stat-luar").textContent = other;

    const items = att.items || [];
    const listEl = $("staff-list");
    if (items.length === 0) {
      listEl.innerHTML = `<div class="agenda-empty" style="padding:12px">Tiada senarai staf. Tambah staf melalui Panel Admin PC.</div>`;
      registerScrollers("staff", [], {});
      return;
    }

    listEl.innerHTML = items
      .map((st) => {
        const meta = STATUS_META[st.status] || STATUS_META.hadir;
        let detail = st.role || "";
        if (st.note) {
          detail = st.note;
        } else if (st.status === "ctr") {
          detail = "Cuti Tanpa Rekod";
        } else if (st.status === "kkp") {
          detail = "Kebenaran Keluar Pejabat";
        }
        if (st.status !== "hadir" && st.leave_start && st.leave_end && st.leave_end !== st.leave_start) {
          const rng = `${formatShortDate(st.leave_start)} – ${formatShortDate(st.leave_end)}`;
          detail = detail ? `${detail} (${rng})` : rng;
        } else if (st.status !== "hadir" && st.leave_end && !detail) {
          detail = `Hingga ${formatShortDate(st.leave_end)}`;
        }

        return `
          <div class="staff-row ${meta.cls}">
            <div class="staff-left">
              <span class="staff-dot"></span>
              <div class="staff-info">
                <span class="staff-name">${escapeHtml(st.name)}</span>
                <span class="staff-detail">${escapeHtml(detail || "Bertugas di pejabat")}</span>
              </div>
            </div>
            <span class="staff-pill">${escapeHtml(meta.label)}</span>
          </div>`;
      })
      .join("");

    // Register 3-row staff viewport for smooth auto-scroll across all staff
    registerScrollers("staff", [$("staff-viewport")], {
      speed: 0.75,
      initialPause: 60,
      pauseTop: 65,
      pauseBottom: 60,
    });
  }

  function renderAnnouncementFrame() {
    const list = state.announcements || [];
    const counterEl = $("notice-counter");
    const unitTagEl = $("notice-unit-tag");

    if (list.length === 0) {
      $("notice-priority").className = "notice-priority-pill prio-biasa";
      $("notice-priority").textContent = "Makluman";
      $("notice-dots").innerHTML = "";
      $("notice-title").textContent = "Tiada pengumuman aktif buat masa ini.";
      $("notice-body").textContent = "Tambah pengumuman unit melalui Panel Admin PC untuk dipaparkan di sini.";
      if (counterEl) counterEl.textContent = "Makluman Rasmi Unit";
      if (unitTagEl) unitTagEl.textContent = "AKPS BSI";
      registerScrollers("notice", [$("notice-body-viewport")], { speed: 0.45, pauseTop: 90, pauseBottom: 75 });
      return;
    }

    if (state.noticeIdx >= list.length) state.noticeIdx = 0;
    const current = list[state.noticeIdx];
    const pMeta = PRIORITY_META[current.priority] || PRIORITY_META.biasa;

    $("notice-priority").className = `notice-priority-pill ${pMeta.cls}`;
    $("notice-priority").textContent = pMeta.label;
    $("notice-title").textContent = current.title;
    $("notice-body").textContent = current.body;

    if (counterEl) {
      counterEl.textContent =
        list.length > 1
          ? `Pengumuman ${state.noticeIdx + 1} daripada ${list.length}`
          : "Makluman Rasmi Unit";
    }
    if (unitTagEl) {
      unitTagEl.textContent = current.expires_at
        ? `Sah hingga ${formatShortDate(current.expires_at)}`
        : "UKK · AKPS BSI";
    }

    $("notice-dots").innerHTML =
      list.length > 1
        ? list
            .map((_, idx) => `<span class="notice-dot ${idx === state.noticeIdx ? "is-active" : ""}"></span>`)
            .join("")
        : "";

    registerScrollers("notice", [$("notice-body-viewport")], {
      speed: 0.45,
      initialPause: 90,
      pauseTop: 90,
      pauseBottom: 75,
    });
  }

  function restartNoticeRotation() {
    if (state.noticeTimer) clearInterval(state.noticeTimer);
    const secs = Math.max(4, parseInt(state.settings.notice_rotate_seconds || "10", 10) || 10);
    renderAnnouncementFrame();
    if ((state.announcements || []).length > 1) {
      state.noticeTimer = setInterval(() => {
        state.noticeIdx = (state.noticeIdx + 1) % state.announcements.length;
        renderAnnouncementFrame();
      }, secs * 1000);
    }
  }

  /* ---------- Unified Pi-3-Friendly Auto-Scroll Engine ---------- */
  function startAutoScrollers() {
    setInterval(() => {
      const groups = Object.values(state.scrollers);
      for (let g = 0; g < groups.length; g += 1) {
        const list = groups[g];
        for (let i = 0; i < list.length; i += 1) {
          const t = list[i];
          const el = t.el;
          if (!el || !el.isConnected) continue;
          const maxScroll = el.scrollHeight - el.clientHeight;
          if (maxScroll <= 3) continue;

          if (t.pause > 0) {
            t.pause -= 1;
            continue;
          }

          t.pos += t.dir * t.speed;
          if (t.pos >= maxScroll) {
            t.pos = maxScroll;
            t.dir = -1;
            t.pause = t.pauseBottom;
          } else if (t.pos <= 0) {
            t.pos = 0;
            t.dir = 1;
            t.pause = t.pauseTop;
          }
          el.scrollTop = t.pos;
        }
      }
    }, 45);
  }

  /* ---------- Data Fetching ---------- */

  async function fetchBootstrap() {
    try {
      const qs = state.isCustomMonth && state.viewYear && state.viewMonth
        ? `?year=${state.viewYear}&month=${state.viewMonth}`
        : "";
      const resp = await fetch(`/api/bootstrap${qs}`, { cache: "no-store" });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();

      if (data.server_time) {
        const srvMs = Date.parse(data.server_time);
        if (!Number.isNaN(srvMs)) {
          state.serverOffsetMs = srvMs - Date.now();
        }
      }

      state.settings = data.settings || {};
      state.prayer = data.prayer || null;
      state.calendar = data.calendar || null;
      state.agenda = data.agenda || null;
      state.attendance = data.attendance || null;
      state.announcements = data.announcements || [];

      if (data.admin_url && $("footer-admin-link")) {
        $("footer-admin-link").textContent = `Admin PC: ${data.admin_url}`;
      }

      renderSettings();
      renderPrayer();
      renderCalendar();
      renderAgenda();
      renderAttendance();
      restartNoticeRotation();
      renderRadio(data.radio?.state);
      tickClock();
    } catch (err) {
      console.error("Gagal memuatkan data dashboard:", err);
    }
  }

  async function refreshCalendarOnly() {
    try {
      const qs = state.isCustomMonth && state.viewYear && state.viewMonth
        ? `?year=${state.viewYear}&month=${state.viewMonth}`
        : "";
      const resp = await fetch(`/api/calendar${qs}`, { cache: "no-store" });
      if (!resp.ok) return;
      const data = await resp.json();
      state.calendar = data.calendar;
      state.agenda = data.agenda;
      renderCalendar();
      renderAgenda();
    } catch (err) {
      console.error(err);
    }
  }

  async function refreshAttendanceOnly() {
    try {
      const resp = await fetch("/api/staff", { cache: "no-store" });
      if (!resp.ok) return;
      state.attendance = await resp.json();
      renderAttendance();
    } catch (err) {
      console.error(err);
    }
  }

  async function refreshAnnouncementsOnly() {
    try {
      const resp = await fetch("/api/announcements?only_active=true", { cache: "no-store" });
      if (!resp.ok) return;
      const data = await resp.json();
      state.announcements = data.items || [];
      state.noticeIdx = 0;
      restartNoticeRotation();
    } catch (err) {
      console.error(err);
    }
  }

  /* ---------- Month Navigation ---------- */

  function shiftMonth(delta) {
    if (!state.viewYear || !state.viewMonth) return;
    let m = state.viewMonth + delta;
    let y = state.viewYear;
    if (m < 1) {
      m = 12;
      y -= 1;
    } else if (m > 12) {
      m = 1;
      y += 1;
    }
    state.viewYear = y;
    state.viewMonth = m;
    state.isCustomMonth = true;
    refreshCalendarOnly();
  }

  /* ---------- SSE Real-Time Connection ---------- */

  function connectSSE() {
    const dot = $("live-dot");
    const statusText = $("live-status-text");
    const es = new EventSource("/api/events");

    es.addEventListener("connected", () => {
      dot.classList.remove("is-offline");
      statusText.textContent = "Sambungan Langsung · Kemaskini Automatik";
    });

    es.addEventListener("calendar_updated", () => refreshCalendarOnly());
    es.addEventListener("attendance_updated", () => refreshAttendanceOnly());
    es.addEventListener("announcements_updated", () => refreshAnnouncementsOnly());
    es.addEventListener("radio_updated", (ev) => {
      try {
        renderRadio(JSON.parse(ev.data));
      } catch (_) {}
    });
    es.addEventListener("settings_updated", () => fetchBootstrap());

    es.onerror = () => {
      dot.classList.add("is-offline");
      statusText.textContent = "Menyambung semula ke pelayan...";
    };
  }

  /* ---------- Init ---------- */

  $("btn-prev-month").addEventListener("click", () => shiftMonth(-1));
  $("btn-next-month").addEventListener("click", () => shiftMonth(1));
  $("btn-today-month").addEventListener("click", () => {
    state.isCustomMonth = false;
    state.viewYear = null;
    state.viewMonth = null;
    refreshCalendarOnly();
  });

  fetchBootstrap();
  connectSSE();
  startAutoScrollers();
  setInterval(tickClock, 1000);
  // Periodic safety refresh every 10 minutes
  setInterval(fetchBootstrap, 10 * 60 * 1000);
})();
