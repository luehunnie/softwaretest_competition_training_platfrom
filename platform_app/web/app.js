(function () {
  "use strict";

  const R = window.STTP_RENDER;
  const VIEWS = ["setup", "exam", "score", "review"];
  const EXPECTED_DELIVERABLES = ["A2", "A3", "A4", "A5", "A7", "A9", "A11", "A13"];
  const CHECK_CATEGORIES = {
    chrome: "功能 / 自动化",
    jdk: "单元测试",
    python: "自动化脚本",
    selenium: "自动化脚本",
    ddt: "自动化脚本",
    pycharm: "Python 开发",
    eclipse: "Java 开发",
    jmeter: "性能测试",
    junit: "单元测试库",
    postman: "接口测试",
    docker: "运行 ERP",
    windows_erp: "运行 ERP",
    grading: "自动判分依赖",
    function_healthz: "功能 / 自动化 / 接口",
    function_status: "功能 / 自动化 / 接口",
    performance_healthz: "仅性能压测",
    performance_status: "仅性能压测",
  };

  const state = {
    currentView: "setup",
    envStatus: null,
    session: null,
    rounds: [],
    selectedRoundId: null,
    selectedRoundDetail: null,
    selectedSubmissionPath: null,
    selectedReferencePath: null,
    timerAnchor: { remainingSeconds: 14400, syncedAtMs: Date.now() },
    wasActiveSession: false,
    hostInputsInitialized: false,
    setupPollTimer: null,
    sessionSyncTimer: null,
    compareSeq: 0,
    settlingTimeout: false,
    resetting: false,
  };

  function $(id) {
    return document.getElementById(id);
  }

  function showToast(msg) {
    const t = $("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.add("is-show");
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.remove("is-show"), 2600);
  }

  async function apiRequest(path, options) {
    const opts = options || {};
    const fetchOpts = {
      method: opts.method || "GET",
      headers: {},
      cache: "no-store",
    };
    if (opts.body !== undefined) {
      fetchOpts.headers["Content-Type"] = "application/json";
      fetchOpts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(path, fetchOpts);
    const contentType = resp.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await resp.json() : await resp.text();
    if (!resp.ok) {
      const msg = data && typeof data === "object" && data.error
        ? data.error
        : `请求失败（HTTP ${resp.status}）`;
      const err = new Error(msg);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  function copyText(text) {
    if (!text) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        () => showToast(`已复制：${text}`),
        () => fallbackCopy(text)
      );
    } else {
      fallbackCopy(text);
    }
  }

  function fallbackCopy(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try { document.execCommand("copy"); } catch (e) {}
    document.body.removeChild(area);
    showToast(`已复制：${text}`);
  }

  function formatClock(sec) {
    const clamped = Math.max(0, Math.floor(Number(sec) || 0));
    const h = String(Math.floor(clamped / 3600)).padStart(2, "0");
    const m = String(Math.floor((clamped % 3600) / 60)).padStart(2, "0");
    const s = String(clamped % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function currentRemainingSeconds() {
    if (!state.session) return 14400;
    if (state.session.state !== "running") {
      return Math.max(0, Number(state.session.remaining_seconds) || 0);
    }
    const elapsed = Math.floor((Date.now() - state.timerAnchor.syncedAtMs) / 1000);
    return Math.max(0, state.timerAnchor.remainingSeconds - elapsed);
  }

  function roundNumberFor(roundId) {
    const idx = state.rounds.findIndex((r) => r.round_id === roundId);
    if (idx < 0) return state.rounds.length + 1;
    return state.rounds.length - idx;
  }

  function isSessionActive() {
    return Boolean(state.session && (state.session.state === "running" || state.session.state === "paused"));
  }

  function applyTheme(theme, persist) {
    const isDark = theme === "dark";
    const root = document.documentElement;
    root.classList.add("theme-switching");
    root.setAttribute("data-theme", isDark ? "dark" : "light");
    $("app-favicon").href = `/assets/brand/platform-logo-${isDark ? "dark" : "light"}.svg`;
    void root.offsetHeight;
    root.classList.remove("theme-switching");
    const btn = $("btn-theme-toggle");
    if (btn) btn.title = isDark ? "切换浅色模式" : "切换深色模式";
    if (persist) {
      try { localStorage.setItem("sttp_theme", isDark ? "dark" : "light"); } catch (e) {}
    }
  }

  function switchView(view, updateHash, comparePath) {
    const next = VIEWS.includes(view) ? view : "setup";
    state.currentView = next;
    document.querySelectorAll(".view-panel").forEach((el) => {
      el.classList.toggle("is-active", el.dataset.view === next);
    });
    document.querySelectorAll("[data-nav-view]").forEach((btn) => {
      const current = btn.dataset.navView === next;
      btn.classList.toggle("is-active", current);
      if (current) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });
    if (updateHash) {
      history.replaceState(null, "", `#${next}`);
      document.querySelector("main").focus({ preventScroll: true });
      window.scrollTo(0, 0);
    }
    if (next === "exam") refreshSession().catch((err) => showToast(err.message));
    if ((next === "score" || next === "review") && state.rounds.length && !state.selectedRoundDetail) {
      selectRound(state.rounds[0].round_id).catch((err) => showToast(err.message));
    } else if (next === "review" && (comparePath || !state.selectedReferencePath)) {
      loadComparison(comparePath || state.selectedSubmissionPath, null);
    }
    renderTopbar();
  }

  function renderTopbar() {
    const status = $("topbar-status");
    if (isSessionActive() && state.currentView !== "exam") {
      const label = state.session.state === "paused" ? "已暂停" : "剩余";
      status.textContent = `${label} ${formatClock(currentRemainingSeconds())}`;
    } else {
      status.innerHTML = R.icon("screen") + "本地训练";
    }
  }

  function renderSetupView() {
    const env = state.envStatus;
    const sess = state.session;
    const instances = sess.environment_manifest.instances;
    if (!state.hostInputsInitialized) {
      $("input-func-host").value = instances.function.ip;
      $("input-perf-host").value = instances.performance.ip;
      $("opt-func-port").textContent = instances.function.port;
      $("opt-perf-port").textContent = instances.performance.port;
      state.hostInputsInitialized = true;
    }
    const active = isSessionActive();
    const ready = env.ready_to_start && !active;
    const running = env.setup_running;
    const version = env.prepared_version;
    const checks = env.checks;
    const failed = checks.filter((item) => !item.ok);
    const config = $("btn-config-env");
    const start = $("btn-start-exam");
    config.hidden = ready || active;
    config.disabled = running || active;
    start.hidden = start.disabled = !ready;
    $("btn-back-to-exam").hidden = !active;
    $("btn-view-log").hidden = !env.last_error;
    $("setup-hint").parentElement.hidden = Boolean(env.last_error);
    $("btn-reconfigure").hidden = !ready;
    $("setup-fields").disabled = running || active;
    $("btn-refresh-env").disabled = running;
    $("setup-round").textContent = `第 ${state.rounds.length + 1} 轮训练`;
    $("setup-version-code").hidden = !active && !ready;
    $("setup-version-code").textContent = active ? sess.erp_version : version?.version_id || "";
    const title = $("setup-title");
    const note = $("readiness-note");
    const label = config.querySelector("span");
    $("setup-hint").textContent = active ? "剩余 " + formatClock(currentRemainingSeconds()) : "开考后计时 4 小时";
    if (active) {
      const paused = sess.state === "paused";
      title.textContent = paused ? "训练已暂停" : "训练正在进行";
      note.textContent = paused ? "剩余时间已保留。回到考场，点击「继续计时」就能接着做题。" : "倒计时仍在继续。回到考场查看试题、保存答卷或交卷。";
    } else if (running) {
      title.textContent = "正在准备训练环境";
      note.textContent = !checks.length ? "正在配置和检查训练工具。首次安装需要一些时间，请保持平台运行。"
        : !checks.some(isMachineCheck) ? "正在启动两台测试机并恢复初始数据。可展开配置日志查看进度。"
        : "正在检查测试机并准备试题和提交目录，准备好后就可以开考。";
      label.textContent = "配置中…";
    } else if (ready) {
      title.textContent = "准备就绪，可以开考了";
      note.textContent = `本轮试题为「${version.version_name}」。进入考场后，先打开试题目录阅读任务要求。`;
    } else if (env.last_error) {
      title.textContent = "配置遇到问题";
      if (checks.some(c => c.id === "windows_erp")) {
        note.textContent = env.last_error;
      } else if (env.last_error.includes("离线启动")) {
        note.textContent = "本机缺少离线镜像。请在高级设置中关闭离线配置后联网重试，或请老师提供镜像。";
      } else if (env.last_error.includes("Docker") || failed.some(c => c.id === "docker")) {
        note.textContent = "请确认已安装并启动 Docker，等它运行后再配置环境。";
      } else if (failed.some(c => !isMachineCheck(c))) {
        note.textContent = "请检查下方未通过的工具。在高级设置里取消「跳过工具安装」，联网后重试。";
      } else if (failed.some(isMachineCheck)) {
        note.textContent = "请检查两台测试机是否启动，在高级设置里核对 IP 后重试。";
      } else {
        note.textContent = "请查看配置日志的最后几行，按提示处理后重新配置。";
      }
      label.textContent = "重新配置环境";
    } else {
      title.textContent = state.rounds.length ? "准备下一轮训练" : "先配置训练环境";
      note.textContent = state.rounds.length || version
        ? "配置会重新抽题、恢复两台测试机并清空提交目录。已交卷的答卷仍可在复盘中查看。"
        : "平台会检查工具、启动两台测试机，并为你准备试题和提交目录。";
      label.textContent = "配置环境";
    }

    renderChecklist(env, failed, active || (version && sess.state !== "submitted"));
    const logs = env.setup_logs;
    $("env-log-badge").textContent = running ? "配置中" : env.last_error ? "配置失败" : logs.length ? `${logs.length} 条记录` : "尚未配置";
    const log = $("env-setup-logs");
    log.innerHTML = logs.length ? logs.map(line => {
      const cls = line === env.last_error ? "err-line" : line.includes("环境已就绪") ? "ok-line" : "";
      return `<div class="${cls}">${R.escapeHtml(line)}</div>`;
    }).join("") : "开始配置后，这里会显示详细进度。";
    if (running || env.last_error) log.scrollTop = log.scrollHeight;
  }

  function isMachineCheck(item) {
    return item.id.startsWith("function_") || item.id.startsWith("performance_");
  }

  function renderChecklist(env, failed, prepared) {
    const checks = env.checks;
    $("env-overall-badge").textContent = checks.length ? `${checks.length - failed.length} / ${checks.length} 项通过` : "检查中";
    const tools = checks.filter(c => !isMachineCheck(c));
    const groups = [
      ["tools", "训练工具", "浏览器、开发工具和自动判分组件", tools],
      ["screen", "功能测试机", "用于功能、自动化和接口测试", checks.filter(c => c.id.startsWith("function_"))],
      ["speed", "性能测试机", "只用于性能测试", checks.filter(c => c.id.startsWith("performance_"))],
      ["folder", "试题与提交目录", "本轮试题、提交模板和答卷保存位置", null],
    ];
    $("setup-checklist").innerHTML = groups.map(([icon, name, desc, items]) => {
      let status = prepared ? "已就绪" : "待准备";
      let tone = prepared ? "ok" : "muted";
      if (items && items.length) {
        const problems = items.filter(c => !c.ok);
        if (!problems.length) {
          status = "检查通过";
          tone = "ok";
        } else {
          status = `${problems.length} 项未通过`;
          tone = "warn";
          desc = icon === "tools" ? `${problems.map(c => c.name).join("、")}。${problems.some(c => c.id === "docker") ? "请先启动 Docker。" : "请配置环境或安装缺少的工具。"}`
            : "配置环境可启动测试机。若仍失败，请核对高级设置中的 IP。";
        }
      } else if (env.setup_running) {
        status = items === tools || (tools.length && items) || checks.some(isMachineCheck) ? "准备中" : "等待中";
      }
      const mark = tone === "ok" ? "check" : tone === "warn" ? "warn" : "clock";
      return `<div class="check-row">
        <span class="tile">${R.icon(icon)}</span>
        <div><strong>${name}</strong><p>${R.escapeHtml(desc)}</p></div>
        <span class="status status-${tone}">${R.icon(mark)}${status}</span>
      </div>`;
    }).join("");

    const rows = [...failed, ...checks.filter(c => c.ok)];
    $("env-checks-tbody").innerHTML = rows.map(c => `
      <tr>
        <td><strong>${R.escapeHtml(c.name)}</strong></td>
        <td>${R.escapeHtml(CHECK_CATEGORIES[c.id] || "环境检查")}</td>
        <td class="mono">${R.escapeHtml(c.detail)}</td>
        <td><span class="badge ${c.ok ? "badge-ok" : "badge-warn"}">${c.ok ? "通过" : "未通过"}</span></td>
      </tr>`).join("");
    $("kv-materials-path").textContent = env.materials_dir || "待准备";
    $("kv-submission-path").textContent = env.submission_dir || "待准备";
  }

  function renderExamView() {
    const sess = state.session;
    const manifest = sess.environment_manifest;
    const { function: func, performance: perf } = manifest.instances;
    const env = state.envStatus;
    const submitted = sess.state === "submitted";
    const available = sess.erp_version && !env.setup_running && !submitted;
    $("exam-nodes-grid").innerHTML = [func, perf].map((node, index) => {
      const type = index ? "performance" : "function";
      const health = env.checks.find(c => c.id === type + "_healthz");
      const purpose = index ? "性能测试机仅用于性能测试，请勿在这里修改业务数据。" : "在这里完成功能测试、自动化测试和接口测试。";
      const url = R.escapeHtml(node.access_url);
      const link = available ? `<a href="${url}" target="_blank" rel="noopener">${url} ${R.icon("external")}</a>` : url;
      return `<div class="node">
        <h4>${R.icon(index ? "speed" : "screen")} ${R.escapeHtml(node.name)}
          ${health && !health.ok ? '<span class="badge badge-warn">连接未通过</span>' : ""}
        </h4>
        <p>${purpose}</p>
        <div class="mono">${link}</div>
      </div>`;
    }).join("");

    if (!$("exam-accounts-tbody").childElementCount) {
      $("exam-password-badge").textContent = `初始密码 ${manifest.accounts[0].password}`;
      $("exam-accounts-tbody").innerHTML = manifest.accounts.map(acc => `
        <tr>
          <td><strong>${R.escapeHtml(acc.username)}</strong></td>
          <td>${R.escapeHtml(acc.role)}</td>
          <td>${R.escapeHtml(acc.department)}</td>
          <td class="mono">${R.escapeHtml(acc.password)}</td>
          <td><button class="btn btn-text btn-sm" type="button" data-copy-text="${R.escapeHtml(acc.username)}">${R.icon("copy")} 复制账号</button></td>
        </tr>`).join("");
    }
    $("exam-reset-desc").textContent = available
      ? `仅在测试机异常时使用。重置会覆盖所选机器上的改动，恢复到 ${sess.erp_version} 初始数据。另一台机器和提交目录不受影响。`
      : "请先准备好本轮环境，再重置出现故障的机器。";
    $("exam-reset-steps").innerHTML = manifest.reset_instructions.map(s => `<li>${R.escapeHtml(s)}</li>`).join("")
      + [func, perf].map(node => `<li>${R.escapeHtml(node.name)}重置地址 <code>${R.escapeHtml(node.reset_url)}</code>，恢复后访问地址 <code>${R.escapeHtml(node.recovery_url)}</code></li>`).join("");
    $("btn-reset-func").disabled = $("btn-reset-perf").disabled = !available || state.resetting;

    renderExamClock();
    const matDir = available && sess.materials_dir;
    const subDir = available && sess.submission_dir;
    const hint = submitted ? "本轮已交卷，请到复盘页查看答卷" : "配置环境后可用";
    $("exam-materials-path").textContent = matDir || hint;
    $("exam-submission-path").textContent = subDir || hint;
    $("btn-copy-materials").disabled = $("btn-open-materials").disabled = !matDir;
    $("btn-copy-submission").disabled = $("btn-open-submission").disabled = !subDir;
    $("btn-refresh-submission-files").disabled = !subDir;
    $("exam-submission-count-badge").hidden = !subDir;
    $("exam-submission-files").hidden = !subDir;
    renderSubmissionFiles(sess.submission_files);
  }

  function renderSubmissionFiles(files) {
    $("exam-submission-count-badge").textContent = `${files.length} 个文件`;
    const listEl = $("exam-submission-files");
    if (files.length === 0) {
      listEl.innerHTML = `<div class="submission-files-empty">目录还是空的。保存答卷后，点击「刷新清单」核对。</div>`;
    } else {
      listEl.innerHTML = files.map((f) => `
        <div class="submission-file-row">
          <span class="sf-name" title="${R.escapeHtml(f.path)}">${R.fileIcon(f.path)} ${R.escapeHtml(f.path)}</span>
          <span class="sf-size">${R.escapeHtml(R.formatBytes(f.size))}</span>
        </div>`).join("");
    }
  }

  function renderCountdown() {
    const rem = currentRemainingSeconds();
    $("exam-countdown").textContent = formatClock(rem);
    $("timer-progress-fill").style.width = (rem / state.session.duration_seconds) * 100 + "%";
    if (state.currentView !== "exam") renderTopbar();
    if (state.currentView === "setup" && isSessionActive()) $("setup-hint").textContent = "剩余 " + formatClock(rem);
  }

  function renderExamClock() {
    const sess = state.session;
    renderCountdown();
    const pill = $("timer-state-pill");
    const roundLabel = $("timer-round-label");
    const toggleBtn = $("btn-toggle-timer");
    const submitBtn = $("btn-open-submit");
    const activeActions = $("timer-active-actions");
    const idleActions = $("timer-idle-actions");
    const toScoreBtn = $("btn-exam-to-score");

    if (sess.state === "running" || sess.state === "paused") {
      const paused = sess.state === "paused";
      roundLabel.textContent = `第 ${state.rounds.length + 1} 轮剩余时间 · ERP ${sess.erp_version || "--"}`;
      pill.textContent = paused ? "计时已暂停" : "计时运行中";
      pill.classList.toggle("is-paused", paused);
      toggleBtn.disabled = false;
      toggleBtn.textContent = paused ? "继续计时" : "暂停计时";
      submitBtn.disabled = false;
      activeActions.hidden = false;
      idleActions.hidden = true;
      $("timer-hint").textContent = paused ? "剩余时间已保留，点击「继续计时」恢复训练。" : "时间到会自动交卷。请及时把答卷保存到提交目录。";
    } else if (sess.state === "submitted") {
      roundLabel.textContent = `本轮训练已结束 · ERP ${sess.erp_version || "--"}`;
      pill.textContent = sess.submit_reason === "timeout" ? "到期已自动交卷" : "已手动交卷";
      pill.classList.remove("is-paused");
      activeActions.hidden = true;
      idleActions.hidden = false;
      toScoreBtn.hidden = false;
      $("timer-hint").textContent = "答卷已保存。可以查看成绩，或准备下一轮训练。";
    } else {
      roundLabel.textContent = sess.erp_version
        ? `待开考 · 已准备 ERP ${sess.erp_version}`
        : "待开考 · 请先配置环境";
      pill.textContent = "未开考";
      pill.classList.remove("is-paused");
      activeActions.hidden = true;
      idleActions.hidden = false;
      toScoreBtn.hidden = state.rounds.length === 0;
      $("timer-hint").textContent = "在「环境准备」页点击「开始考试」，启动 4 小时倒计时。";
    }
  }

  /* ==================== View 3: Score Report ==================== */
  function renderScoreView() {
    const detail = state.selectedRoundDetail;
    const emptyEl = $("score-empty-state");
    const mainEl = $("score-main-grid");
    if (!detail || !detail.grade) {
      emptyEl.hidden = false;
      mainEl.hidden = true;
      return;
    }
    emptyEl.hidden = true;
    mainEl.hidden = false;

    const grade = detail.grade;
    const roundNum = roundNumberFor(detail.round_id);
    const reasonLabel = detail.submit_reason === "timeout" ? "到期自动交卷" : "手动交卷";

    const missing = grade.missing_deliverables;
    const missBadge = $("score-missing-badge");
    missBadge.className = missing.length ? "badge badge-danger" : "badge badge-ok";
    missBadge.textContent = missing.length ? `缺交 ${missing.length} 项` : "材料齐全";
    // File parse errors banner
    const errors = grade.file_errors && typeof grade.file_errors === "object" ? Object.entries(grade.file_errors) : [];
    const errBox = $("score-file-errors");
    if (errors.length > 0) {
      errBox.hidden = false;
      errBox.innerHTML = `<strong>存在无法解析的提交文件：</strong>` + errors.map(([p, msg]) => `<span class="mono">${R.escapeHtml(p)}</span>（${R.escapeHtml(msg)}）`).join("；");
    } else {
      errBox.hidden = true;
    }


    $("score-sections-tbody").innerHTML = grade.sections.map(sec => {
      const loss = sec.max_score - sec.score;
      const deductions = grade.deduction_annotations.filter(a => a.section_code === sec.code);
      const status = sec.missing ? '<span class="badge badge-danger">缺交 · 0 分</span>'
        : loss > 0 ? `<span class="badge badge-warn">扣 ${R.formatScore(loss)} 分</span>`
        : '<span class="badge badge-ok">满分</span>';
      const reason = sec.missing ? "未收到对应材料，请核对文件名中的题号"
        : deductions.length ? deductions.map(a => a.criterion_name).join("、") : "查看各项得分";
      const path = sec.deliverables[0] || deductions.find(a => a.deliverable_paths.length)?.deliverable_paths[0];
      const details = sec.criteria.map(c => {
        const ann = deductions.find(a => a.criterion_id === c.id);
        return `<p><strong>${R.escapeHtml(c.name)} ${R.formatScore(c.score)} / ${R.formatScore(c.max_score)}</strong>
          ${ann ? R.escapeHtml(ann.reason) : ""}</p>`;
      }).join("");
      return `<tr class="${sec.score < sec.max_score ? "row-loss" : "row-full"}${sec.missing ? " row-missing" : ""}" data-section-code="${R.escapeHtml(sec.code)}">
        <td><strong>${R.escapeHtml(sec.title)}</strong><small>${R.escapeHtml(sec.section_group)}</small></td>
        <td><strong>${R.formatScore(sec.score)}</strong> / ${R.formatScore(sec.max_score)}</td>
        <td>${status}</td>
        <td><details><summary>${R.escapeHtml(reason)}</summary>${details}</details></td>
        <td>${path ? `<button class="btn btn-text btn-sm" type="button" data-compare="${R.escapeHtml(path)}">对照答卷 ${R.icon("arrow")}</button>` : "—"}</td>
      </tr>`;
    }).join("");
    $("no-deductions").hidden = grade.sections.some(sec => sec.score < sec.max_score);

    // Certificate card
    $("score-cert-meta").textContent = `第 ${roundNum} 轮 · ERP ${grade.version_id} ${grade.version_name} · ${R.formatDateTime(detail.submitted_at)} ${reasonLabel}`;
    $("score-total-num").textContent = R.formatScore(grade.total_score);
    const stamp = $("score-grade-stamp");
    stamp.textContent = grade.grade_tier;
    $("score-grade-tagline").textContent = grade.grade_tier_tagline || "";

    $("score-base-num").textContent = `${R.formatScore(grade.base_score)} / ${R.formatScore(grade.base_max_score)}`;
    $("score-extra-unit-label").textContent = `每确认一个参考答案外的独立缺陷，加 ${R.formatScore(grade.extra_bug_point)} 分。`;
    $("score-extra-num").textContent = R.formatScore(grade.extra_score);

    const deliverableSections = (grade.sections || []).filter((s) => s.code !== "PROF");
    const deliveredCount = deliverableSections.filter((s) => !s.missing).length;
    $("score-delivered-num").textContent = `${deliveredCount} / ${deliverableSections.length}`;

    document.querySelectorAll("#score-tier-ladder .tier-cell").forEach((cell) => {
      const hit = cell.dataset.tier === grade.grade_tier;
      cell.classList.toggle("is-current", hit);
    });

    // Extra defects list in View 3
    const extras = Array.isArray(grade.extra_defects) ? grade.extra_defects : [];
    const extraEl = $("score-extra-list");
    if (extras.length === 0) {
      extraEl.innerHTML = `<div class="empty-inline">本轮没有需要核验的额外缺陷。</div>`;
    } else {
      extraEl.innerHTML = extras.map((defect) => {
        const meta = R.extraStatusMeta(defect);
        const ev = Array.isArray(defect.evidence) && defect.evidence.length > 0
          ? `证据：<span class="mono">${R.escapeHtml(defect.evidence.join("、"))}</span>`
          : "";
        const note = defect.verification_note ? `<p>核验备注：${R.escapeHtml(defect.verification_note)}</p>` : "";
        return `
          <div class="extra-item ${meta.cardClass}" data-extra-id="${R.escapeHtml(defect.id)}">
            <div class="extra-item-top">
              <strong>${R.escapeHtml(defect.module ? `[${defect.module}] ` : "")}${R.escapeHtml(defect.title)}</strong>
              <span class="badge ${meta.badgeClass}">${meta.label}</span>
            </div>
            ${defect.actual ? `<p>现象：${R.escapeHtml(defect.actual)}</p>` : ""}
            ${ev ? `<p>${ev}</p>` : ""}
            ${note}
          </div>`;
      }).join("");
    }
  }

  /* ==================== View 4: History & Side-by-Side Review ==================== */
  function renderReviewTopPanels() {
    const emptyEl = $("review-empty-state");
    const mainEl = $("review-main-wrap");
    if (state.rounds.length === 0) {
      emptyEl.hidden = false;
      mainEl.hidden = true;
      return;
    }
    emptyEl.hidden = true;
    mainEl.hidden = false;

    // 1. History list (vertical fixed-height scroll)
    $("history-count-badge").textContent = `${state.rounds.length} 轮`;
    const histEl = $("history-list");
    histEl.innerHTML = state.rounds.map((r, idx) => {
      const num = state.rounds.length - idx;
      const isActive = r.round_id === state.selectedRoundId;
      return `
        <button class="history-row ${isActive ? "is-active" : ""}" type="button" aria-pressed="${isActive}" data-round-id="${R.escapeHtml(r.round_id)}">
          <span class="history-meta">
            <strong>第 ${num} 轮</strong>
            <span class="mono">${R.escapeHtml(r.erp_version)}</span>
            <span class="h-date">${R.escapeHtml(R.formatDateTime(r.submitted_at, true))}</span>
          </span>
          <span class="history-right">
            <span class="history-score">${R.formatScore(r.total_score)} 分</span>
          </span>
        </button>`;
    }).join("");

    const detail = state.selectedRoundDetail;
    if (!detail || !detail.grade) return;

    const grade = detail.grade;
    const roundNum = roundNumberFor(detail.round_id);
    $("compare-heading").textContent = `第 ${roundNum} 轮复盘`;
    $("review-round-summary").textContent = `ERP ${grade.version_id} ${grade.version_name} · ${R.formatDateTime(detail.submitted_at)}`;
    const entries = R.sortTreeEntries(Array.isArray(detail.submission_files) ? detail.submission_files : []);
    const fileEntries = entries.filter((e) => e.type === "file");
    $("tree-file-count").textContent = `${fileEntries.length} 文件`;

    const treeEl = $("review-file-tree");
    const treeItems = [];
    if (entries.length === 0) {
      treeItems.push(`<li class="empty-inline">本轮没有提交文件</li>`);
    } else {
      for (const entry of entries) {
        const pad = 9 + entry.depth * 14;
        if (entry.type === "directory") {
          treeItems.push(`<li><div class="tree-dir" style="padding-left:${pad}px;" title="${R.escapeHtml(entry.path)}">${R.icon('folder')} ${R.escapeHtml(entry.name)}/</div></li>`);
        } else {
          const ded = R.fileDeductionTotal(entry.path, grade);
          const sel = entry.path === state.selectedSubmissionPath ? "is-selected" : "";
          const badge = ded > 0
            ? `<span class="badge badge-danger">-${R.formatScore(ded)} 分</span>`
            : "";
          treeItems.push(`
            <li>
              <button class="tree-item ${sel}" style="padding-left:${pad}px;" type="button" data-sub-path="${R.escapeHtml(entry.path)}" title="${R.escapeHtml(entry.path)}">
                <span>${R.fileIcon(entry.path)} ${R.escapeHtml(entry.name)}</span>
                ${badge}
              </button>
            </li>`);
        }
      }
    }
    for (const sec of (grade.sections || [])) {
      if (sec.missing) {
        treeItems.push(`<li><div class="tree-item is-missing"><span>${R.icon('warn')} ${R.escapeHtml(sec.title)}</span><span class="badge badge-danger">缺交</span></div></li>`);
      }
    }
    treeEl.innerHTML = treeItems.join("");

    // 3. Extra defects review panel
    $("review-sync-score").textContent = R.formatScore(grade.total_score);
    $("review-sync-tier").textContent = grade.grade_tier;
    const extras = Array.isArray(grade.extra_defects) ? grade.extra_defects : [];
    const pendingCount = extras.filter((d) => d.status === "pending_review").length;
    const revBadge = $("review-extra-badge");
    if (extras.length === 0) {
      revBadge.className = "badge badge-muted";
      revBadge.textContent = "无待办";
    } else if (pendingCount > 0) {
      revBadge.className = "badge badge-warn";
      revBadge.textContent = `${pendingCount} 项待核验`;
    } else {
      revBadge.className = "badge badge-ok";
      revBadge.textContent = `${extras.length} 项已核验`;
    }

    const revExtraEl = $("review-extra-list");
    if (extras.length === 0) {
      revExtraEl.innerHTML = `<div class="empty-inline">本轮没有需要核验的额外缺陷。</div>`;
    } else {
      revExtraEl.innerHTML = extras.map((defect) => {
        const meta = R.extraStatusMeta(defect);
        const confirmBtn = defect.status !== "verified"
          ? `<button class="btn btn-teal btn-sm" type="button" data-verify-id="${R.escapeHtml(defect.id)}" data-verify-val="true">确认有效（+1 分）</button>`
          : "";
        const rejectBtn = defect.status !== "rejected"
          ? `<button class="btn btn-outline btn-sm" type="button" data-verify-id="${R.escapeHtml(defect.id)}" data-verify-val="false">驳回</button>`
          : "";
        return `
          <div class="extra-item ${meta.cardClass}" data-review-extra-id="${R.escapeHtml(defect.id)}">
            <div class="extra-item-top">
              <strong>${R.escapeHtml(defect.module ? `[${defect.module}] ` : "")}${R.escapeHtml(defect.title)}</strong>
              <span class="badge ${meta.badgeClass}">${meta.label}</span>
            </div>
            ${defect.steps ? `<p>步骤：${R.escapeHtml(defect.steps)}</p>` : ""}
            ${defect.actual ? `<p>实际：${R.escapeHtml(defect.actual)}</p>` : ""}
            <div class="extra-actions">${confirmBtn}${rejectBtn}</div>
          </div>`;
      }).join("");
    }

    const refSelect = $("ref-file-select");
    const refFiles = Array.isArray(detail.reference_files) ? detail.reference_files : [];
    refSelect.innerHTML = refFiles.map((f) => `<option value="${R.escapeHtml(f.path)}">${R.escapeHtml(f.path)}</option>`).join("");
    if (state.selectedReferencePath && refFiles.some((f) => f.path === state.selectedReferencePath)) {
      refSelect.value = state.selectedReferencePath;
    }

    // Rerun file dropdown (.py and .java only)
    const runnable = fileEntries.filter((f) => {
      const ext = R.fileExtension(f.path);
      return ext === ".py" || ext === ".java";
    });
    const rerunSelect = $("rerun-file-select");
    const rerunBtn = $("btn-rerun-tests");
    if (runnable.length === 0) {
      rerunSelect.innerHTML = `<option value="">没有可重跑的 Python 或 Java 文件</option>`;
      rerunSelect.disabled = true;
      rerunBtn.disabled = true;
    } else {
      const prev = rerunSelect.value;
      rerunSelect.innerHTML = runnable.map((f) => `<option value="${R.escapeHtml(f.path)}">${R.escapeHtml(f.path)}</option>`).join("");
      rerunSelect.disabled = false;
      rerunBtn.disabled = false;
      if (state.selectedSubmissionPath && runnable.some((f) => f.path === state.selectedSubmissionPath)) {
        rerunSelect.value = state.selectedSubmissionPath;
      } else if (prev && runnable.some((f) => f.path === prev)) {
        rerunSelect.value = prev;
      }
    }
  }

  async function loadComparison(submissionPath, referencePath) {
    const detail = state.selectedRoundDetail;
    if (!detail) return;

    const seq = ++state.compareSeq;
    const roundId = detail.round_id;
    const verId = detail.erp_version;
    const sScroll = $("pane-student-scroll");
    const rScroll = $("pane-ref-scroll");

    state.selectedSubmissionPath = submissionPath || null;
    state.selectedReferencePath = null;

    document.querySelectorAll("[data-sub-path]").forEach((el) => {
      const selected = el.dataset.subPath === state.selectedSubmissionPath;
      el.classList.toggle("is-selected", selected);
      el.setAttribute("aria-pressed", selected);
    });

    // Sync rerun selector if runnable
    const ext = R.fileExtension(submissionPath || "");
    if ((ext === ".py" || ext === ".java") && $("rerun-file-select")) {
      const sel = $("rerun-file-select");
      if (Array.from(sel.options).some((o) => o.value === submissionPath)) {
        sel.value = submissionPath;
      }
    }

    if (!submissionPath) {
      $("pane-student-title").textContent = "本轮答卷目录为空";
      sScroll.classList.remove("is-code");
      sScroll.innerHTML = `<div class="pane-empty">没有收到答卷文件。你仍可切换参考文件，查看本轮参考答案。</div>`;
      $("compare-mode-badge").textContent = "参考答案预览";
      $("compare-deduct-badge").className = "badge badge-muted";
      $("compare-deduct-badge").textContent = "无对应答卷文件";

      const refTarget = referencePath || (detail.reference_files && detail.reference_files[0] && detail.reference_files[0].path);
      if (refTarget) {
        await loadReferenceOnly(roundId, verId, refTarget, seq);
      }
      return;
    }

    sScroll.classList.remove("is-code");
    rScroll.classList.remove("is-code");
    sScroll.innerHTML = `<div class="pane-empty">正在加载答卷原件…</div>`;
    rScroll.innerHTML = `<div class="pane-empty">正在加载参考答案…</div>`;

    let url = `/api/rounds/${encodeURIComponent(roundId)}/compare?submission_path=${encodeURIComponent(submissionPath)}`;
    if (referencePath) {
      url += `&reference_path=${encodeURIComponent(referencePath)}`;
    }

    try {
      const data = await apiRequest(url);
      if (seq !== state.compareSeq) return;

      const sub = data.submission;
      const ref = data.reference;
      const sec = data.section_summary;

      state.selectedReferencePath = ref.path;
      if ($("ref-file-select")) {
        $("ref-file-select").value = ref.path;
      }

      const anns = Array.isArray(sub.annotations) ? sub.annotations : [];
      const totalDed = anns.reduce((sum, a) => sum + (Number(a.deducted_points) || 0), 0);

      $("compare-mode-badge").textContent = R.viewKindLabel(sub.view_kind, sub.path);
      const dedBadge = $("compare-deduct-badge");
      if (totalDed > 0) {
        dedBadge.className = "badge badge-danger";
        dedBadge.textContent = `扣分标注 · -${R.formatScore(totalDed)} 分（${anns.length} 项）`;
      } else {
        dedBadge.className = "badge badge-ok";
        dedBadge.textContent = "本文件无扣分";
      }

      $("pane-student-title").textContent = sub.path;
      $("pane-ref-title").textContent = ref.path;

      const subSubtitle = sec
        ? `选手答卷 · ${sec.title} · 得分 ${R.formatScore(sec.score)} / ${R.formatScore(sec.max_score)}`
        : `选手答卷 · ${sub.mime_type || ""}`;
      const refSubtitle = `ERP ${verId}（${detail.grade.version_name || ""}）标准参考答案`;

      const leftRendered = R.renderPaneContent(sub, { side: "submission", roundId, subtitle: subSubtitle });
      const rightRendered = R.renderPaneContent(ref, { side: "reference", roundId, subtitle: refSubtitle });

      sScroll.classList.toggle("is-code", leftRendered.isCode);
      rScroll.classList.toggle("is-code", rightRendered.isCode);
      sScroll.innerHTML = leftRendered.html;
      rScroll.innerHTML = rightRendered.html;
      sScroll.scrollTop = 0;
      rScroll.scrollTop = 0;
    } catch (err) {
      if (seq !== state.compareSeq) return;
      $("pane-student-title").textContent = `${submissionPath}（预览失败）`;
      sScroll.classList.remove("is-code");
      sScroll.innerHTML = `
        <div class="doc-sheet">
          <div class="doc-deduct-block">
            <div class="deduct-callout">
              <span class="deduct-pts">预览失败</span>
              <div>${R.escapeHtml(err.message)}</div>
            </div>
          </div>
          <p class="doc-p">该文件可能已损坏或属于不可直接预览的格式；右侧仍可对照本轮参考答案。</p>
        </div>`;

      const fallbackRef = referencePath || (detail.reference_files && detail.reference_files[0] && detail.reference_files[0].path);
      if (fallbackRef) {
        await loadReferenceOnly(roundId, verId, fallbackRef, seq);
      }
    }
  }

  async function loadReferenceOnly(roundId, verId, refPath, seq) {
    const rScroll = $("pane-ref-scroll");
    try {
      const ref = await apiRequest(`/api/rounds/${encodeURIComponent(roundId)}/reference-file?path=${encodeURIComponent(refPath)}`);
      if (seq !== state.compareSeq) return;
      state.selectedReferencePath = ref.path;
      if ($("ref-file-select")) $("ref-file-select").value = ref.path;
      $("pane-ref-title").textContent = ref.path;
      const subtitle = state.selectedSubmissionPath
        ? `ERP ${verId}（${state.selectedRoundDetail.grade.version_name || ""}）标准参考答案`
        : `ERP ${verId} 参考答案`;
      const rendered = R.renderPaneContent(ref, { side: "reference", roundId, subtitle });
      rScroll.classList.toggle("is-code", rendered.isCode);
      rScroll.innerHTML = rendered.html;
      rScroll.scrollTop = 0;
    } catch (err) {
      if (seq !== state.compareSeq) return;
      rScroll.innerHTML = `<div class="pane-empty">${R.escapeHtml(err.message)}</div>`;
    }
  }

  /* ==================== Data Fetchers & Actions ==================== */
  async function refreshEnvironment() {
    state.envStatus = await apiRequest("/api/environment/status");
    renderSetupView();
    renderTopbar();
    if (state.envStatus.setup_running) {
      startSetupPolling();
    } else {
      stopSetupPolling();
    }
    return state.envStatus;
  }

  function startSetupPolling() {
    if (state.setupPollTimer) return;
    state.setupPollTimer = setInterval(async () => {
      try {
        const status = await apiRequest("/api/environment/status");
        state.envStatus = status;
        renderSetupView();
        renderTopbar();
        if (!status.setup_running) {
          stopSetupPolling();
          await refreshSession();
          if (status.last_error) {
            showToast("环境配置未完成，请查看配置日志");
          } else if (status.ready_to_start && status.prepared_version) {
            showToast(`环境配置完成，已复位双机至 ERP ${status.prepared_version.version_id}`);
          }
        }
      } catch (e) {
        stopSetupPolling();
        $("btn-refresh-env").disabled = false;
        $("readiness-note").textContent = `无法获取进度，请重新检查。${e.message}`;
      }
    }, 350);
  }

  function stopSetupPolling() {
    if (state.setupPollTimer) {
      clearInterval(state.setupPollTimer);
      state.setupPollTimer = null;
    }
  }

  async function refreshSession(fromTimeoutCheck) {
    const prevActive = state.wasActiveSession;
    const previousState = state.session?.state;
    const prevRoundId = state.session ? state.session.round_id : null;
    const includeFiles = !fromTimeoutCheck && state.currentView === "exam" && !document.hidden;
    const sess = await apiRequest(includeFiles ? "/api/session/current" : "/api/session/current?files=0");
    const previousFiles = state.session?.submission_files;
    if (!includeFiles && prevActive && prevRoundId === sess.round_id) sess.submission_files = previousFiles;
    state.session = sess;
    state.timerAnchor = {
      remainingSeconds: Math.max(0, Number(sess.remaining_seconds) || 0),
      syncedAtMs: Date.now(),
    };
    const nowActive = sess.state === "running" || sess.state === "paused";
    state.wasActiveSession = nowActive;

    if (nowActive && previousState === sess.state && prevRoundId === sess.round_id) {
      renderCountdown();
      const files = sess.submission_files;
      if (includeFiles && (files.length !== previousFiles.length ||
          files.some((file, i) => file.path !== previousFiles[i].path || file.size !== previousFiles[i].size))) {
        renderSubmissionFiles(files);
      }
    } else {
      renderExamView();
      renderSetupView();
      renderTopbar();
    }

    if (prevActive && !nowActive && sess.state === "submitted") {
      $("submit-modal").close();
      $("reset-modal").close();
      await refreshRounds(sess.round_id || prevRoundId);
      await refreshEnvironment().catch(() => {});
      switchView("score", true);
      showToast(sess.submit_reason === "timeout"
        ? "倒计时归零，平台已自动交卷并完成判分"
        : "本轮答卷已归档并完成自动判分");
    } else if (fromTimeoutCheck && sess.state === "running" && sess.remaining_seconds <= 1) {
      setTimeout(() => {
        state.settlingTimeout = false;
        refreshSession(true).catch(() => {});
      }, 600);
    } else {
      state.settlingTimeout = false;
    }
    return sess;
  }

  async function refreshRounds(preferredRoundId) {
    const data = await apiRequest("/api/rounds");
    state.rounds = Array.isArray(data.rounds) ? data.rounds : [];
    renderTopbar();

    if (state.rounds.length === 0) {
      state.selectedRoundId = null;
      state.selectedRoundDetail = null;
      renderScoreView();
      renderReviewTopPanels();
      return;
    }

    const targetId = preferredRoundId && state.rounds.some((r) => r.round_id === preferredRoundId)
      ? preferredRoundId
      : (state.selectedRoundId && state.rounds.some((r) => r.round_id === state.selectedRoundId)
        ? state.selectedRoundId
        : state.rounds[0].round_id);

    await selectRound(targetId);
  }

  function pickDefaultSubmissionFile(detail) {
    const files = (detail.submission_files || []).filter((e) => e.type === "file");
    if (files.length === 0) return null;
    const grade = detail.grade;
    // Prefer a document/spreadsheet/code file with deductions, else first deliverable doc, else first file.
    const annotated = files.find((f) => R.fileDeductionTotal(f.path, grade) > 0);
    if (annotated) return annotated.path;
    const docFirst = files.find((f) => [".doc", ".docx", ".md", ".xls", ".xlsx", ".csv"].includes(R.fileExtension(f.path)));
    return (docFirst || files[0]).path;
  }

  async function selectRound(roundId) {
    const detail = await apiRequest(`/api/rounds/${encodeURIComponent(roundId)}`);
    state.selectedRoundId = detail.round_id;
    state.selectedRoundDetail = detail;
    state.selectedSubmissionPath = pickDefaultSubmissionFile(detail);
    state.selectedReferencePath = null;

    $("rerun-meta").hidden = true;
    $("rerun-console").textContent = "重跑后，这里会显示程序输出。";
    $("only-deductions").checked = false;

    renderScoreView();
    renderReviewTopPanels();
    renderTopbar();
    if (state.currentView === "review") await loadComparison(state.selectedSubmissionPath, null);
  }

  async function handleSetupEnv() {
    const payload = {
      offline: Boolean($("input-offline").checked),
      skip_tool_install: Boolean($("input-skip-tools").checked),
    };
    const funcHost = $("input-func-host").value.trim();
    const perfHost = $("input-perf-host").value.trim();
    if (funcHost) payload.function_host = funcHost;
    if (perfHost) payload.performance_host = perfHost;

    $("btn-reconfigure").disabled = $("btn-config-env").disabled = true;
    try {
      state.envStatus = await apiRequest("/api/environment/setup", { method: "POST", body: payload });
      renderSetupView();
      renderTopbar();
      $("exam-reset-result").hidden = true;
      startSetupPolling();
    } catch (err) {
      renderSetupView();
      const message = err.message.replace("字段 function_host", "功能测试机 IP").replace("字段 performance_host", "性能测试机 IP");
      $("readiness-note").textContent = message;
      showToast(message);
    } finally {
      $("btn-reconfigure").disabled = false;
    }
  }

  async function handleStartExam() {
    $("btn-start-exam").disabled = true;
    try {
      const sess = await apiRequest("/api/session/start", { method: "POST", body: {} });
      state.session = sess;
      state.timerAnchor = {
        remainingSeconds: Math.max(0, Number(sess.remaining_seconds) || 14400),
        syncedAtMs: Date.now(),
      };
      state.wasActiveSession = true;
      await refreshEnvironment().catch(() => {});
      renderExamView();
      renderSetupView();
      renderTopbar();
      switchView("exam", true);
      showToast(`第 ${state.rounds.length + 1} 轮训练已开考（ERP ${sess.erp_version}），4 小时倒计时启动`);
    } catch (err) {
      showToast(err.message);
      await refreshEnvironment().catch(() => {});
    }
  }

  async function handleToggleTimer() {
    if (!isSessionActive()) return;
    const isPaused = state.session.state === "paused";
    const endpoint = isPaused ? "/api/session/resume" : "/api/session/pause";
    $("btn-toggle-timer").disabled = true;
    try {
      const sess = await apiRequest(endpoint, { method: "POST", body: {} });
      state.session = sess;
      state.timerAnchor = {
        remainingSeconds: Math.max(0, Number(sess.remaining_seconds) || 0),
        syncedAtMs: Date.now(),
      };
      renderExamClock();
      renderSubmissionFiles(sess.submission_files);
      renderSetupView();
      renderTopbar();
      showToast(sess.state === "paused" ? "计时已暂停，剩余时间已锁定" : "计时已恢复");
    } catch (err) {
      showToast(err.message);
      await refreshSession().catch(() => {});
    } finally {
      $("btn-toggle-timer").disabled = false;
    }
  }

  async function handleResetErp(target) {
    const label = target === "function" ? "功能测试机" : "性能测试机";
    state.resetting = true;
    const box = $("exam-reset-result");
    $("btn-reset-func").disabled = true;
    $("btn-reset-perf").disabled = true;
    box.hidden = false;
    box.className = "reset-result-box";
    box.textContent = `正在重置${label}，请稍候…`;
    try {
      const res = await apiRequest("/api/environment/reset-erp", { method: "POST", body: { target } });
      const inst = res.instances && res.instances[target];
      box.className = res.ok ? "reset-result-box" : "reset-result-box is-error";
      box.innerHTML = inst
        ? `<strong>${R.escapeHtml(inst.name)}（ERP ${R.escapeHtml(res.erp_version)}）</strong>：${R.escapeHtml(inst.message)} · 恢复后访问地址 <span class="mono">${R.escapeHtml(inst.recovery_url)}</span>`
        : R.escapeHtml(res.ok ? `${label}已恢复` : `${label}恢复失败`);
      showToast(res.ok ? `${label}已重置至 ${res.erp_version}` : `${label}重置未完全通过`);
      await refreshEnvironment().catch(() => {});
    } catch (err) {
      box.className = "reset-result-box is-error";
      box.textContent = `重置失败：${err.message}`;
      showToast(err.message);
    } finally {
      state.resetting = false;
      renderExamView();
    }
  }

  async function handleOpenPath(target) {
    try {
      const res = await apiRequest("/api/system/open-path", { method: "POST", body: { target } });
      showToast(`已请求打开本地目录：${res.path}`);
    } catch (err) {
      showToast(err.message);
    }
  }

  async function openSubmitModal() {
    try {
      await refreshSession();
    } catch (err) {
      showToast("无法检查提交目录，请刷新清单后重试。" + err.message);
      return;
    }
    if (!isSessionActive()) return;

    const sess = state.session;
    const files = Array.isArray(sess.submission_files) ? sess.submission_files : [];
    const foundCodes = new Set();
    for (const f of files) {
      const upper = f.path.split("/").pop().toUpperCase();
      if (!/\.(DOCX?|XLSX?|MD|CSV|TXT)$/.test(upper) || /^(~\$|\._)/.test(upper)) continue;
      for (const code of EXPECTED_DELIVERABLES) {
        if (new RegExp(`(^|[^A-Z0-9])${code}([^A-Z0-9]|$)`).test(upper)) {
          foundCodes.add(code);
        }
      }
    }
    const missingCodes = EXPECTED_DELIVERABLES.filter((c) => !foundCodes.has(c));

    $("modal-round-badge").textContent = `第 ${state.rounds.length + 1} 轮 · ERP ${sess.erp_version || "--"}`;
    $("modal-submission-dir").textContent = sess.submission_dir || "--";

    const checklist = $("modal-checklist");
    checklist.classList.toggle("warning", missingCodes.length > 0);
    checklist.textContent = !files.length ? "提交目录还是空的。现在交卷，缺交的材料将记 0 分。"
      : missingCodes.length ? `共 ${files.length} 个文件。文档和表格的文件名中未找到 ${missingCodes.join("、")}。请核对材料，缺交项记 0 分。`
      : `共 ${files.length} 个文件，已找到 8 个题号。这里只检查文件名，请确认材料、源码和截图都已保存。`;
    $("submit-error").textContent = "";
    $("submit-modal").classList.add("is-open");
    $("submit-modal").showModal();
  }

  async function handleConfirmSubmit() {
    const btn = $("btn-confirm-submit");
    btn.disabled = true;
    $("btn-cancel-submit").disabled = true;
    btn.textContent = "正在判分…";
    try {
      const submitted = await apiRequest("/api/session/submit", { method: "POST", body: { confirmed: true, include_files: false } });
      $("submit-modal").close();
      state.session = submitted;
      state.wasActiveSession = false;
      state.timerAnchor = { remainingSeconds: 0, syncedAtMs: Date.now() };
      await refreshRounds(submitted.round_id);
      await refreshEnvironment().catch(() => {});
      renderExamView();
      switchView("score", true);
      showToast(`答卷已归档并自动判分：总分 ${R.formatScore(submitted.grade.total_score)} 分（${submitted.grade.grade_tier}）`);
    } catch (err) {
      $("submit-error").textContent = err.message;
    } finally {
      $("btn-cancel-submit").disabled = btn.disabled = false;
      btn.textContent = "确认交卷并判分";
    }
  }

  async function handleVerifyExtraDefect(defectId, verified) {
    if (!state.selectedRoundDetail) return;
    const roundId = state.selectedRoundDetail.round_id;
    try {
      const updatedGrade = await apiRequest(
        `/api/rounds/${encodeURIComponent(roundId)}/extra-defects/${encodeURIComponent(defectId)}/verify`,
        { method: "POST", body: { verified, note: verified ? "复盘确认有效" : "复盘驳回" } }
      );
      state.selectedRoundDetail.grade = updatedGrade;
      const idx = state.rounds.findIndex((r) => r.round_id === roundId);
      if (idx >= 0) {
        state.rounds[idx].base_score = updatedGrade.base_score;
        state.rounds[idx].extra_score = updatedGrade.extra_score;
        state.rounds[idx].total_score = updatedGrade.total_score;
        state.rounds[idx].grade_tier = updatedGrade.grade_tier;
      }
      renderScoreView();
      renderReviewTopPanels();
      renderTopbar();
      showToast(verified
        ? `复盘核验已确认：总分更新为 ${R.formatScore(updatedGrade.total_score)} 分（${updatedGrade.grade_tier}）`
        : `已驳回该候选缺陷：总分更新为 ${R.formatScore(updatedGrade.total_score)} 分（${updatedGrade.grade_tier}）`);
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleRerunProgram() {
    if (!state.selectedRoundDetail) return;
    const path = $("rerun-file-select").value;
    if (!path) return;
    const roundId = state.selectedRoundDetail.round_id;
    const btn = $("btn-rerun-tests");
    const metaEl = $("rerun-meta");
    const consoleEl = $("rerun-console");

    btn.disabled = true;
    btn.textContent = "重跑中…";
    metaEl.hidden = true;
    consoleEl.innerHTML = `<div class="dim-line">正在运行交卷时保存的 ${R.escapeHtml(path)} …</div>`;

    try {
      const res = await apiRequest(`/api/rounds/${encodeURIComponent(roundId)}/rerun`, {
        method: "POST",
        body: { path, kind: "auto" },
      });
      if (state.selectedRoundId !== roundId) return;
      const ok = res.exit_code === 0;
      const cmdStr = Array.isArray(res.command) ? res.command.join(" ") : String(res.command || "");
      metaEl.hidden = false;
      metaEl.innerHTML = `
        <span class="badge ${ok ? "badge-ok" : "badge-danger"}">退出码 ${R.escapeHtml(res.exit_code)}</span>
        <span class="badge badge-muted">耗时 ${R.escapeHtml(res.duration_ms)} ms</span>
        <span class="mono">${R.escapeHtml(path)}</span>`;

      const chunks = [`<div class="dim-line">$ ${R.escapeHtml(cmdStr)}</div>`];
      if (res.stdout) {
        chunks.push(`<div class="${ok ? "ok-line" : ""}">${R.escapeHtml(res.stdout)}</div>`);
      }
      if (res.stderr) {
        chunks.push(`<div class="err-line">${R.escapeHtml(res.stderr)}</div>`);
      }
      if (!res.stdout && !res.stderr) {
        chunks.push(`<div class="dim-line">（程序无标准输出）</div>`);
      }
      consoleEl.innerHTML = chunks.join("");
      showToast(ok ? `重跑核验通过（${res.duration_ms} ms）` : `重跑结束，退出码 ${res.exit_code}`);
    } catch (err) {
      if (state.selectedRoundId !== roundId) return;
      metaEl.hidden = false;
      metaEl.innerHTML = `<span class="badge badge-danger">执行失败</span>`;
      consoleEl.innerHTML = `<div class="err-line">${R.escapeHtml(err.message)}</div>`;
      showToast(err.message);
    } finally {
      btn.disabled = $("rerun-file-select").disabled;
      btn.textContent = "重跑核验";
    }
  }

  /* ==================== Event Wiring & Bootstrap ==================== */
  function parseHash() {
    const raw = window.location.hash.replace(/^#/, "");
    const parts = raw.split("&");
    const out = { view: parts[0] || "" };
    parts.slice(1).forEach((kv) => {
      const [k, v] = kv.split("=");
      if (k) out[k] = v || "1";
    });
    return out;
  }

  function bindEvents() {
    $("btn-theme-toggle").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next, true);
      showToast(next === "dark" ? "已切换深色模式" : "已切换浅色模式");
    });

    document.querySelectorAll("[data-nav-view]").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.navView, true));
    });

    // Global delegated clicks for dynamic elements
    document.addEventListener("click", (ev) => {
      const jumpBtn = ev.target.closest("[data-jump-view]");
      if (jumpBtn) switchView(jumpBtn.dataset.jumpView, true);

      const compare = ev.target.closest("[data-compare]");
      if (compare) {
        switchView("review", true, compare.dataset.compare);
      }
      const target = ev.target.closest("[data-target]");
      if (target || compare) {
        const section = $(compare ? "comparison" : target.dataset.target);
        section.focus({ preventScroll: true });
        section.scrollIntoView({ block: "nearest", inline: "start" });
        return;
      }

      const copyBtn = ev.target.closest("[data-copy-text]");
      if (copyBtn) {
        copyText(copyBtn.dataset.copyText);
        return;
      }

      const roundBtn = ev.target.closest("[data-round-id]");
      if (roundBtn) {
        const rid = roundBtn.dataset.roundId;
        if (rid && rid !== state.selectedRoundId) {
          selectRound(rid).then(() => {
            showToast(`已切换至第 ${roundNumberFor(rid)} 轮（ERP ${state.selectedRoundDetail.erp_version}）`);
          }).catch((e) => showToast(e.message));
        }
        return;
      }

      const subBtn = ev.target.closest("[data-sub-path]");
      if (subBtn) {
        const path = subBtn.dataset.subPath;
        if (path) {
          loadComparison(path, null);
          if (window.matchMedia("(max-width: 960px)").matches) $("comparison").scrollIntoView();
        }
        return;
      }

      const verifyBtn = ev.target.closest("[data-verify-id]");
      if (verifyBtn) {
        verifyBtn.disabled = true;
        handleVerifyExtraDefect(verifyBtn.dataset.verifyId, verifyBtn.dataset.verifyVal === "true");
      }
    });

    $("btn-refresh-env").addEventListener("click", async () => {
      if (!state.session) return location.reload();
      const refresh = $("btn-refresh-env");
      refresh.disabled = true;
      refresh.lastChild.textContent = " 检查中…";
      try {
        await Promise.all([refreshEnvironment(), refreshSession()]);
        showToast("已更新环境检查结果");
      } catch (err) {
        showToast(err.message);
      } finally {
        refresh.lastChild.textContent = " 重新检查";
        refresh.disabled = state.envStatus.setup_running;
      }
    });
    $("btn-config-env").addEventListener("click", handleSetupEnv);
    $("btn-reconfigure").addEventListener("click", handleSetupEnv);
    $("btn-view-log").addEventListener("click", () => {
      $("env-log-card").open = true;
      $("env-setup-logs").focus();
    });
    $("env-log-card").addEventListener("toggle", () => {
      const log = $("env-setup-logs");
      log.scrollTop = log.scrollHeight;
    });
    $("setup-fields").addEventListener("change", () => {
      const modes = [];
      if ($("input-offline").checked) modes.push("离线配置");
      if ($("input-skip-tools").checked) modes.push("跳过安装");
      $("setup-options-hint").textContent = modes.join("、") || "测试机 IP、离线模式";
    });
    $("btn-start-exam").addEventListener("click", handleStartExam);
    $("btn-back-to-exam").addEventListener("click", () => switchView("exam", true));

    $("btn-toggle-timer").addEventListener("click", handleToggleTimer);
    $("btn-open-submit").addEventListener("click", openSubmitModal);
    $("btn-exam-to-setup").addEventListener("click", () => switchView("setup", true));
    $("btn-exam-to-score").addEventListener("click", () => switchView("score", true));
    const reset = $("reset-modal");
    for (const [id, target] of [["btn-reset-func", "function"], ["btn-reset-perf", "performance"]]) {
      $(id).addEventListener("click", () => {
        $("reset-title").textContent = $(id).textContent + "？";
        reset.dataset.machine = target;
        reset.showModal();
      });
    }
    $("btn-cancel-reset").addEventListener("click", () => reset.close());
    $("btn-confirm-reset").addEventListener("click", () => {
      reset.close();
      handleResetErp(reset.dataset.machine);
    });

    $("btn-copy-materials").addEventListener("click", () => {
      const p = (state.session && state.session.materials_dir) || (state.envStatus && state.envStatus.materials_dir);
      copyText(p);
    });
    $("btn-open-materials").addEventListener("click", () => handleOpenPath("materials"));
    $("btn-copy-submission").addEventListener("click", () => {
      const p = (state.session && state.session.submission_dir) || (state.envStatus && state.envStatus.submission_dir);
      copyText(p);
    });
    $("btn-open-submission").addEventListener("click", () => handleOpenPath("submission"));
    $("btn-refresh-submission-files").addEventListener("click", () => {
      refreshSession().then(() => showToast("已刷新提交目录文件清单"), (e) => showToast(e.message));
    });

    $("btn-score-to-review").addEventListener("click", () => switchView("review", true));

    $("ref-file-select").addEventListener("change", (ev) => {
      const detail = state.selectedRoundDetail;
      if (state.selectedReferencePath) {
        loadReferenceOnly(detail.round_id, detail.erp_version, ev.target.value, ++state.compareSeq);
      } else {
        loadComparison(state.selectedSubmissionPath, ev.target.value);
      }
    });

    $("btn-rerun-tests").addEventListener("click", handleRerunProgram);

    const modal = $("submit-modal");
    $("btn-cancel-submit").addEventListener("click", () => modal.close());
    modal.addEventListener("close", () => modal.classList.remove("is-open"));
    modal.addEventListener("cancel", (ev) => {
      if ($("btn-confirm-submit").disabled) ev.preventDefault();
    });
    $("btn-confirm-submit").addEventListener("click", handleConfirmSubmit);

    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && state.currentView === "exam" && isSessionActive()) {
        refreshSession().catch((err) => showToast(err.message));
      }
    });

    window.addEventListener("hashchange", () => {
      const h = parseHash();
      if (h.theme === "dark" || h.theme === "light") {
        applyTheme(h.theme, false);
      }
      if (VIEWS.includes(h.view) && h.view !== state.currentView) {
        switchView(h.view, false);
      }
    });
  }

  async function init() {
    const h = parseHash();
    let theme = "light";
    try { theme = localStorage.getItem("sttp_theme") || "light"; } catch (e) {}
    if (h.theme === "dark" || h.theme === "light") theme = h.theme;
    applyTheme(theme, false);

    bindEvents();

    try {
      const [env, sess, historyData] = await Promise.all([
        apiRequest("/api/environment/status"),
        apiRequest("/api/session/current?files=0"),
        apiRequest("/api/rounds"),
      ]);
      state.envStatus = env;
      state.session = sess;
      state.timerAnchor = {
        remainingSeconds: Math.max(0, Number(sess.remaining_seconds) || 0),
        syncedAtMs: Date.now(),
      };
      state.wasActiveSession = sess.state === "running" || sess.state === "paused";
      state.rounds = Array.isArray(historyData.rounds) ? historyData.rounds : [];

      renderSetupView();
      renderExamView();
      renderTopbar();

      if (env.setup_running) {
        startSetupPolling();
      }

      if (!state.rounds.length) {
        renderScoreView();
        renderReviewTopPanels();
      }

      // Honor URL hash view if explicitly specified; otherwise auto-land in exam when active.
      if (VIEWS.includes(h.view)) {
        switchView(h.view, false);
      } else if (state.wasActiveSession) {
        switchView("exam", false);
      } else {
        switchView("setup", false);
      }
    } catch (err) {
      $("setup-title").textContent = "暂时无法加载训练环境";
      $("readiness-note").textContent = "请确认训练平台正在运行，然后刷新页面。" + err.message;
    }

    // 1s local countdown tick (drift-free via timerAnchor)
    setInterval(() => {
      if (state.session && state.session.state === "running") {
        renderCountdown();
        if (currentRemainingSeconds() === 0 && !state.settlingTimeout) {
          state.settlingTimeout = true;
          refreshSession(true).catch(() => { state.settlingTimeout = false; });
        }
      }
    }, 1000);

    // Periodic server sync every 10s while exam is active (keeps countdown & file list fresh)
    state.sessionSyncTimer = setInterval(() => {
      if (isSessionActive()) {
        refreshSession().catch(() => {});
      }
    }, 10000);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
