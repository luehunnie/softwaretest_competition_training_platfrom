(function () {
  const views = ["setup", "exam", "score", "review"];
  let currentView = "setup";
  let envReady = true;
  let remainingSec = 3 * 3600 + 42 * 60 + 18;
  let timerPaused = false;
  let extraConfirmed = false;

  const files = {
    bug: {
      studentTitle: "archive/round-04/08-A4-Bug清单.xls",
      student: [
        "ID      | 模块     | 单据/对象        | 实测问题与证据",
        "--------+----------+------------------+-------------------------------",
        "BUG-01  | 采购退货 | FX-RETURN-FEE    | 待退金额=100.00(预期105.00)",
        "BUG-02  | 销售协作 | TR-SALES-COOP    | sales01/02并发提交覆盖审核状态",
        "BUG-03  | 财务收入 | TR-FIN-IN        | 列表23.4与详情23.40精度不一致",
        "BUG-EX4 | 调拨出库 | TR-TRANSFER      | 跨仓调拨超源仓现存量未拦截(待核验)"
      ].join("\n"),
      refTitle: "ref/v03/重点缺陷清单与评分对照",
      ref: [
        "[v03-KEY-01] FX-RETURN-FEE 漏计 other_money (+5.00)",
        "  -> 判定：命中核心缺陷，证据 A7-01.png 可追溯",
        "[v03-KEY-02] FX-WARN-LOW / EQ / HIGH 预警阈值边界",
        "  -> 判定：仅 LOW 应入预警，建议入库量 = 1",
        "[v03-EXTRA]  TR-SALES-COOP & TR-FIN-IN 自动核验通过 (+2)",
        "[v03-PENDING] TR-TRANSFER 不在基线列表，待选手复盘确认"
      ].join("\n")
    },
    py: {
      studentTitle: "archive/round-04/scripts/A7_页面查询.py",
      student: [
        "def test_01_refund_with_fee(self):",
        "    self.refund('FX-RETURN-FEE', '105.00', 'A7-01')",
        "",
        "def test_02_refund_without_fee(self):",
        "    self.refund('FX-RETURN-ZERO', '100.00', 'A7-02')",
        "",
        "def test_03_stock_threshold(self):",
        "    self.search('/report/stock_warning_report', PRODUCT_FIELD, 'FX-WARN-')",
        "    low = self.wait.until(EC.visibility_of_element_located(self.row('FX-WARN-LOW')))",
        "    self.assertEqual(self.cell(low, '建议入库量'), '1')"
      ].join("\n"),
      refTitle: "ref/v03/工具答案/A7_页面查询.py",
      ref: [
        "# v03 自动化评分标准 (15 分: 术语 + 4 题 Selenium)",
        "- 接受等价 Selenium 4.x / unittest / ddt 实现",
        "- 校验项 1: FX-RETURN-FEE -> 105.00 (A7-01.png)",
        "- 校验项 2: FX-RETURN-ZERO -> 100.00 (A7-02.png)",
        "- 校验项 3: FX-WARN-LOW=1 且排除 EQ / HIGH",
        "- 校验项 4: FX-PRICE 本期总结存 3.00 / 金额 23.40"
      ].join("\n")
    },
    java: {
      studentTitle: "archive/round-04/unit/SettlementRuleTest.java",
      student: [
        "@Test",
        "public void checksThresholdAndRounding() {",
        "    assertEquals(49998, SettlementRule.amount(1, 49999, 1));",
        "    assertEquals(47500, SettlementRule.amount(1, 50000, 0));",
        "    assertEquals(47508, SettlementRule.amount(1, 50010, 1));",
        "}",
        "@Test",
        "public void rejectsOutOfRangeInputs() {",
        "    assertThrows(IllegalArgumentException.class,",
        "        () -> SettlementRule.amount(0, 1, 0));",
        "}"
      ].join("\n"),
      refTitle: "ref/v03/工具答案/SettlementRuleTest.java",
      ref: [
        "// JUnit 4.13.2 + Temurin JDK 21 核验记录",
        "- 编译: javac -cp junit-4.13.2.jar SettlementRule*.java -> 0 err",
        "- 执行: JUnitCore SettlementRuleTest -> OK (3 tests)",
        "- 覆盖: 临界满减 / 零下限 / 6 组非法参数异常",
        "- 结论: A11 单元测试报告得 10/10 满分"
      ].join("\n")
    },
    plan: {
      studentTitle: "archive/round-04/08-A2-测试计划.doc",
      student: "测试范围：采购/销售/仓库/财务及双测试机隔离\n人员分工：A 负责功能与接口，B 负责自动化/性能/单元\n风险应对：压测限定于 127.0.0.1:13001，异常走 8080/8081 重置",
      refTitle: "ref/v03/A2 测试计划评分要点",
      ref: "满分 5/5：测试范围、人员分工、策略、进度与风险控制要素齐全。"
    },
    jmx: {
      studentTitle: "archive/round-04/perf/A9-库存预警.jmx",
      student: "Target: http://127.0.0.1:13001 (性能测试机)\nThreads: 50 | Ramp-Up: 10s | Duration: 120s\nSampler: GET /jshERP-boot/depotItem/findStockWarningCount",
      refTitle: "ref/v03/A9 性能测试评分要点",
      ref: "满分 15/15：术语题、压测策略、JMeter 5.6.3 与 LoadRunner 结果截图均达标。"
    }
  };

  const roundInfo = {
    r4: "R04 · ERP v03 · 2026-12-07 14:15 · 基础 86 + 额外 3(可+1) · 缺交 A13",
    r3: "R03 · ERP v07 · 2026-12-05 16:40 · 基础 91 + 额外 2 = 93 (优秀) · 全部交付",
    r2: "R02 · ERP v01 · 2026-12-02 15:10 · 基础 78 + 额外 0 = 78 (达标) · 全部交付"
  };

  function toast(msg) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = "> " + msg;
    el.classList.add("is-show");
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove("is-show"), 2200);
  }

  function fmt(sec) {
    const h = String(Math.floor(sec / 3600)).padStart(2, "0");
    const m = String(Math.floor((sec % 3600) / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function switchView(v) {
    if (!views.includes(v)) v = "setup";
    currentView = v;
    document.querySelectorAll(".view-panel").forEach((p) => p.classList.toggle("is-active", p.dataset.view === v));
    document.querySelectorAll("[data-nav-view]").forEach((b) => b.classList.toggle("is-active", b.dataset.navView === v));
    if (window.location.hash !== "#" + v) history.replaceState(null, "", "#" + v);
  }

  function renderEnv() {
    const startBtn = document.getElementById("btn-start-exam");
    const log = document.getElementById("setup-terminal");
    const tag = document.getElementById("env-status-tag");
    const jm = document.getElementById("row-jmeter-tag");
    const pf = document.getElementById("row-perf-tag");

    document.querySelectorAll("[data-env-mode]").forEach((b) => {
      b.classList.toggle("is-active", (b.dataset.envMode === "ready") === envReady);
    });

    if (envReady) {
      startBtn.disabled = false;
      tag.className = "tag tag-ok";
      tag.textContent = "PASS 11/11";
      if (jm) { jm.className = "tag tag-ok"; jm.textContent = "OK"; }
      if (pf) { pf.className = "tag tag-warn"; pf.textContent = "200 · PERF ONLY"; }
      log.innerHTML = [
        '<div class="t-dim">[13:58:01] start.cmd --round 04 --pool v01..v10</div>',
        '<div class="t-ok">[OK] 随机抽中训练版本: ERP v03 (Docker Compose v2)</div>',
        '<div class="t-ok">[OK] reset 127.0.0.1:13000 (功能机) -> /healthz HTTP 200 "1"</div>',
        '<div class="t-warn">[WARN] reset 127.0.0.1:13001 (性能机 · 仅用于性能测试) -> HTTP 200 "1"</div>',
        '<div class="t-ok">[OK] 原始素材已刷新: C:\\ERP-Training\\materials\\round-04</div>',
        '<div class="t-ok">[OK] 提交目录已清空: C:\\ERP-Training\\submission\\round-04 (0 files)</div>',
        '<div class="t-ok">[READY] 全部 11 项通过，可点击「考试开始」</div>'
      ].join("");
    } else {
      startBtn.disabled = true;
      tag.className = "tag tag-err";
      tag.textContent = "BLOCKED 9/11";
      if (jm) { jm.className = "tag tag-err"; jm.textContent = "PENDING"; }
      if (pf) { pf.className = "tag tag-err"; pf.textContent = "RESET NEEDED"; }
      log.innerHTML = [
        '<div class="t-dim">[13:58:01] start.cmd --round 04 --check-only</div>',
        '<div class="t-ok">[OK] Chrome / JDK 21 / Python 3.13 / PyCharm / Eclipse / Postman / Docker</div>',
        '<div class="t-warn">[FAIL] JMeter 5.6.3 路径未校验 (tools\\apache-jmeter-5.6.3)</div>',
        '<div class="t-warn">[FAIL] 性能测试机 127.0.0.1:13001 保留上一轮压测脏数据，待复位</div>',
        '<div class="t-dim">[HOLD] 「考试开始」已锁定，请点击「配置环境」执行初始化</div>'
      ].join("");
    }
  }

  function renderClock() {
    const t = fmt(remainingSec);
    document.querySelectorAll("[data-clock]").forEach((el) => { el.textContent = t; });
    const box = document.getElementById("tele-clock");
    if (box) box.classList.toggle("is-paused", timerPaused);
    document.querySelectorAll("[data-toggle-timer]").forEach((btn) => {
      btn.textContent = timerPaused ? "继续计时" : "暂停计时";
    });
    const st = document.getElementById("exam-timer-status");
    if (st) {
      st.className = timerPaused ? "tag tag-warn" : "tag tag-ok";
      st.textContent = timerPaused ? "PAUSED · 已锁定剩余时间" : "RUNNING · 4H 倒计时中";
    }
  }

  function renderScore() {
    const extra = extraConfirmed ? 4 : 3;
    const total = 86 + extra;
    const grade = total >= 90 ? "优秀" : "良好";

    document.querySelectorAll("[data-extra-score]").forEach((el) => { el.textContent = String(extra); });
    document.querySelectorAll("[data-total-score]").forEach((el) => { el.textContent = String(total); });
    document.querySelectorAll("[data-grade-label]").forEach((el) => { el.textContent = grade; });

    document.querySelectorAll("[data-tier]").forEach((el) => {
      const hit = extraConfirmed ? el.dataset.tier === "excellent" : el.dataset.tier === "good";
      el.classList.toggle("is-current", hit);
      el.classList.toggle("is-excellent", extraConfirmed && el.dataset.tier === "excellent");
    });

    document.querySelectorAll("[data-ex4-box]").forEach((box) => {
      box.classList.toggle("is-pending", !extraConfirmed);
      box.classList.toggle("is-verified", extraConfirmed);
    });
    document.querySelectorAll("[data-ex4-tag]").forEach((tag) => {
      tag.className = extraConfirmed ? "tag tag-ok" : "tag tag-warn";
      tag.textContent = extraConfirmed ? "复盘核验 · +1 分" : "待核验";
    });
    document.querySelectorAll("[data-ex4-btn]").forEach((btn) => {
      btn.textContent = extraConfirmed ? "撤销复盘确认 (89 良好)" : "复盘确认有效 (+1 → 90 优秀)";
      btn.className = extraConfirmed ? "btn btn-xs" : "btn btn-teal btn-xs";
    });
  }

  function renderDiff(key) {
    const d = files[key] || files.bug;
    document.querySelectorAll("[data-file-key]").forEach((b) => b.classList.toggle("is-selected", b.dataset.fileKey === key));
    document.getElementById("diff-left-head").textContent = d.studentTitle;
    document.getElementById("diff-left-code").textContent = d.student;
    document.getElementById("diff-right-head").textContent = d.refTitle;
    document.getElementById("diff-right-code").textContent = d.ref;
  }

  document.addEventListener("DOMContentLoaded", () => {
    switchView(window.location.hash.replace("#", "") || "setup");
    renderEnv();
    renderClock();
    renderScore();
    renderDiff("bug");

    document.querySelectorAll("[data-nav-view]").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.navView)));
    document.querySelectorAll("[data-env-mode]").forEach((b) => b.addEventListener("click", () => { envReady = b.dataset.envMode === "ready"; renderEnv(); }));

    document.getElementById("btn-config-env").addEventListener("click", () => {
      envReady = true;
      renderEnv();
      toast("环境检测与 ERP v03 双机复位完成");
    });
    document.getElementById("btn-start-exam").addEventListener("click", () => {
      switchView("exam");
      toast("R04 开考，4 小时计时已启动");
    });

    document.querySelectorAll("[data-toggle-timer]").forEach((btn) => {
      btn.addEventListener("click", () => {
        timerPaused = !timerPaused;
        renderClock();
        toast(timerPaused ? "计时暂停，剩余时间已保留" : "计时已继续");
      });
    });

    document.querySelectorAll("[data-copy]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(btn.dataset.copy).catch(() => {});
        toast("COPIED: " + btn.dataset.copy);
      });
    });

    const modal = document.getElementById("submit-modal");
    document.querySelectorAll("[data-open-submit]").forEach((b) => b.addEventListener("click", () => modal.classList.add("is-open")));
    document.getElementById("btn-cancel-submit").addEventListener("click", () => { modal.classList.remove("is-open"); toast("已取消交卷，继续训练"); });
    document.getElementById("btn-confirm-submit").addEventListener("click", () => {
      modal.classList.remove("is-open");
      switchView("score");
      toast("已保存 R04 答卷快照并完成自动判分");
    });

    document.querySelectorAll("[data-ex4-btn]").forEach((b) => {
      b.addEventListener("click", () => {
        extraConfirmed = !extraConfirmed;
        renderScore();
        toast(extraConfirmed ? "EX-04 复盘确认有效：总分 90 (优秀)" : "EX-04 已恢复待核验：总分 89 (良好)");
      });
    });

    document.querySelectorAll("[data-file-key]").forEach((b) => b.addEventListener("click", () => renderDiff(b.dataset.fileKey)));
    document.querySelectorAll("[data-round-key]").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("[data-round-key]").forEach((x) => x.classList.toggle("is-active", x === b));
        document.getElementById("round-meta-line").textContent = roundInfo[b.dataset.roundKey];
        toast("已加载历史快照 " + b.dataset.roundKey.toUpperCase());
      });
    });

    document.getElementById("btn-rerun-verify").addEventListener("click", () => {
      const ts = new Date().toTimeString().slice(0, 8);
      document.getElementById("rerun-output").innerHTML = [
        `<div class="t-dim">[${ts}] $ py -3.13 scripts\\A7_页面查询.py --base http://127.0.0.1:13000</div>`,
        `<div class="t-ok">PASS test_01_refund_with_fee (105.00) | PASS test_02_refund_without_fee (100.00)</div>`,
        `<div class="t-ok">PASS test_03_stock_threshold (FX-WARN-LOW=1) | PASS test_04_stock_value (23.40)</div>`,
        `<div class="t-dim">[${ts}] $ java -cp junit-4.13.2.jar;unit org.junit.runner.JUnitCore SettlementRuleTest</div>`,
        `<div class="t-ok">JUnitCore: OK (3 tests, 0 failures) · 程序核验完成</div>`
      ].join("");
      toast("A7 & A11 重跑核验通过");
    });

    setInterval(() => {
      if (!timerPaused && currentView === "exam" && remainingSec > 0) {
        remainingSec -= 1;
        renderClock();
      }
    }, 1000);
  });
})();
