"use strict";

const state = {
  meta: null,
  snapshot: null,
  adbStreaming: false,
  draftNotes: {},
  activeLeftTab: "direct",
  activeRightTab: "stream",
  selectedScenarioGroup: "ALL",
  selectedScenarioId: null,
  logStatusFilter: "ALL",
  logSearchQuery: "",
  directSimEval: null,
  pollTimer: null,
};

const ACTION_LABELS = {
  scan_has_items: "Quét có dữ liệu (Màn Results > 0 mục)",
  scan_empty: "Quét rỗng 0 mục (Màn Empty)",
  delete: "Delete (Xóa trực tiếp -> Màn Success)",
  move_to_trash: "Move to Trash / Recycle Bin (-> Màn Move Success)",
  compress: "Compress (Nén ảnh / video / tệp ZIP -> Màn Compress Success)",
  uninstall: "Uninstall (Gỡ cài đặt ứng dụng)",
};

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(msg) {
  const banner = document.getElementById("toastBanner");
  banner.textContent = msg;
  banner.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => banner.classList.add("hidden"), 4200);
}

function safeAction(asyncFn) {
  return async (...args) => {
    try {
      await asyncFn(...args);
    } catch (err) {
      showToast(`Lỗi: ${err && err.message ? err.message : String(err)}`);
    }
  };
}

async function apiGet(path) {
  const resp = await fetch(path, { cache: "no-store" });
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  return resp.json();
}

async function apiPost(path, body = {}) {
  const resp = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
  return data;
}

function statusTagHtml(status) {
  const map = {
    PASS: ["tag-pass", "PASS"],
    FAIL: ["tag-fail", "SAI SPEC (FAIL)"],
    DUPLICATE: ["tag-dup", "BẮN TRÙNG"],
    WAITING: ["tag-wait", "ĐANG CHỜ"],
    SKIP: ["tag-wait", "BỎ QUA"],
    INFO: ["tag-wait", "NGỮ CẢNH"],
  };
  const [cls, text] = map[status] || ["tag-wait", status];
  return `<span class="tag ${cls}">${escapeHtml(text)}</span>`;
}

async function loadInitialMeta() {
  state.meta = await apiGet("/api/meta");
  const git = state.meta.git_version || {};
  document.getElementById("gitVersionBadge").textContent = `git: ${git.sha || "local"}`;
  document.getElementById("gitVersionBadge").title = `${git.subject || ""} (${git.date || ""})`;

  renderAdbDevices(state.meta.adb);
  initDirectSimulatorControls();
  initScenarioControls();
  renderSpecReference();

  await refreshSession();
  await runCalculator();

  state.pollTimer = setInterval(pollLiveSession, 1200);
}

function renderAdbDevices(adbInfo) {
  const sel = document.getElementById("adbDeviceSelect");
  const btnToggle = document.getElementById("btnToggleAdb");
  const btnClear = document.getElementById("btnClearAdb");
  const dot = document.getElementById("adbLiveDot");

  if (!adbInfo || !adbInfo.adb_available) {
    sel.innerHTML = `<option value="">Máy chưa cài ADB (Dùng Dán Logcat)</option>`;
    sel.disabled = true;
    btnToggle.disabled = true;
    btnClear.disabled = true;
    dot.className = "status-dot dot-idle";
    return;
  }

  sel.disabled = false;
  btnToggle.disabled = false;
  btnClear.disabled = false;

  const devices = adbInfo.devices || [];
  const prevVal = sel.value;
  if (devices.length === 0) {
    sel.innerHTML = `<option value="">Chưa thấy máy Android qua USB</option>`;
  } else {
    sel.innerHTML = devices
      .map((d) => {
        const label = `${d.model} (${d.serial}) [${d.state}]`;
        return `<option value="${escapeHtml(d.serial)}">${escapeHtml(label)}</option>`;
      })
      .join("");
    if (adbInfo.active_serial) {
      sel.value = adbInfo.active_serial;
    } else if (prevVal && devices.some((d) => d.serial === prevVal)) {
      sel.value = prevVal;
    }
  }

  updateAdbLiveIndicator(adbInfo);
}

function updateAdbLiveIndicator(adbStatus) {
  if (!adbStatus) return;
  state.adbStreaming = Boolean(adbStatus.streaming);
  if (state.snapshot) {
    state.snapshot.adb = adbStatus;
  }
  const btnToggle = document.getElementById("btnToggleAdb");
  const dot = document.getElementById("adbLiveDot");
  if (state.adbStreaming) {
    dot.className = "status-dot dot-live";
    btnToggle.textContent = `Dừng ADB (${adbStatus.active_serial || "Live"})`;
    btnToggle.classList.add("live-active");
  } else {
    dot.className = "status-dot dot-idle";
    btnToggle.textContent = "Bắt ADB Trực Tiếp";
    btnToggle.classList.remove("live-active");
  }
}

function initDirectSimulatorControls() {
  const featSel = document.getElementById("simFeatureSelect");
  const actSel = document.getElementById("simActionSelect");
  const qualSel = document.getElementById("simQualitySelect");

  const catalog = state.meta.feature_catalog;
  const newlyAdded = new Set(state.meta.newly_added_funnel_features || []);
  const dualSet = new Set(state.meta.dual_emission_features || []);

  // Đưa 5 tính năng mới bổ sung & Screenshot lên đầu hoặc gắn nhãn rõ ràng để Tester dễ chọn
  const orderedKeys = [
    ...Object.keys(catalog).filter((k) => newlyAdded.has(k)),
    ...Object.keys(catalog).filter((k) => !newlyAdded.has(k)),
  ];

  featSel.innerHTML = orderedKeys
    .map((key) => {
      const item = catalog[key];
      const prefix = newlyAdded.has(key)
        ? "[MỚI + DUAL] "
        : dualSet.has(key)
        ? "[DUAL] "
        : "";
      return `<option value="${escapeHtml(key)}">${escapeHtml(prefix + key + " — " + item.label)}</option>`;
    })
    .join("");

  const syncActionsForFeature = () => {
    const fn = featSel.value;
    const item = catalog[fn];
    const prevAct = actSel.value;
    actSel.innerHTML = item.actions
      .map((a) => `<option value="${escapeHtml(a)}">${escapeHtml(ACTION_LABELS[a] || a)}</option>`)
      .join("");
    if (item.actions.includes(prevAct)) {
      actSel.value = prevAct;
    } else if (item.actions.includes("delete")) {
      actSel.value = "delete";
    }
    syncQualityVisibility();
    refreshDirectSimulation();
  };

  const syncQualityVisibility = () => {
    const fn = featSel.value;
    const act = actSel.value;
    const item = catalog[fn];
    const wrap = document.getElementById("simQualityWrap");
    if (act === "compress" && item.compress_mode === "media") {
      wrap.classList.remove("hidden");
    } else {
      wrap.classList.add("hidden");
    }
  };

  featSel.addEventListener("change", syncActionsForFeature);
  actSel.addEventListener("change", () => {
    syncQualityVisibility();
    refreshDirectSimulation();
  });
  qualSel.addEventListener("change", refreshDirectSimulation);

  syncActionsForFeature();
}

async function refreshDirectSimulation() {
  const fn = document.getElementById("simFeatureSelect").value;
  const act = document.getElementById("simActionSelect").value;
  const qual = document.getElementById("simQualitySelect").value;
  if (!fn || !act) return;

  const res = await apiPost("/api/simulate", {
    feature_name: fn,
    action_mode: act,
    compress_quality: qual,
  });
  state.directSimEval = res;
  renderDirectSimulation(res);
}

function renderDirectSimulation(sim) {
  if (!sim) return;
  const badgesRow = document.getElementById("simBadgesRow");
  const badges = [statusTagHtml(sim.overall_status)];
  if (sim.is_newly_added) {
    badges.push(`<span class="tag tag-new">Mới đồng bộ Funnel</span>`);
  }
  if (sim.is_dual_emission) {
    badges.push(`<span class="tag tag-dual">Phát kép (Dual-Emission)</span>`);
  }
  badgesRow.innerHTML = badges.join("");

  const stepsHtml = (sim.steps || [])
    .map((s) => `<li>${escapeHtml(s)}</li>`)
    .join("");

  const expectedHtml = (sim.expected_events || [])
    .map((ev) => {
      const paramsChips = Object.entries(ev.expected_params || {})
        .map(([k, v]) => `<span class="kv-chip"><b>${escapeHtml(k)}</b> : ${escapeHtml(v)}</span>`)
        .join("");
      const sampleLine =
        `logEvent: ${ev.event_name} ` +
        Object.entries(ev.expected_params || {})
          .map(([k, v]) => `(${k} : ${v})`)
          .join(" ");
      return `
        <div class="expected-event-box">
          <div class="expected-header">
            <code>${escapeHtml(ev.event_name)}</code>
            <button class="btn btn-ghost btn-copy-sample" data-sample="${escapeHtml(sampleLine)}">Copy mẫu</button>
          </div>
          <div class="hint-text" style="margin:2px 0 6px">${escapeHtml(ev.description)}</div>
          <div class="param-kv-list">${paramsChips}</div>
        </div>
      `;
    })
    .join("");

  const rulesHtml = (sim.rules || [])
    .map(
      (r) => `
      <div class="rule-check-item">
        <div>
          <div><strong>${escapeHtml(r.label)}</strong></div>
          <div class="hint-text" style="margin:2px 0 0">${escapeHtml(r.detail)}</div>
        </div>
        <div>${statusTagHtml(r.status)}</div>
      </div>
    `
    )
    .join("");

  const notesHtml = (sim.notes || [])
    .map((n) => `<div class="note-callout">${escapeHtml(n)}</div>`)
    .join("");

  const container = document.getElementById("directSimulationResult");
  container.innerHTML = `
    <h3>Các Bước Thao Tác Trên Điện Thoại — ${escapeHtml(sim.feature_label)}</h3>
    <ol class="step-list">${stepsHtml}</ol>
    <h3>Kết Quả Tự Động Chấm Từ Mốc <code>#${escapeHtml(sim.since_seq)}</code></h3>
    <div>${rulesHtml}</div>
    <h3 style="margin-top:12px">Chuỗi Sự Kiện &amp; Tham Số Mong Đợi</h3>
    <div>${expectedHtml}</div>
    ${notesHtml}
  `;

  container.querySelectorAll(".btn-copy-sample").forEach((btn) => {
    btn.addEventListener("click", () => {
      navigator.clipboard.writeText(btn.dataset.sample || "");
      showToast("Đã copy dòng mẫu logEvent vào clipboard.");
    });
  });
}

function initScenarioControls() {
  const scenarios = state.meta.scenarios || [];
  const groups = ["ALL", ...new Set(scenarios.map((s) => s.group))];
  const filterBar = document.getElementById("scenarioGroupFilters");

  filterBar.innerHTML = groups
    .map(
      (g) =>
        `<button class="chip ${g === "ALL" ? "active" : ""}" data-group="${escapeHtml(g)}">${
          g === "ALL" ? `Tất cả (${scenarios.length})` : escapeHtml(g)
        }</button>`
    )
    .join("");

  filterBar.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedScenarioGroup = btn.dataset.group;
      filterBar.querySelectorAll(".chip").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderScenarioList();
    });
  });

  if (scenarios.length > 0) {
    state.selectedScenarioId = scenarios[0].id;
  }
}

function renderScenarioList() {
  if (!state.meta || !state.snapshot) return;
  const scenarios = state.meta.scenarios.filter(
    (s) => state.selectedScenarioGroup === "ALL" || s.group === state.selectedScenarioGroup
  );
  const statuses = state.snapshot.scenario_statuses || {};
  const listEl = document.getElementById("scenarioListContainer");

  listEl.innerHTML = scenarios
    .map((s) => {
      const st = statuses[s.id] || { effective_status: "WAITING" };
      const selectedCls = s.id === state.selectedScenarioId ? "selected" : "";
      return `
        <div class="scenario-item ${selectedCls}" data-sid="${escapeHtml(s.id)}">
          <div>
            <div style="font-weight:600">${escapeHtml(s.title)}</div>
            <div class="hint-text" style="margin:2px 0 0">${escapeHtml(s.target)}</div>
          </div>
          <div>${statusTagHtml(st.effective_status)}</div>
        </div>
      `;
    })
    .join("");

  listEl.querySelectorAll(".scenario-item").forEach((el) => {
    el.addEventListener("click", () => {
      state.selectedScenarioId = el.dataset.sid;
      renderScenarioList();
      renderSelectedScenarioDetail();
    });
  });

  renderSelectedScenarioDetail();
}

function renderSelectedScenarioDetail() {
  const container = document.getElementById("scenarioDetailContainer");
  if (!state.meta || !state.snapshot || !state.selectedScenarioId) {
    container.innerHTML = "";
    return;
  }
  const sc = state.meta.scenarios.find((s) => s.id === state.selectedScenarioId);
  if (!sc) return;

  const st = state.snapshot.scenario_statuses[sc.id] || {
    auto_status: "WAITING",
    effective_status: "WAITING",
    rules: [],
    manual: null,
  };

  const stepsHtml = sc.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("");
  const rulesHtml = (st.rules || [])
    .map(
      (r) => `
      <div class="rule-check-item">
        <div>
          <div><strong>${escapeHtml(r.label)}</strong></div>
          <div class="hint-text" style="margin:2px 0 0">${escapeHtml(r.detail)}</div>
        </div>
        <div>${statusTagHtml(r.status)}</div>
      </div>
    `
    )
    .join("");

  const notesHtml = (sc.notes || [])
    .map((n) => `<div class="note-callout">${escapeHtml(n)}</div>`)
    .join("");

  // Nếu Tester đang gõ ghi chú dở trong #manualNoteInput khi polling nền chạy, chỉ cập nhật badge mà không xóa focus
  const activeEl = document.activeElement;
  if (
    activeEl &&
    activeEl.id === "manualNoteInput" &&
    container.dataset.renderedScenarioId === sc.id
  ) {
    const statusHeader = document.getElementById("scenarioLiveBadges");
    const rulesWrap = document.getElementById("scenarioLiveRules");
    if (statusHeader) {
      statusHeader.innerHTML = `Tự động: ${statusTagHtml(st.auto_status)} &nbsp;•&nbsp; Kết luận: ${statusTagHtml(st.effective_status)}`;
    }
    if (rulesWrap) {
      rulesWrap.innerHTML = rulesHtml;
    }
    return;
  }

  const savedNote = st.manual && st.manual.note ? st.manual.note : "";
  const currentNote =
    Object.prototype.hasOwnProperty.call(state.draftNotes, sc.id)
      ? state.draftNotes[sc.id]
      : savedNote;

  container.dataset.renderedScenarioId = sc.id;
  container.innerHTML = `
    <div class="panel-header-row" style="margin-bottom:8px">
      <h3>${escapeHtml(sc.title)}</h3>
      <button id="btnScenarioCheckpoint" class="btn btn-accent">Đánh dấu mốc &amp; Test</button>
    </div>
    <div id="scenarioLiveBadges" style="margin-bottom:8px">
      Tự động: ${statusTagHtml(st.auto_status)} &nbsp;•&nbsp; Kết luận: ${statusTagHtml(st.effective_status)}
    </div>
    <ol class="step-list">${stepsHtml}</ol>
    <div class="expected-event-box">
      <strong>Kết quả mong đợi:</strong> ${escapeHtml(sc.expected_summary)}
    </div>
    <h3>Checklist Tự Động Chấm Từ Mốc <code>#${escapeHtml(state.snapshot.checkpoint_seq)}</code></h3>
    <div id="scenarioLiveRules">${rulesHtml}</div>
    ${notesHtml}
    <div class="verdict-controls">
      <input type="text" id="manualNoteInput" placeholder="Ghi chú của Tester (máy test, số MB, lý do lỗi...)" value="${escapeHtml(currentNote)}" />
      <button class="btn btn-primary" data-verdict="PASS">Xác nhận PASS</button>
      <button class="btn btn-danger-ghost" data-verdict="FAIL">Đánh dấu FAIL</button>
      <button class="btn btn-ghost" data-verdict="RESET">Theo Tự Động</button>
    </div>
  `;

  const noteInputEl = document.getElementById("manualNoteInput");
  noteInputEl.addEventListener("input", () => {
    state.draftNotes[sc.id] = noteInputEl.value;
  });

  document.getElementById("btnScenarioCheckpoint").addEventListener("click", safeAction(markCheckpointAction));
  container.querySelectorAll("[data-verdict]").forEach((btn) => {
    btn.addEventListener(
      "click",
      safeAction(async () => {
        const note = document.getElementById("manualNoteInput").value;
        const res = await apiPost("/api/session/verdict", {
          item_id: sc.id,
          verdict: btn.dataset.verdict,
          note,
        });
        delete state.draftNotes[sc.id];
        applySnapshot(res.snapshot);
        showToast(`Đã cập nhật kết luận cho kịch bản ${sc.id}.`);
      })
    );
  });
}

async function refreshSession() {
  const snap = await apiGet("/api/session");
  applySnapshot(snap);
  await refreshDirectSimulation();
}

async function pollLiveSession() {
  try {
    const snap = await apiGet("/api/session");
    const prevTotal = state.snapshot ? state.snapshot.counts.TOTAL : -1;
    const prevCp = state.snapshot ? state.snapshot.checkpoint_seq : -1;
    updateAdbLiveIndicator(snap.adb);
    if (snap.counts.TOTAL !== prevTotal || snap.checkpoint_seq !== prevCp) {
      applySnapshot(snap);
      await refreshDirectSimulation();
    }
  } catch (_err) {
    // Tạm bỏ qua nếu server đang đóng
  }
}

function applySnapshot(snap) {
  state.snapshot = snap;
  document.getElementById("checkpointBadge").textContent = `Mốc test: #${snap.checkpoint_seq}`;
  document.getElementById("kpiPassCount").textContent = snap.counts.PASS || 0;
  document.getElementById("kpiFailCount").textContent = snap.counts.FAIL || 0;
  document.getElementById("kpiDupCount").textContent = snap.counts.DUPLICATE || 0;

  const sum = snap.coverage.summary;
  document.getElementById("kpiFunnelCov").textContent =
    `Quét ${sum.funnel_scan_passed}/17 • Action ${sum.funnel_action_passed}/17`;
  document.getElementById("kpiPropCov").textContent =
    `${sum.user_properties_passed}/${sum.user_properties_total}`;

  renderLogStream();
  renderUserProperties();
  renderCoverageMatrices();
  renderScenarioList();
}

function renderLogStream() {
  if (!state.snapshot) return;
  const container = document.getElementById("logStreamContainer");
  const records = state.snapshot.records || [];
  const cpSeq = state.snapshot.checkpoint_seq || 1;
  const q = state.logSearchQuery.trim().toLowerCase();

  const filtered = records.filter((rec) => {
    if (state.logStatusFilter === "V104" && !rec.is_v104_target) return false;
    if (
      ["PASS", "FAIL", "DUPLICATE"].includes(state.logStatusFilter) &&
      rec.status !== state.logStatusFilter
    ) {
      return false;
    }
    if (!q) return true;
    const hay = `${rec.name} ${rec.property_value || ""} ${JSON.stringify(rec.params || {})}`.toLowerCase();
    return hay.includes(q);
  });

  if (filtered.length === 0) {
    container.innerHTML = `
      <div class="empty-placeholder">
        <strong>Chưa có bản ghi Logcat nào khớp bộ lọc hiện tại.</strong>
        <p class="hint-text">
          Cắm điện thoại bấm <b>Bắt ADB Trực Tiếp</b>, bấm <b>Dán Logcat</b> từ Android Studio, hoặc bấm <b>Log Mẫu Demo</b> ở góc trên để xem thử ngay!
        </p>
      </div>
    `;
    return;
  }

  let dividerInserted = false;
  const htmlParts = [];

  for (const rec of filtered) {
    if (!dividerInserted && rec.seq_id >= cpSeq && cpSeq > 1) {
      htmlParts.push(
        `<div class="checkpoint-divider">▼ MỐC BẮT ĐẦU BƯỚC TEST HIỆN TẠI (#${escapeHtml(cpSeq)}) ▼</div>`
      );
      dividerInserted = true;
    }

    const typeBadge =
      rec.record_type === "user_property"
        ? `<span class="pill pill-checkpoint">USER PROP</span>`
        : rec.record_type === "screen"
        ? `<span class="pill pill-git">SCREEN</span>`
        : `<span class="pill pill-spec">EVENT</span>`;

    let bodyChips = "";
    if (rec.record_type === "user_property") {
      bodyChips = `<div class="param-kv-list"><span class="kv-chip"><b>${escapeHtml(rec.name)}</b> = ${escapeHtml(rec.property_value)}</span></div>`;
    } else if (rec.params && Object.keys(rec.params).length > 0) {
      bodyChips =
        `<div class="param-kv-list">` +
        Object.entries(rec.params)
          .map(([k, v]) => `<span class="kv-chip"><b>${escapeHtml(k)}</b> : ${escapeHtml(v)}</span>`)
          .join("") +
        `</div>`;
    }

    let issuesBox = "";
    if (rec.issues && rec.issues.length > 0) {
      const lines = rec.issues
        .map((iss) => `<div>• <b>[${escapeHtml(iss.field)}]</b> ${escapeHtml(iss.message)}</div>`)
        .join("");
      issuesBox = `<div class="issue-list">${lines}</div>`;
    }

    htmlParts.push(`
      <div class="log-card status-${escapeHtml(rec.status)}">
        <div class="log-top">
          <div class="log-title">
            <span class="seq-num">#${escapeHtml(rec.seq_id)}</span>
            ${rec.timestamp_text ? `<span class="seq-num">${escapeHtml(rec.timestamp_text)}</span>` : ""}
            ${typeBadge}
            <span class="log-name">${escapeHtml(rec.name)}</span>
          </div>
          <div>${statusTagHtml(rec.status)}</div>
        </div>
        ${bodyChips}
        ${issuesBox}
      </div>
    `);
  }

  container.innerHTML = htmlParts.join("");
  if (document.getElementById("autoScrollCheck").checked) {
    const rightBody = document.getElementById("rightTabStream");
    rightBody.scrollTop = rightBody.scrollHeight;
  }
}

function renderUserProperties() {
  if (!state.meta || !state.snapshot) return;
  const grid = document.getElementById("userPropsGrid");
  const specs = state.meta.user_properties_spec;
  const states = state.snapshot.user_properties;

  grid.innerHTML = Object.entries(specs)
    .map(([name, spec]) => {
      const st = states[name] || { current_value: null, previous_value: null, update_count: 0, duplicate_count: 0, status: "WAITING" };
      const cur = st.current_value !== null ? st.current_value : "Chưa nhận";
      const prevInfo =
        st.previous_value !== null ? `Trước đó: ${st.previous_value} • ` : "";
      return `
        <div class="prop-card">
          <div class="expected-header">
            <code>${escapeHtml(name)}</code>
            ${statusTagHtml(st.status)}
          </div>
          <div class="prop-val">${escapeHtml(cur)}</div>
          <div class="hint-text" style="margin:2px 0">
            ${escapeHtml(prevInfo)}Cập nhật: ${escapeHtml(st.update_count)} lần
            ${st.duplicate_count > 0 ? ` • <b style="color:#fbbf24">Trùng: ${escapeHtml(st.duplicate_count)}</b>` : ""}
          </div>
          <div class="hint-text" style="margin:4px 0 0; font-size:11.5px">
            Hợp lệ: ${spec.allowed_values.map((v) => `<code>${escapeHtml(v)}</code>`).join(" ")}
          </div>
        </div>
      `;
    })
    .join("");
}

function renderCoverageMatrices() {
  if (!state.snapshot) return;
  const cov = state.snapshot.coverage;

  // 1. Bảng 17 tính năng Feature Funnel + 3 sự kiện MO bổ sung
  const funnelRows = Object.entries(cov.funnel_features)
    .map(([fn, info]) => {
      const badge = info.is_newly_added
        ? `<span class="tag tag-new">Mới + Dual</span>`
        : info.is_dual_emission
        ? `<span class="tag tag-dual">Dual</span>`
        : `<span class="tag tag-wait">Chuẩn</span>`;
      const scanCell = info.scan_passed ? statusTagHtml("PASS") : `<span class="hint-text">Chưa</span>`;
      const scanParamCell = info.scan_param_passed ? statusTagHtml("PASS") : `<span class="hint-text">Chưa</span>`;
      const actCell = info.action_passed ? statusTagHtml("PASS") : `<span class="hint-text">Chưa</span>`;
      const cleanParamCell = !info.supports_clean
        ? `<span style="color:#475569">N/A</span>`
        : info.clean_param_passed
        ? statusTagHtml("PASS")
        : `<span class="hint-text">Chưa</span>`;
      const cmpParamCell = !info.supports_compress
        ? `<span style="color:#475569">N/A</span>`
        : info.compress_param_passed
        ? statusTagHtml("PASS")
        : `<span class="hint-text">Chưa</span>`;
      const acts = info.actions_seen.length ? info.actions_seen.map(escapeHtml).join(", ") : "—";
      const errCell =
        info.fail_or_dup_count > 0
          ? `<span class="tag tag-fail">${escapeHtml(info.fail_or_dup_count)} lỗi/trùng</span>`
          : "0";
      return `
        <tr class="clickable-row" data-jump-feature="${escapeHtml(fn)}">
          <td><code>${escapeHtml(fn)}</code><div class="hint-text" style="margin:2px 0 0">${escapeHtml(info.label)}</div></td>
          <td>${badge}</td>
          <td>${scanCell}</td>
          <td>${scanParamCell}</td>
          <td>${actCell}</td>
          <td>${cleanParamCell}</td>
          <td>${cmpParamCell}</td>
          <td>${acts}</td>
          <td>${errCell}</td>
        </tr>
      `;
    })
    .join("");

  document.getElementById("funnelMatrixWrap").innerHTML = `
    <table class="qa-table">
      <thead>
        <tr>
          <th>Tính năng (<code>feature_name</code>)</th>
          <th>Phân loại</th>
          <th><code>feature_scan_complete</code></th>
          <th><code>scan_result_param</code></th>
          <th><code>feature_action_complete</code></th>
          <th><code>clean_success_param</code></th>
          <th><code>compress_success_param</code></th>
          <th>Action đã đạt</th>
          <th>Lỗi / Trùng</th>
        </tr>
      </thead>
      <tbody>${funnelRows}</tbody>
    </table>
  `;

  document.querySelectorAll("[data-jump-feature]").forEach((row) => {
    row.addEventListener("click", () => {
      switchLeftTab("direct");
      const featSel = document.getElementById("simFeatureSelect");
      featSel.value = row.dataset.jumpFeature;
      featSel.dispatchEvent(new Event("change"));
      showToast(`Đã mở hướng dẫn test trực diện cho ${row.dataset.jumpFeature}.`);
    });
  });

  // 2. Bảng 7 nhóm Category Cleaner
  const allSteps = ["scan_start", "result_show", "preview_show", "action_success", "empty_show"];
  const catRows = Object.entries(cov.category_types)
    .map(([ct, info]) => {
      const cells = allSteps
        .map((st) => {
          if (!info.supported_steps.includes(st)) {
            return `<td style="color:#475569; text-align:center">N/A</td>`;
          }
          return `<td style="text-align:center">${
            info.steps_passed.includes(st) ? statusTagHtml("PASS") : "—"
          }</td>`;
        })
        .join("");
      return `
        <tr>
          <td><code>${escapeHtml(ct)}</code></td>
          ${cells}
        </tr>
      `;
    })
    .join("");

  document.getElementById("categoryMatrixWrap").innerHTML = `
    <table class="qa-table">
      <thead>
        <tr>
          <th><code>category_type</code></th>
          ${allSteps.map((s) => `<th><code>${escapeHtml(s)}</code></th>`).join("")}
        </tr>
      </thead>
      <tbody>${catRows}</tbody>
    </table>
  `;

  // 3. Bảng 5 luồng Quota Gate
  const quotaRows = Object.entries(cov.quota_features)
    .map(([qf, info]) => {
      const acts = info.actions_seen.length ? info.actions_seen.map(escapeHtml).join(", ") : "—";
      return `
        <tr>
          <td><code>${escapeHtml(qf)}</code></td>
          <td>${info.limit_reached ? statusTagHtml("PASS") : "—"}</td>
          <td>${acts}</td>
        </tr>
      `;
    })
    .join("");

  document.getElementById("quotaMatrixWrap").innerHTML = `
    <table class="qa-table">
      <thead>
        <tr>
          <th><code>feature</code></th>
          <th><code>quota_limit_reached</code></th>
          <th>Các lựa chọn <code>quota_dialog_action</code> đã test</th>
        </tr>
      </thead>
      <tbody>${quotaRows}</tbody>
    </table>
  `;
}

function renderSpecReference() {
  if (!state.meta) return;
  const container = document.getElementById("specReferenceContainer");

  const eventsHtml = Object.entries(state.meta.events_spec)
    .map(([ename, espec]) => {
      const paramsRows = Object.entries(espec.params)
        .map(([pname, prule]) => {
          const allowed = prule.allowed_values
            ? prule.allowed_values.map((v) => `<code>${escapeHtml(v)}</code>`).join(" ")
            : `>= ${escapeHtml(prule.min ?? 0)}`;
          return `<tr><td><code>${escapeHtml(pname)}</code></td><td>${escapeHtml(prule.type)}</td><td>${allowed}</td></tr>`;
        })
        .join("");
      const rulesList = (espec.rules || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("");
      return `
        <div class="panel-box">
          <div class="expected-header">
            <code>${escapeHtml(ename)}</code>
            <span class="pill pill-spec">${escapeHtml(espec.category)}</span>
          </div>
          <p class="hint-text"><strong>Thời điểm bắn:</strong> ${escapeHtml(espec.trigger)}</p>
          <table class="qa-table" style="margin-bottom:8px">
            <thead><tr><th>Tham số</th><th>Kiểu</th><th>Giá trị hợp lệ</th></tr></thead>
            <tbody>${paramsRows}</tbody>
          </table>
          <ul class="step-list" style="margin-bottom:0">${rulesList}</ul>
        </div>
      `;
    })
    .join("");

  const propsHtml = Object.entries(state.meta.user_properties_spec)
    .map(
      ([pname, pspec]) => `
      <tr>
        <td><code>${escapeHtml(pname)}</code></td>
        <td>${pspec.allowed_values.map((v) => `<code>${escapeHtml(v)}</code>`).join(" ")}</td>
        <td>${escapeHtml(pspec.formula_note)}</td>
      </tr>
    `
    )
    .join("");

  container.innerHTML = `
    <div class="section-block">
      <h3>8 Analytics Events Chuẩn Ver 1.0.4 + MO Bổ Sung</h3>
      ${eventsHtml}
    </div>
    <div class="section-block">
      <h3>7 User Properties Chuẩn Ver 1.0.4</h3>
      <table class="qa-table">
        <thead><tr><th>User Property</th><th>Tập giá trị String</th><th>Quy tắc tính &amp; cộng dồn</th></tr></thead>
        <tbody>${propsHtml}</tbody>
      </table>
    </div>
  `;
}

async function runCalculator() {
  const payload = {
    total_gb: parseFloat(document.getElementById("calcTotalGb").value || "0"),
    free_gb: parseFloat(document.getElementById("calcFreeGb").value || "0"),
    previous_cleaned_mb: parseFloat(document.getElementById("calcPrevMb").value || "0"),
    action_source: document.getElementById("calcActionSource").value,
    delta_mb: parseFloat(document.getElementById("calcDeltaMb").value || "0"),
  };
  const res = await apiPost("/api/calculator", payload);
  document.getElementById("calcResultBox").innerHTML = `
    <div class="prop-card">
      <div class="hint-text">storage_free_bucket</div>
      <div class="prop-val">${escapeHtml(res.storage_free_bucket)}</div>
    </div>
    <div class="prop-card">
      <div class="hint-text">storage_used_pct</div>
      <div class="prop-val">${escapeHtml(res.storage_used_pct)}</div>
    </div>
    <div class="prop-card">
      <div class="hint-text">space_saved_mb (trên Event)</div>
      <div class="prop-val">${escapeHtml(res.reported_space_saved_mb)}</div>
      <div class="hint-text">Cộng vào bucket: +${escapeHtml(res.counted_delta_mb)} MB</div>
    </div>
    <div class="prop-card">
      <div class="hint-text">total_cleaned_mb_bucket mới</div>
      <div class="prop-val">${escapeHtml(res.total_cleaned_mb_bucket)}</div>
      <div class="hint-text">Tổng tích lũy: ${escapeHtml(res.new_total_cleaned_mb)} MB (${res.bucket_changed ? "Đổi mốc -> Bắn setUserProperty" : "Giữ nguyên mốc"})</div>
    </div>
  `;
}

async function markCheckpointAction() {
  const res = await apiPost("/api/session/checkpoint", {});
  applySnapshot(res.snapshot);
  await refreshDirectSimulation();
  showToast(`Đã đặt mốc kiểm thử mới tại dòng #${res.checkpoint_seq}. Hãy thao tác trên điện thoại!`);
}

function switchLeftTab(tabName) {
  state.activeLeftTab = tabName;
  document.querySelectorAll(".seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.leftTab === tabName);
  });
  document.getElementById("leftTabDirect").classList.toggle("hidden", tabName !== "direct");
  document.getElementById("leftTabScenarios").classList.toggle("hidden", tabName !== "scenarios");
}

function switchRightTab(tabName) {
  state.activeRightTab = tabName;
  document.querySelectorAll(".rtab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.rightTab === tabName);
  });
  document.getElementById("rightTabStream").classList.toggle("hidden", tabName !== "stream");
  document.getElementById("rightTabProps").classList.toggle("hidden", tabName !== "props");
  document.getElementById("rightTabMatrix").classList.toggle("hidden", tabName !== "matrix");
  document.getElementById("rightTabSpec").classList.toggle("hidden", tabName !== "spec");
}

function bindGlobalEvents() {
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchLeftTab(btn.dataset.leftTab));
  });
  document.querySelectorAll(".rtab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchRightTab(btn.dataset.rightTab));
  });

  document.getElementById("btnMarkCheckpointDirect").addEventListener("click", safeAction(markCheckpointAction));

  document.getElementById("btnRefreshDevices").addEventListener(
    "click",
    safeAction(async () => {
      const info = await apiGet("/api/adb/devices");
      renderAdbDevices(info);
      showToast(info.message || "Đã làm mới danh sách thiết bị ADB.");
    })
  );

  document.getElementById("btnToggleAdb").addEventListener(
    "click",
    safeAction(async () => {
      if (state.adbStreaming) {
        const res = await apiPost("/api/adb/stop", {});
        updateAdbLiveIndicator(res);
        showToast(res.message);
      } else {
        const serial = document.getElementById("adbDeviceSelect").value;
        const res = await apiPost("/api/adb/start", { serial });
        updateAdbLiveIndicator(res);
        showToast(res.message);
      }
    })
  );

  document.getElementById("btnClearAdb").addEventListener(
    "click",
    safeAction(async () => {
      const serial = document.getElementById("adbDeviceSelect").value;
      const res = await apiPost("/api/adb/clear", { serial });
      showToast(res.message);
    })
  );

  document.getElementById("btnLoadDemo").addEventListener(
    "click",
    safeAction(async () => {
      const res = await apiPost("/api/logs/paste", { use_demo: true });
      applySnapshot(res.snapshot);
      await refreshDirectSimulation();
      showToast(`Đã nạp ${res.ingested_count} dòng Log mẫu Demo (có cả PASS, BẮN TRÙNG và SAI SPEC).`);
    })
  );

  document.getElementById("btnResetSession").addEventListener(
    "click",
    safeAction(async () => {
      const res = await apiPost("/api/logs/reset", { keep_verdicts: true });
      applySnapshot(res.snapshot);
      await refreshDirectSimulation();
      showToast("Đã xóa sạch danh sách Log của phiên hiện tại.");
    })
  );

  // Modal Dán Logcat
  const modal = document.getElementById("pasteModal");
  document.getElementById("btnOpenPaste").addEventListener("click", () => {
    modal.classList.remove("hidden");
    document.getElementById("pasteTextarea").focus();
  });
  document.getElementById("btnClosePaste").addEventListener("click", () => modal.classList.add("hidden"));
  document.getElementById("btnClearTextarea").addEventListener("click", () => {
    document.getElementById("pasteTextarea").value = "";
  });
  document.getElementById("btnSubmitPaste").addEventListener(
    "click",
    safeAction(async () => {
      const text = document.getElementById("pasteTextarea").value;
      if (!text.trim()) {
        showToast("Vui lòng dán ít nhất 1 dòng Logcat có chứa TESTERCHECKTRACKING.");
        return;
      }
      if (document.getElementById("pasteMarkCheckpointCheck").checked) {
        await apiPost("/api/session/checkpoint", {});
      }
      const res = await apiPost("/api/logs/paste", { text });
      modal.classList.add("hidden");
      applySnapshot(res.snapshot);
      await refreshDirectSimulation();
      showToast(`Đã phân tích ${res.ingested_count} bản ghi tracking từ đoạn Logcat vừa dán.`);
    })
  );

  // Lọc luồng log
  document.getElementById("logSearchInput").addEventListener("input", (e) => {
    state.logSearchQuery = e.target.value;
    renderLogStream();
  });
  document.querySelectorAll("#logStatusFilters .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.logStatusFilter = chip.dataset.filter;
      document.querySelectorAll("#logStatusFilters .chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      renderLogStream();
    });
  });

  // Máy tính nhẩm
  document.getElementById("btnRunCalc").addEventListener("click", safeAction(runCalculator));
}

window.addEventListener("DOMContentLoaded", () => {
  bindGlobalEvents();
  loadInitialMeta().catch((err) => {
    showToast(`Không thể tải dữ liệu khởi tạo: ${err.message}`);
  });
});
