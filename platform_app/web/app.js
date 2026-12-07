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
    pycharm: "Python IDE",
    eclipse: "Java IDE",
    jmeter: "性能测试",
    junit: "单元测试库",
    postman: "接口测试",
    docker: "ERP 容器底座",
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
    brandLogoTried: null,
    compareSeq: 0,
    settlingTimeout: false,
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
    void root.offsetHeight;
    root.classList.remove("theme-switching");
    const btn = $("btn-theme-toggle");
    if (btn) btn.title = isDark ? "切换浅色模式" : "切换深色模式";
    if (persist) {
      try { localStorage.setItem("sttp_theme", isDark ? "dark" : "light"); } catch (e) {}
    }
  }

  function applyBrandLogo(logoUrl) {
    const img = $("brand-logo");
    const placeholder = $("brand-logo-placeholder");
    if (!img || !placeholder) return;
    if (!logoUrl) {
      img.hidden = true;
      placeholder.hidden = false;
      return;
    }
    if (state.brandLogoTried === logoUrl) return;
    state.brandLogoTried = logoUrl;
    img.onload = () => {
      img.hidden = false;
      placeholder.hidden = true;
    };
    img.onerror = () => {
      img.hidden = true;
      placeholder.hidden = false;
    };
    img.src = logoUrl;
  }

  function switchView(view, updateHash) {
    const next = VIEWS.includes(view) ? view : "setup";
    state.currentView = next;
    document.querySelectorAll(".view-panel").forEach((el) => {
      el.classList.toggle("is-active", el.dataset.view === next);
    });
    const idx = VIEWS.indexOf(next);
    document.querySelectorAll("[data-nav-view]").forEach((btn) => {
      const bIdx = VIEWS.indexOf(btn.dataset.navView);
      btn.classList.toggle("is-active", btn.dataset.navView === next);
      btn.classList.toggle("is-done", bIdx < idx);
    });
    if (updateHash) {
      history.replaceState(null, "", `#${next}`);
    }
    if (next === "exam") {
      refreshSession().catch(() => {});
    } else if (next === "score" || next === "review") {
      if (!state.selectedRoundDetail && state.rounds.length > 0) {
        selectRound(state.selectedRoundId || state.rounds[0].round_id).catch(() => {});
      }
    }
  }

  /* ==================== Topbar & Stepper ==================== */
  function renderTopbarAndStepper() {
    const env = state.envStatus;
    const sess = state.session;
    const labelEl = $("topbar-pill-label");
    const mainEl = $("topbar-pill-main");
    const badgeEl = $("topbar-pill-badge");

    if (sess && sess.state === "running") {
      labelEl.textContent = "训练中";
      mainEl.textContent = `第 ${state.rounds.length + 1} 轮 · ERP ${sess.erp_version || "--"}`;
      badgeEl.className = "badge badge-ok";
      badgeEl.textContent = formatClock(currentRemainingSeconds());
    } else if (sess && sess.state === "paused") {
      labelEl.textContent = "已暂停";
      mainEl.textContent = `第 ${state.rounds.length + 1} 轮 · ERP ${sess.erp_version || "--"}`;
      badgeEl.className = "badge badge-warn";
      badgeEl.textContent = `暂停 ${formatClock(currentRemainingSeconds())}`;
    } else if (env && env.setup_running) {
      labelEl.textContent = "配置中";
      mainEl.textContent = "正在初始化环境";
      badgeEl.className = "badge badge-navy";
      badgeEl.textContent = "执行中";
    } else if (env && env.ready_to_start && env.prepared_version) {
      labelEl.textContent = "已就绪";
      mainEl.textContent = `第 ${state.rounds.length + 1} 轮 · ERP ${env.prepared_version.version_id}`;
      badgeEl.className = "badge badge-ok";
      badgeEl.textContent = "离线就绪";
    } else if (state.rounds.length > 0) {
      const latest = state.rounds[0];
      labelEl.textContent = "已留档";
      mainEl.textContent = `第 ${state.rounds.length} 轮 · ERP ${latest.erp_version}`;
      badgeEl.className = "badge badge-navy";
      badgeEl.textContent = `${R.formatScore(latest.total_score)} 分`;
    } else {
      labelEl.textContent = "当前状态";
      mainEl.textContent = "待配置环境";
      badgeEl.className = "badge badge-warn";
      badgeEl.textContent = "待配置";
    }

    if (env && Array.isArray(env.checks) && env.checks.length > 0) {
      const okCount = env.checks.filter((c) => c.ok).length;
      $("step-sub-setup").textContent = `${okCount}/${env.checks.length} 项通过 · 独立 IP 同端口双机`;
    }
    if (isSessionActive()) {
      $("step-sub-exam").textContent = `剩余 ${formatClock(currentRemainingSeconds())} · 11 账号 · 交卷确认`;
    } else {
      $("step-sub-exam").textContent = "4 小时倒计时 · 11 账号 · 交卷确认";
    }
    if (state.selectedRoundDetail && state.selectedRoundDetail.grade) {
      const g = state.selectedRoundDetail.grade;
      $("step-sub-score").textContent = `${R.formatScore(g.total_score)} 分 · ${g.grade_tier}`;
    } else {
      $("step-sub-score").textContent = "9 项基础分 · 额外分核验 · 7 档阶梯";
    }
    $("step-sub-review").textContent = state.rounds.length > 0
      ? `${state.rounds.length} 轮记录 · 双栏文档/代码批注对照`
      : "本地留档 · 双栏文档/代码批注对照";
  }

  /* ==================== View 1: Setup & Readiness ==================== */
  function renderSetupView() {
    const env = state.envStatus;
    const sess = state.session;
    if (!env) return;

    applyBrandLogo(env.brand_logo || null);

    const manifest = sess && sess.environment_manifest ? sess.environment_manifest : null;
    const funcInst = manifest && manifest.instances ? manifest.instances.function : null;
    const perfInst = manifest && manifest.instances ? manifest.instances.performance : null;

    if (funcInst && perfInst) {
      $("setup-erp-port").textContent = String(funcInst.port);
      $("opt-func-port").textContent = String(funcInst.port);
      $("opt-perf-port").textContent = String(perfInst.port);
      $("kv-func-label").textContent = `功能测试机复位状态（${funcInst.ip}:${funcInst.port}）`;
      $("kv-perf-label").textContent = `性能测试机复位状态（${perfInst.ip}:${perfInst.port}）`;
      $("setup-options-hint").textContent = `${funcInst.ip} / ${perfInst.ip} :${funcInst.port}`;

      if (!state.hostInputsInitialized) {
        $("input-func-host").value = funcInst.ip;
        $("input-perf-host").value = perfInst.ip;
        state.hostInputsInitialized = true;
      }
    }

    // Checks table
    const checks = Array.isArray(env.checks) ? env.checks : [];
    const passedCount = checks.filter((c) => c.ok).length;
    const overallBadge = $("env-overall-badge");
    if (env.setup_running) {
      overallBadge.className = "badge badge-navy";
      overallBadge.textContent = "正在配置并检测…";
    } else if (checks.length === 0) {
      overallBadge.className = "badge badge-muted";
      overallBadge.textContent = "待检测";
    } else if (passedCount === checks.length && env.ready_to_start) {
      overallBadge.className = "badge badge-ok";
      overallBadge.textContent = `${passedCount}/${checks.length} 项全部就绪`;
    } else if (passedCount === checks.length) {
      overallBadge.className = "badge badge-navy";
      overallBadge.textContent = `${passedCount}/${checks.length} 项通过 · 待配置本轮`;
    } else {
      overallBadge.className = "badge badge-warn";
      overallBadge.textContent = `${passedCount}/${checks.length} 项通过 · 待配置`;
    }

    const tbody = $("env-checks-tbody");
    if (checks.length === 0) {
      tbody.innerHTML = `<tr><td colspan="4" class="muted-cell">${env.setup_running ? "正在执行环境配置与工具校验…" : "暂无检测结果"}</td></tr>`;
    } else {
      tbody.innerHTML = checks.map((item) => {
        const cat = CHECK_CATEGORIES[item.id] || "环境检测";
        const isPerf = item.id === "performance_healthz" || item.id === "performance_status";
        const isErpHealth = item.id === "function_healthz" || item.id === "performance_healthz";
        let badgeCls = item.ok ? "badge-ok" : "badge-danger";
        let badgeTxt = item.ok ? "已就绪" : "未通过";
        if (item.ok && isPerf) {
          badgeCls = "badge-warn";
          badgeTxt = isErpHealth ? "200 OK · 仅性能" : "已就绪 · 仅性能";
        } else if (item.ok && isErpHealth) {
          badgeTxt = "200 OK";
        } else if (item.ok && item.id === "docker") {
          badgeTxt = "运行中";
        }
        return `
          <tr>
            <td><strong>${R.escapeHtml(item.name)}</strong></td>
            <td class="mono">${R.escapeHtml(item.detail)}</td>
            <td>${R.escapeHtml(cat)}</td>
            <td><span class="badge ${badgeCls}">${badgeTxt}</span></td>
          </tr>`;
      }).join("");
    }

    // Drawn ERP version banner
    const verCodeEl = $("setup-version-code");
    const verSubEl = $("setup-version-sub");
    if (env.setup_running) {
      verCodeEl.textContent = "抽取中";
      verSubEl.textContent = "正在随机抽取本轮 ERP 版本并恢复双机初始状态…";
    } else if (env.prepared_version) {
      verCodeEl.textContent = env.prepared_version.version_id;
      verSubEl.textContent = `10 套缺陷版本池轮换 · ${env.prepared_version.version_name}（第 ${state.rounds.length + 1} 轮独立快照）`;
    } else if (isSessionActive() && sess.erp_version) {
      verCodeEl.textContent = sess.erp_version;
      verSubEl.textContent = `本轮训练进行中 · ERP ${sess.erp_version}`;
    } else {
      verCodeEl.textContent = "待抽取";
      verSubEl.textContent = "10 套缺陷版本池轮换 · 点击「配置环境」随机抽取并初始化双机";
    }

    // Dual-machine status KV items
    const findCheck = (id) => checks.find((c) => c.id === id);
    const fHealth = findCheck("function_healthz");
    const fStatus = findCheck("function_status");
    const pHealth = findCheck("performance_healthz");
    const pStatus = findCheck("performance_status");

    const fBadge = $("kv-func-badge");
    const fDetail = $("kv-func-detail");
    if (fHealth && fStatus && fHealth.ok && fStatus.ok) {
      fBadge.className = "badge badge-ok";
      fBadge.textContent = env.prepared_version
        ? `已复位至 ${env.prepared_version.version_id} 初始态`
        : `运行中 (${fStatus.detail})`;
      fDetail.textContent = `${fHealth.detail} · 健康检查正常，当前版本 ${fStatus.detail}`;
    } else {
      fBadge.className = "badge badge-danger";
      fBadge.textContent = "未就绪";
      fDetail.textContent = (fHealth && !fHealth.ok ? fHealth.detail : fStatus ? fStatus.detail : "等待配置环境启动功能测试机");
    }

    const pBadge = $("kv-perf-badge");
    const pDetail = $("kv-perf-detail");
    if (pHealth && pStatus && pHealth.ok && pStatus.ok) {
      pBadge.className = "badge badge-warn";
      pBadge.textContent = env.prepared_version
        ? `仅用于性能测试 · 已复位 ${env.prepared_version.version_id}`
        : `仅用于性能测试 · ${pStatus.detail}`;
      pDetail.textContent = `${pHealth.detail} · 独立压测实例已就绪，版本 ${pStatus.detail}`;
    } else {
      pBadge.className = "badge badge-danger";
      pBadge.textContent = "待复位";
      pDetail.textContent = (pHealth && !pHealth.ok ? pHealth.detail : pStatus ? pStatus.detail : "等待配置环境启动性能测试机");
    }

    // Materials & Submission dirs
    const matDir = env.materials_dir || (sess && sess.materials_dir);
    const subDir = env.submission_dir || (sess && sess.submission_dir);
    const subFiles = sess && Array.isArray(sess.submission_files) ? sess.submission_files : [];

    $("kv-materials-path").textContent = matDir || "配置环境后自动刷新生成";
    $("kv-materials-badge").className = matDir ? "badge badge-navy" : "badge badge-muted";
    $("kv-materials-badge").textContent = matDir ? "已刷新初始素材" : "待准备";

    $("kv-submission-path").textContent = subDir || "配置环境后自动清空创建";
    $("kv-submission-badge").className = subDir ? "badge badge-ok" : "badge badge-muted";
    $("kv-submission-badge").textContent = subDir
      ? (subFiles.length === 0 ? "已清空 · 0 个文件" : `已有 ${subFiles.length} 个文件`)
      : "待准备";

    // Active exam return banner
    const active = isSessionActive();
    const activeBanner = $("setup-active-banner");
    activeBanner.hidden = !active;
    if (active) {
      $("setup-active-title").textContent = sess.state === "paused"
        ? `本轮考试暂停中（ERP ${sess.erp_version || "--"}）`
        : `本轮考试进行中（ERP ${sess.erp_version || "--"}）`;
      $("setup-active-desc").textContent = `剩余时间 ${formatClock(currentRemainingSeconds())}，点击右侧按钮直达训练考场。`;
    }

    // Buttons & readiness note
    $("btn-config-env").disabled = env.setup_running || active;
    $("btn-config-env").textContent = env.setup_running ? "配置中…" : "配置环境";
    $("btn-start-exam").disabled = !env.ready_to_start || active || env.setup_running;

    const note = $("readiness-note");
    if (active) {
      note.className = "readiness-note";
      note.textContent = "当前训练会话尚未交卷，无法重复配置环境或开考；请返回「训练考场工作台」继续训练或交卷。";
    } else if (env.setup_running) {
      note.className = "readiness-note is-blocked";
      note.textContent = "正在执行环境配置、双机复位与目录刷新，请查看左侧实时配置日志…";
    } else if (env.last_error) {
      note.className = "readiness-note is-error";
      note.textContent = `上次配置未通过：${env.last_error}`;
    } else if (env.ready_to_start && env.prepared_version) {
      note.className = "readiness-note";
      note.textContent = `环境检测通过，功能机与性能机均已复位至 ERP ${env.prepared_version.version_id}（${env.prepared_version.version_name}）初始快照，原始素材已刷新且提交目录就绪，可点击「考试开始」。`;
    } else {
      note.className = "readiness-note is-blocked";
      const failedNames = checks.filter((c) => !c.ok).map((c) => c.name);
      note.textContent = failedNames.length > 0
        ? `尚有 ${failedNames.length} 项检测未通过（${failedNames.join("、")}），请先点击「配置环境」完成后再开考。`
        : "尚未为本轮抽取 ERP 版本并准备考前目录，请先点击「配置环境」。";
    }

    // Setup logs
    const logs = Array.isArray(env.setup_logs) ? env.setup_logs : [];
    const logBadge = $("env-log-badge");
    const logBox = $("env-setup-logs");
    if (env.setup_running) {
      logBadge.className = "badge badge-navy";
      logBadge.textContent = "实时输出中";
    } else if (env.last_error) {
      logBadge.className = "badge badge-danger";
      logBadge.textContent = "配置失败";
    } else if (logs.length > 0) {
      logBadge.className = "badge badge-ok";
      logBadge.textContent = `已完成 · ${logs.length} 条日志`;
    } else {
      logBadge.className = "badge badge-muted";
      logBadge.textContent = "尚未执行";
    }

    if (logs.length === 0) {
      logBox.innerHTML = `<div class="dim-line">点击右侧「配置环境」后，将在此实时显示配置与检测日志。</div>`;
    } else {
      logBox.innerHTML = logs.map((line, idx) => {
        const isErr = Boolean(env.last_error && line === env.last_error);
        const isOk = line.includes("环境已就绪") || line.includes("已恢复");
        const cls = isErr ? "err-line" : isOk ? "ok-line" : "";
        return `<div class="${cls}"><span class="dim-line">[${String(idx + 1).padStart(2, "0")}]</span> ${R.escapeHtml(line)}</div>`;
      }).join("");
      logBox.scrollTop = logBox.scrollHeight;
    }
  }

  /* ==================== View 2: Exam Workbench ==================== */
  function renderExamView() {
    const sess = state.session;
    if (!sess) return;

    const manifest = sess.environment_manifest || {};
    const instances = manifest.instances || {};
    const funcInst = instances.function;
    const perfInst = instances.performance;
    const checks = state.envStatus && Array.isArray(state.envStatus.checks) ? state.envStatus.checks : [];
    const findOk = (id) => {
      const c = checks.find((x) => x.id === id);
      return c ? c.ok : null;
    };

    if (funcInst) {
      $("exam-erp-port").textContent = String(funcInst.port);
    }

    // Nodes grid
    const nodesEl = $("exam-nodes-grid");
    const nodeCards = [];
    if (funcInst) {
      const fOk = findOk("function_healthz");
      const fBadge = fOk === true
        ? `<span class="badge badge-ok">200 OK</span>`
        : fOk === false
          ? `<span class="badge badge-danger">离线</span>`
          : `<span class="badge badge-navy">主测实例</span>`;
      nodeCards.push(`
        <div class="node-box">
          <div class="node-title">
            <strong>${R.escapeHtml(funcInst.name)}（主测实例）</strong>
            ${fBadge}
          </div>
          <div class="node-url">${R.escapeHtml(funcInst.access_url)}</div>
          <p class="node-meta">IP <span class="mono">${R.escapeHtml(funcInst.ip)}</span> · 端口 <span class="mono">${R.escapeHtml(funcInst.port)}</span> · 重置口 <span class="mono">${R.escapeHtml(funcInst.reset_url)}</span>；用于${R.escapeHtml(funcInst.purpose)}。</p>
        </div>`);
    }
    if (perfInst) {
      nodeCards.push(`
        <div class="node-box is-perf">
          <div class="node-title">
            <strong>${R.escapeHtml(perfInst.name)}（独立压测实例）</strong>
            <span class="badge badge-warn">仅用于性能测试</span>
          </div>
          <div class="node-url">${R.escapeHtml(perfInst.access_url)}</div>
          <p class="node-meta">IP <span class="mono">${R.escapeHtml(perfInst.ip)}</span> · 端口 <span class="mono">${R.escapeHtml(perfInst.port)}</span> · 重置口 <span class="mono">${R.escapeHtml(perfInst.reset_url)}</span>；用于${R.escapeHtml(perfInst.purpose)}。</p>
          <div class="perf-warning-strip">⚠ ${R.escapeHtml(manifest.performance_only_notice || "性能测试机仅用于性能测试，请勿开展功能操作。")}</div>
        </div>`);
    }
    nodesEl.innerHTML = nodeCards.join("");

    // 11 Accounts table
    const accounts = Array.isArray(manifest.accounts) ? manifest.accounts : [];
    const defaultPwd = accounts[0] ? accounts[0].password : "--";
    $("exam-password-badge").textContent = `统一初始密码：${defaultPwd}`;
    $("exam-accounts-tbody").innerHTML = accounts.map((acc) => `
      <tr>
        <td class="mono"><strong>${R.escapeHtml(acc.username)}</strong></td>
        <td>${R.escapeHtml(acc.role)}</td>
        <td>${R.escapeHtml(acc.department)}</td>
        <td class="mono">${R.escapeHtml(acc.password)}</td>
        <td><button class="btn btn-outline btn-sm" type="button" data-copy-text="${R.escapeHtml(acc.username)}">复制</button></td>
      </tr>`).join("");

    // Reset instructions & buttons
    const verLabel = sess.erp_version || (state.envStatus && state.envStatus.prepared_version && state.envStatus.prepared_version.version_id) || "";
    $("exam-reset-desc").textContent = verLabel
      ? `若因误操作或高并发压测导致 ERP 异常，可一键重置或按步骤恢复本轮 ${verLabel} 初始数据。`
      : "配置环境抽取本轮 ERP 版本后，可在此一键重置功能机或性能机。";
    const steps = Array.isArray(manifest.reset_instructions) ? manifest.reset_instructions : [];
    const extraStep = funcInst && perfInst
      ? `重置入口：功能机 <code>${R.escapeHtml(funcInst.reset_url)}</code>，性能机 <code>${R.escapeHtml(perfInst.reset_url)}</code>；恢复后访问地址：功能机 <code>${R.escapeHtml(funcInst.recovery_url)}</code>，性能机 <code>${R.escapeHtml(perfInst.recovery_url)}</code>。`
      : "";
    $("exam-reset-steps").innerHTML = steps.map((s) => `<li>${R.escapeHtml(s)}</li>`).join("")
      + (extraStep ? `<li>${extraStep}</li>` : "");

    const canReset = Boolean(verLabel) && !(state.envStatus && state.envStatus.setup_running);
    $("btn-reset-func").disabled = !canReset;
    $("btn-reset-perf").disabled = !canReset;

    // Timer card
    renderExamClock();

    // Directories & live submission files
    const matDir = sess.materials_dir || (state.envStatus && state.envStatus.materials_dir) || "";
    const subDir = sess.submission_dir || (state.envStatus && state.envStatus.submission_dir) || "";
    $("exam-materials-path").textContent = matDir || "尚未准备目录（请先在视图 1 配置环境）";
    $("exam-submission-path").textContent = subDir || "尚未准备目录（请先在视图 1 配置环境）";
    $("btn-copy-materials").disabled = !matDir;
    $("btn-open-materials").disabled = !matDir;
    $("btn-copy-submission").disabled = !subDir;
    $("btn-open-submission").disabled = !subDir;

    const files = Array.isArray(sess.submission_files) ? sess.submission_files : [];
    $("exam-submission-count-badge").textContent = `${files.length} 个文件`;
    const listEl = $("exam-submission-files");
    if (files.length === 0) {
      listEl.innerHTML = `<div class="submission-files-empty">当前提交目录为空，将测试报告、截图与源程序放入上方目录后可点击「刷新文件清单」核对。</div>`;
    } else {
      listEl.innerHTML = files.map((f) => `
        <div class="submission-file-row">
          <span class="sf-name" title="${R.escapeHtml(f.path)}">${R.fileIcon(f.path)} ${R.escapeHtml(f.path)}</span>
          <span class="sf-size">${R.escapeHtml(R.formatBytes(f.size))}</span>
        </div>`).join("");
    }
  }

  function renderExamClock() {
    const sess = state.session;
    if (!sess) return;
    const rem = currentRemainingSeconds();
    const total = Math.max(1, Number(sess.duration_seconds) || 14400);
    const pct = Math.max(0, Math.min(100, (rem / total) * 100));

    $("exam-countdown").textContent = formatClock(rem);
    $("timer-progress-fill").style.width = `${pct.toFixed(2)}%`;

    const pill = $("timer-state-pill");
    const roundLabel = $("timer-round-label");
    const toggleBtn = $("btn-toggle-timer");
    const submitBtn = $("btn-open-submit");
    const activeActions = $("timer-active-actions");
    const idleActions = $("timer-idle-actions");
    const toScoreBtn = $("btn-exam-to-score");

    if (sess.state === "running" || sess.state === "paused") {
      const paused = sess.state === "paused";
      roundLabel.textContent = `第 ${state.rounds.length + 1} 轮剩余考试时间 · ERP ${sess.erp_version || "--"}`;
      pill.textContent = paused ? "计时已暂停（保留剩余时间）" : "训练计时运行中";
      pill.classList.toggle("is-paused", paused);
      toggleBtn.disabled = false;
      toggleBtn.textContent = paused ? "继续计时" : "暂停计时";
      submitBtn.disabled = false;
      activeActions.hidden = false;
      idleActions.hidden = true;
      $("timer-hint").textContent = `总时长 ${formatClock(total)} · 暂停期间锁定剩余时间；倒计时归零时自动归档提交目录并判分。`;
    } else if (sess.state === "submitted") {
      roundLabel.textContent = `本轮训练已结束 · ERP ${sess.erp_version || "--"}`;
      pill.textContent = sess.submit_reason === "timeout" ? "到期已自动交卷" : "已手动交卷";
      pill.classList.remove("is-paused");
      activeActions.hidden = true;
      idleActions.hidden = false;
      toScoreBtn.hidden = false;
      $("timer-hint").textContent = "答卷已按本轮归档并自动判分，可查看成绩单或在视图 1 配置下一轮环境。";
    } else {
      roundLabel.textContent = sess.erp_version
        ? `待开考 · 已准备 ERP ${sess.erp_version}`
        : "待开考 · 请先配置环境";
      pill.textContent = "未开考";
      pill.classList.remove("is-paused");
      activeActions.hidden = true;
      idleActions.hidden = false;
      toScoreBtn.hidden = state.rounds.length === 0;
      $("timer-hint").textContent = "在「环境配置与开考就绪」完成检测并点击「考试开始」后启动 4 小时倒计时。";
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

    $("score-table-title").textContent = `第 ${roundNum} 轮基础评分明细表（ERP ${grade.version_id} · ${grade.version_name || ""}）`;
    $("score-table-sub").textContent = `沿用 2026 北京市赛 ${grade.sections.length} 项基础权重（满分 ${R.formatScore(grade.base_max_score)} 分）；缺交交付物按规则计 0 分并标红。`;

    const missing = Array.isArray(grade.missing_deliverables) ? grade.missing_deliverables : [];
    const missBadge = $("score-missing-badge");
    if (missing.length > 0) {
      missBadge.className = "badge badge-danger";
      missBadge.textContent = `${missing.length} 项缺交：${missing.join("、")}`;
    } else {
      missBadge.className = "badge badge-ok";
      missBadge.textContent = "8 项交付齐全";
    }

    // File parse errors banner
    const errors = grade.file_errors && typeof grade.file_errors === "object" ? Object.entries(grade.file_errors) : [];
    const errBox = $("score-file-errors");
    if (errors.length > 0) {
      errBox.hidden = false;
      errBox.innerHTML = `<strong>存在无法解析的提交文件：</strong>` + errors.map(([p, msg]) => `<span class="mono">${R.escapeHtml(p)}</span>（${R.escapeHtml(msg)}）`).join("；");
    } else {
      errBox.hidden = true;
    }

    // Group annotations by section code
    const annBySection = {};
    for (const ann of (grade.deduction_annotations || [])) {
      if (!annBySection[ann.section_code]) annBySection[ann.section_code] = [];
      annBySection[ann.section_code].push(ann);
    }

    $("score-sections-tbody").innerHTML = (grade.sections || []).map((sec) => {
      const isMissing = Boolean(sec.missing);
      const isFull = !isMissing && sec.max_score > 0 && sec.score >= sec.max_score;
      const rowCls = isMissing ? "row-missing" : "";
      const statusBadge = isMissing
        ? `<span class="badge badge-danger">缺交 · 0 分</span>`
        : isFull
          ? `<span class="badge badge-ok">满分</span>`
          : `<span class="badge badge-navy">已评</span>`;
      const secAnns = annBySection[sec.code] || [];
      let detailHtml;
      if (isMissing) {
        detailHtml = `<span style="color: var(--danger-ink);">交卷快照未检出 ${R.escapeHtml(sec.title)}，按缺交规则计 0 分</span>`;
      } else if (secAnns.length === 0) {
        const names = (sec.criteria || []).map((c) => `${c.name} ${R.formatScore(c.score)}/${R.formatScore(c.max_score)}`).join(" · ");
        detailHtml = `<div class="score-criteria-summary">${R.escapeHtml(names || "各项评分点全部通过")}</div>`;
      } else {
        const lines = secAnns.map((a) => `<div class="score-deduct-line">• ${R.escapeHtml(a.criterion_name)}（-${R.formatScore(a.deducted_points)} 分）：${R.escapeHtml(a.reason)}</div>`);
        const fullCriteria = (sec.criteria || []).filter((c) => c.score >= c.max_score && c.max_score > 0).map((c) => c.name);
        if (fullCriteria.length > 0) {
          lines.unshift(`<div>已得分项：${R.escapeHtml(fullCriteria.join("、"))}</div>`);
        }
        detailHtml = `<div class="score-criteria-summary">${lines.join("")}</div>`;
      }

      return `
        <tr class="${rowCls}" data-section-code="${R.escapeHtml(sec.code)}">
          <td>${R.escapeHtml(sec.section_group)}</td>
          <td><strong${isMissing ? ' style="color: var(--danger-ink);"' : ""}>${R.escapeHtml(sec.title)}</strong></td>
          <td class="mono"><strong${isMissing ? ' style="color: var(--danger-ink);"' : ""}>${R.formatScore(sec.score)}</strong> / ${R.formatScore(sec.max_score)}</td>
          <td>${statusBadge}</td>
          <td>${detailHtml}</td>
        </tr>`;
    }).join("");

    // Certificate card
    $("score-cert-meta").textContent = `第 ${roundNum} 轮 · ERP ${grade.version_id} · ${R.formatDateTime(detail.submitted_at)} ${reasonLabel}`;
    $("score-total-num").textContent = R.formatScore(grade.total_score);
    const stamp = $("score-grade-stamp");
    stamp.textContent = grade.grade_tier;
    const isExcellent = Number(grade.total_score) >= 90;
    stamp.classList.toggle("is-excellent", isExcellent);
    $("score-grade-tagline").textContent = grade.grade_tier_tagline || "";

    $("score-base-max-label").textContent = `基础分（满分 ${R.formatScore(grade.base_max_score)}）`;
    $("score-base-num").textContent = R.formatScore(grade.base_score);
    $("score-extra-unit-label").textContent = `额外分（每独立缺陷 +${R.formatScore(grade.extra_bug_point)}）`;
    $("score-extra-num").textContent = R.formatScore(grade.extra_score);

    const deliverableSections = (grade.sections || []).filter((s) => s.code !== "PROF");
    const deliveredCount = deliverableSections.filter((s) => !s.missing).length;
    $("score-delivered-num").textContent = `${deliveredCount} / ${deliverableSections.length}`;

    document.querySelectorAll("#score-tier-ladder .tier-cell").forEach((cell) => {
      const hit = cell.dataset.tier === grade.grade_tier;
      cell.classList.toggle("is-current", hit);
      cell.classList.toggle("is-excellent", hit && isExcellent);
    });

    // Extra defects list in View 3
    const extras = Array.isArray(grade.extra_defects) ? grade.extra_defects : [];
    const extraEl = $("score-extra-list");
    if (extras.length === 0) {
      extraEl.innerHTML = `<div class="empty-inline">本轮暂未检出参考答案之外的候选额外缺陷。</div>`;
    } else {
      extraEl.innerHTML = extras.map((defect) => {
        const meta = R.extraStatusMeta(defect);
        const ev = Array.isArray(defect.evidence) && defect.evidence.length > 0
          ? `证据：<span class="mono">${R.escapeHtml(defect.evidence.join("、"))}</span>`
          : "";
        const note = defect.verification_note ? `<p>核验备注：${R.escapeHtml(defect.verification_note)}</p>` : "";
        const jumpBtn = defect.status === "pending_review"
          ? `<div class="extra-actions"><button class="btn btn-teal btn-sm" type="button" data-jump-view="review">前往复盘页核验（+1 分）</button></div>`
          : "";
        return `
          <div class="extra-item ${meta.cardClass}" data-extra-id="${R.escapeHtml(defect.id)}">
            <div class="extra-item-top">
              <strong>${R.escapeHtml(defect.module ? `[${defect.module}] ` : "")}${R.escapeHtml(defect.title)}</strong>
              <span class="badge ${meta.badgeClass}">${meta.label}</span>
            </div>
            ${defect.actual ? `<p>现象：${R.escapeHtml(defect.actual)}</p>` : ""}
            ${ev ? `<p>${ev}</p>` : ""}
            ${note}
            ${jumpBtn}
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
        <button class="history-row ${isActive ? "is-active" : ""}" type="button" data-round-id="${R.escapeHtml(r.round_id)}">
          <span class="history-meta">
            <strong>第 ${num} 轮</strong>
            <span class="mono">${R.escapeHtml(r.erp_version)}</span>
            <span class="h-date">${R.escapeHtml(R.formatDateTime(r.submitted_at, true))}</span>
          </span>
          <span class="history-right">
            <span class="history-score">${R.formatScore(r.total_score)} 分</span>
            <span class="badge ${R.tierBadgeClass(r.total_score)}">${R.escapeHtml(r.grade_tier)}</span>
          </span>
        </button>`;
    }).join("");

    const detail = state.selectedRoundDetail;
    if (!detail || !detail.grade) return;

    const grade = detail.grade;
    const roundNum = roundNumberFor(detail.round_id);
    const missingText = grade.missing_deliverables && grade.missing_deliverables.length > 0
      ? `缺交 ${grade.missing_deliverables.join("、")}`
      : "全部交付齐全";
    $("compare-heading").textContent = `答卷源文件与 ERP ${grade.version_id} 参考答案对照`;
    $("review-round-summary").textContent = `第 ${roundNum} 轮 · ERP ${grade.version_id}（${grade.version_name || ""}） · ${R.formatDateTime(detail.submitted_at)} · ${R.formatScore(grade.total_score)} 分（${grade.grade_tier}） · ${missingText}`;

    // 2. Original submission directory tree
    $("tree-round-path").textContent = `rounds/${detail.round_id.slice(0, 8)}/submission/`;
    const entries = R.sortTreeEntries(Array.isArray(detail.submission_files) ? detail.submission_files : []);
    const fileEntries = entries.filter((e) => e.type === "file");
    $("tree-file-count").textContent = `${fileEntries.length} 文件`;

    const treeEl = $("review-file-tree");
    const treeItems = [];
    if (entries.length === 0) {
      treeItems.push(`<li class="empty-inline">本轮提交快照目录为空</li>`);
    } else {
      for (const entry of entries) {
        const pad = 9 + entry.depth * 14;
        if (entry.type === "directory") {
          treeItems.push(`<li><div class="tree-dir" style="padding-left:${pad}px;" title="${R.escapeHtml(entry.path)}">📁 ${R.escapeHtml(entry.name)}/</div></li>`);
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
        treeItems.push(`<li><div class="tree-item is-missing"><span>⚠ ${R.escapeHtml(sec.title)}</span><span class="badge badge-danger">缺交</span></div></li>`);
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
      revBadge.textContent = "无候选";
    } else if (pendingCount > 0) {
      revBadge.className = "badge badge-warn";
      revBadge.textContent = `${pendingCount} 项待核验`;
    } else {
      revBadge.className = "badge badge-ok";
      revBadge.textContent = `${extras.length} 项已核验`;
    }

    const revExtraEl = $("review-extra-list");
    if (extras.length === 0) {
      revExtraEl.innerHTML = `<div class="empty-inline">本轮未检出额外缺陷候选记录。</div>`;
    } else {
      revExtraEl.innerHTML = extras.map((defect) => {
        const meta = R.extraStatusMeta(defect);
        const confirmBtn = defect.status !== "verified"
          ? `<button class="btn btn-teal btn-sm" type="button" data-verify-id="${R.escapeHtml(defect.id)}" data-verify-val="true">复盘确认有效 (+1分)</button>`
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

    // 4. Quick file tabs + reference dropdown + rerun selector
    const tabsEl = $("compare-file-tabs");
    tabsEl.innerHTML = fileEntries.slice(0, 10).map((f) => {
      const sel = f.path === state.selectedSubmissionPath ? "is-selected" : "";
      return `<button class="file-tab ${sel}" type="button" data-sub-path="${R.escapeHtml(f.path)}" title="${R.escapeHtml(f.path)}">${R.escapeHtml(f.path)}</button>`;
    }).join("");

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
      rerunSelect.innerHTML = `<option value="">本轮答卷无 .py / .java 源程序</option>`;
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
    state.selectedReferencePath = referencePath || null;

    // Sync selected states on file tree & tabs
    document.querySelectorAll("[data-sub-path]").forEach((el) => {
      el.classList.toggle("is-selected", el.dataset.subPath === state.selectedSubmissionPath);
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
      $("pane-student-badge").className = "badge badge-muted";
      $("pane-student-badge").textContent = "无文件";
      sScroll.classList.remove("is-code");
      sScroll.innerHTML = `<div class="pane-empty">本轮交卷快照未包含文件，可在右侧切换查阅 ERP ${R.escapeHtml(verId)} 参考答案。</div>`;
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

      $("pane-student-title").textContent = `${sub.path}（选手答卷）`;
      const sBadge = $("pane-student-badge");
      if (totalDed > 0) {
        sBadge.className = "badge badge-danger";
        sBadge.textContent = `答卷原件 · 扣 ${R.formatScore(totalDed)} 分`;
      } else {
        sBadge.className = "badge badge-navy";
        sBadge.textContent = "答卷原件";
      }

      $("pane-ref-title").textContent = `ERP ${verId} 参考答案 · ${ref.path}`;
      $("pane-ref-badge").textContent = `版本 ${verId} 参考答案`;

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
      $("pane-student-badge").className = "badge badge-danger";
      $("pane-student-badge").textContent = "无法预览";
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
      $("pane-ref-title").textContent = `ERP ${verId} 参考答案 · ${ref.path}`;
      const rendered = R.renderPaneContent(ref, { side: "reference", roundId, subtitle: `ERP ${verId} 参考答案` });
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
    renderTopbarAndStepper();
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
        renderTopbarAndStepper();
        if (!status.setup_running) {
          stopSetupPolling();
          await refreshSession();
          if (status.last_error) {
            showToast(`环境配置失败：${status.last_error}`);
          } else if (status.ready_to_start && status.prepared_version) {
            showToast(`环境配置完成，已复位双机至 ERP ${status.prepared_version.version_id}`);
          }
        }
      } catch (e) {
        stopSetupPolling();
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
    const prevRoundId = state.session ? state.session.round_id : null;
    const sess = await apiRequest("/api/session/current");
    state.session = sess;
    state.timerAnchor = {
      remainingSeconds: Math.max(0, Number(sess.remaining_seconds) || 0),
      syncedAtMs: Date.now(),
    };
    const nowActive = sess.state === "running" || sess.state === "paused";
    state.wasActiveSession = nowActive;

    renderExamView();
    renderSetupView();
    renderTopbarAndStepper();

    if (prevActive && !nowActive && sess.state === "submitted") {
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
    renderTopbarAndStepper();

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
    $("rerun-console").innerHTML = `<div class="dim-line">选择归档中的 Python 或 Java 源程序后点击「重跑核验」。</div>`;

    renderScoreView();
    renderReviewTopPanels();
    renderTopbarAndStepper();
    await loadComparison(state.selectedSubmissionPath, null);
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

    $("btn-config-env").disabled = true;
    try {
      state.envStatus = await apiRequest("/api/environment/setup", { method: "POST", body: payload });
      renderSetupView();
      renderTopbarAndStepper();
      showToast("已启动环境配置与双机复位…");
      startSetupPolling();
    } catch (err) {
      showToast(err.message);
      await refreshEnvironment().catch(() => {});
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
      renderTopbarAndStepper();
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
      renderSetupView();
      renderTopbarAndStepper();
      showToast(sess.state === "paused" ? "计时已暂停，剩余时间已锁定" : "计时已恢复");
    } catch (err) {
      showToast(err.message);
      await refreshSession().catch(() => {});
    }
  }

  async function handleResetErp(target) {
    const label = target === "function" ? "功能测试机" : "性能测试机";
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
    } catch (e) {}
    if (!isSessionActive()) return;

    const sess = state.session;
    const files = Array.isArray(sess.submission_files) ? sess.submission_files : [];
    const foundCodes = new Set();
    for (const f of files) {
      const upper = String(f.path || "").toUpperCase();
      for (const code of EXPECTED_DELIVERABLES) {
        if (new RegExp(`(^|[^A-Z0-9])${code}([^A-Z0-9]|$)`).test(upper)) {
          foundCodes.add(code);
        }
      }
    }
    const missingCodes = EXPECTED_DELIVERABLES.filter((c) => !foundCodes.has(c));

    $("modal-round-badge").textContent = `第 ${state.rounds.length + 1} 轮 · ERP ${sess.erp_version || "--"}`;
    $("modal-submission-dir").textContent = sess.submission_dir || "--";

    if (files.length === 0) {
      $("modal-checklist").innerHTML = `<strong>当前目录预检提示：</strong>提交目录目前为 <strong>0 个文件</strong>，直接交卷全部缺交项将记 0 分。确认要交卷吗？`;
    } else if (missingCodes.length > 0) {
      $("modal-checklist").innerHTML = `<strong>当前目录预检提示：</strong>已检测到 <strong>${files.length} 个文件</strong>（命中 ${foundCodes.size} 项交付）；<strong>尚未检测到 ${R.escapeHtml(missingCodes.join("、"))}</strong>，直接交卷缺交项将计 0 分并标红。`;
    } else {
      $("modal-checklist").innerHTML = `<strong>当前目录预检提示：</strong>已检测到 <strong>${files.length} 个文件</strong>，8 项主要交付编号均有文件对应，可确认交卷并自动判分。`;
    }

    $("submit-modal").classList.add("is-open");
  }

  async function handleConfirmSubmit() {
    const btn = $("btn-confirm-submit");
    btn.disabled = true;
    btn.textContent = "归档与判分中…";
    try {
      const submitted = await apiRequest("/api/session/submit", { method: "POST", body: { confirmed: true } });
      $("submit-modal").classList.remove("is-open");
      state.session = submitted;
      state.wasActiveSession = false;
      state.timerAnchor = { remainingSeconds: 0, syncedAtMs: Date.now() };
      await refreshRounds(submitted.round_id);
      await refreshEnvironment().catch(() => {});
      renderExamView();
      switchView("score", true);
      showToast(`答卷已归档并自动判分：总分 ${R.formatScore(submitted.grade.total_score)} 分（${submitted.grade.grade_tier}）`);
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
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
      renderTopbarAndStepper();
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
    consoleEl.innerHTML = `<div class="dim-line">正在沙箱快照中执行 ${R.escapeHtml(path)} …</div>`;

    try {
      const res = await apiRequest(`/api/rounds/${encodeURIComponent(roundId)}/rerun`, {
        method: "POST",
        body: { path, kind: "auto" },
      });
      const ok = res.exit_code === 0;
      const cmdStr = Array.isArray(res.command) ? res.command.join(" ") : String(res.command || "");
      metaEl.hidden = false;
      metaEl.innerHTML = `
        <span class="badge ${ok ? "badge-ok" : "badge-danger"}">退出码 ${R.escapeHtml(res.exit_code)}</span>
        <span class="badge badge-muted">耗时 ${R.escapeHtml(res.duration_ms)} ms</span>
        <span class="mono" style="font-size:11.5px;color:var(--ink-muted);">${R.escapeHtml(path)}</span>`;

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
      metaEl.hidden = false;
      metaEl.innerHTML = `<span class="badge badge-danger">执行失败</span>`;
      consoleEl.innerHTML = `<div class="err-line">${R.escapeHtml(err.message)}</div>`;
      showToast(err.message);
    } finally {
      btn.disabled = false;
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
      if (jumpBtn) {
        switchView(jumpBtn.dataset.jumpView, true);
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
        }
        return;
      }

      const verifyBtn = ev.target.closest("[data-verify-id]");
      if (verifyBtn) {
        verifyBtn.disabled = true;
        handleVerifyExtraDefect(verifyBtn.dataset.verifyId, verifyBtn.dataset.verifyVal === "true");
      }
    });

    $("btn-refresh-env").addEventListener("click", () => {
      Promise.all([refreshEnvironment(), refreshSession()]).then(
        () => showToast("已刷新本地环境检测状态"),
        (e) => showToast(e.message)
      );
    });
    $("btn-config-env").addEventListener("click", handleSetupEnv);
    $("btn-start-exam").addEventListener("click", handleStartExam);
    $("btn-back-to-exam").addEventListener("click", () => switchView("exam", true));

    $("btn-toggle-timer").addEventListener("click", handleToggleTimer);
    $("btn-open-submit").addEventListener("click", openSubmitModal);
    $("btn-exam-to-setup").addEventListener("click", () => switchView("setup", true));
    $("btn-exam-to-score").addEventListener("click", () => switchView("score", true));
    $("btn-reset-func").addEventListener("click", () => handleResetErp("function"));
    $("btn-reset-perf").addEventListener("click", () => handleResetErp("performance"));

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
    $("btn-jump-review-extra").addEventListener("click", () => switchView("review", true));

    $("ref-file-select").addEventListener("change", (ev) => {
      loadComparison(state.selectedSubmissionPath, ev.target.value);
    });

    $("btn-rerun-tests").addEventListener("click", handleRerunProgram);

    const modal = $("submit-modal");
    $("btn-cancel-submit").addEventListener("click", () => {
      modal.classList.remove("is-open");
      showToast("已取消交卷，可继续训练");
    });
    modal.addEventListener("click", (ev) => {
      if (ev.target === modal) {
        modal.classList.remove("is-open");
      }
    });
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && modal.classList.contains("is-open")) {
        modal.classList.remove("is-open");
      }
    });
    $("btn-confirm-submit").addEventListener("click", handleConfirmSubmit);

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
        apiRequest("/api/session/current"),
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
      renderTopbarAndStepper();

      if (env.setup_running) {
        startSetupPolling();
      }

      if (state.rounds.length > 0) {
        await selectRound(state.rounds[0].round_id);
      } else {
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
      showToast(`初始化加载失败：${err.message}`);
    }

    // 1s local countdown tick (drift-free via timerAnchor)
    setInterval(() => {
      if (state.session && state.session.state === "running") {
        renderExamClock();
        renderTopbarAndStepper();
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
