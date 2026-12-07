(function () {
  const views = ["setup", "exam", "score", "review"];
  let currentView = "setup";
  let envReady = true;
  let remainingSec = 3 * 3600 + 42 * 60 + 18;
  let timerPaused = false;
  let extraConfirmed = false;

  const files = {
    bug: {
      sTitle: "08-A4-Bug清单.xls",
      sBody: [
        "BUG-01 | 采购退货 | FX-RETURN-FEE 待退金额 100.00 (应为 105.00)",
        "BUG-02 | 销售协作 | TR-SALES-COOP sales01/02 并发覆盖状态",
        "BUG-03 | 财务收入 | TR-FIN-IN 列表与详情金额小数精度偏差",
        "BUG-EX4| 调拨出库 | TR-TRANSFER 跨仓调拨未校验负库存 (待核验)"
      ].join("\n"),
      rTitle: "v03 参考答案 · 缺陷对照",
      rBody: [
        "[重点#1] FX-RETURN-FEE 漏算 other_money (+5.00)",
        "[重点#2] FX-WARN-LOW 预警边界，建议入库量 = 1",
        "[额外#1] TR-SALES-COOP 并发冲突 (自动核验 +1)",
        "[额外#2] TR-FIN-IN 精度差异 (自动核验 +1)",
        "[候选项] TR-TRANSFER 需复盘亲自复现后补记"
      ].join("\n")
    },
    py: {
      sTitle: "scripts/A7_页面查询.py",
      sBody: [
        "def test_01_refund_with_fee(self):",
        "    self.refund('FX-RETURN-FEE', '105.00', 'A7-01')",
        "def test_02_refund_without_fee(self):",
        "    self.refund('FX-RETURN-ZERO', '100.00', 'A7-02')",
        "def test_03_stock_threshold(self):",
        "    self.search('/report/stock_warning_report', PRODUCT_FIELD, 'FX-WARN-')",
        "    self.assertEqual(self.cell(low, '建议入库量'), '1')"
      ].join("\n"),
      rTitle: "v03 参考答案 · A7 Selenium 核验标准",
      rBody: [
        "# 四题 Selenium 均接受等价实现",
        "1. FX-RETURN-FEE -> 105.00 (A7-01.png)",
        "2. FX-RETURN-ZERO -> 100.00 (A7-02.png)",
        "3. FX-WARN-LOW=1，排除 EQ/HIGH (A7-03.png)",
        "4. FX-PRICE 总结存 3.00 / 金额 23.40 (A7-04.png)"
      ].join("\n")
    },
    java: {
      sTitle: "unit/SettlementRuleTest.java",
      sBody: [
        "@Test public void checksThresholdAndRounding() {",
        "  assertEquals(49998, SettlementRule.amount(1, 49999, 1));",
        "  assertEquals(47500, SettlementRule.amount(1, 50000, 0));",
        "  assertEquals(47508, SettlementRule.amount(1, 50010, 1));",
        "}",
        "@Test public void rejectsOutOfRangeInputs() {",
        "  assertThrows(IllegalArgumentException.class,",
        "    () -> SettlementRule.amount(0, 1, 0));",
        "}"
      ].join("\n"),
      rTitle: "v03 参考答案 · JUnit 4 核验标准",
      rBody: [
        "// Temurin JDK 21 + JUnit 4.13.2",
        "- 满减临界 49999 / 50000 / 50010 全通过",
        "- 归零下限与边界极值全通过",
        "- 6 组非法入参均抛出 IllegalArgumentException",
        "- A11 得分：10 / 10"
      ].join("\n")
    },
    plan: {
      sTitle: "08-A2-测试计划.doc",
      sBody: "范围：采购/销售/仓库/财务 + 双测试机隔离\n分工：A 负责功能与接口，B 负责自动化/性能/单元\n风险：性能压测仅跑 127.0.0.1:13001",
      rTitle: "v03 参考答案 · A2 评分要点",
      rBody: "满分 5/5：范围、分工、策略、进度与风险均齐备。"
    },
    jmx: {
      sTitle: "perf/A9-库存预警.jmx",
      sBody: "Target: http://127.0.0.1:13001 (性能测试机)\nThreads: 50 | Ramp-Up: 10s | Duration: 120s\nSampler: /jshERP-boot/depotItem/findStockWarningCount",
      rTitle: "v03 参考答案 · A9 性能评分要点",
      rBody: "满分 15/15：JMeter 5.6.3 与 LoadRunner 压测截图及指标完整。"
    }
  };

  const rounds = {
    r4: "第 4 轮（当前）· ERP v03 · 2026-12-07 14:15 · 缺交 A13",
    r3: "第 3 轮 · ERP v07 · 2026-12-05 16:40 · 93 分（优秀）· 全交付",
    r2: "第 2 轮 · ERP v01 · 2026-12-02 15:10 · 78 分（达标）· 全交付"
  };

  function toast(msg) {
    const t = document.getElementById("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.add("is-show");
    clearTimeout(t._id);
    t._id = setTimeout(() => t.classList.remove("is-show"), 2200);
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
    document.querySelectorAll(".view-panel").forEach((el) => el.classList.toggle("is-active", el.dataset.view === v));
    document.querySelectorAll("[data-nav-view]").forEach((btn) => btn.classList.toggle("is-active", btn.dataset.navView === v));
    if (window.location.hash !== "#" + v) history.replaceState(null, "", "#" + v);
  }

  function renderEnv() {
    const startBtn = document.getElementById("btn-start-exam");
    const pill = document.getElementById("setup-overall-pill");
    const tip = document.getElementById("setup-gate-tip");
    const jm = document.getElementById("c-jmeter-pill");
    const pf = document.getElementById("c-perf-pill");

    document.querySelectorAll("[data-env-mode]").forEach((b) => b.classList.toggle("is-active", (b.dataset.envMode === "ready") === envReady));

    if (envReady) {
      startBtn.disabled = false;
      pill.className = "pill pill-ok";
      pill.textContent = "11/11 ALL GREEN";
      tip.textContent = "双机已复位至 ERP v03 初始快照，素材已刷新且提交目录为空，允许启动 4 小时赛程。";
      if (jm) { jm.className = "pill pill-ok"; jm.textContent = "ONLINE"; }
      if (pf) { pf.className = "pill pill-warn"; pf.textContent = "200 · 仅性能"; }
    } else {
      startBtn.disabled = true;
      pill.className = "pill pill-err";
      pill.textContent = "9/11 HOLD";
      tip.textContent = "JMeter 5.6.3 与性能机 13001 待复位，「考试开始」锁定中；请先执行「配置环境」。";
      if (jm) { jm.className = "pill pill-err"; jm.textContent = "PENDING"; }
      if (pf) { pf.className = "pill pill-err"; pf.textContent = "DIRTY"; }
    }
  }

  function renderClock() {
    const s = fmt(remainingSec);
    document.querySelectorAll("[data-clock]").forEach((el) => { el.textContent = s; });
    const mod = document.getElementById("hud-clock-module");
    const st = document.getElementById("hud-clock-state");
    if (mod) mod.classList.toggle("is-paused", timerPaused);
    if (st) st.textContent = timerPaused ? "PAUSED · 已冻结" : "LIVE · 4H 赛程";
    document.querySelectorAll("[data-toggle-timer]").forEach((b) => { b.textContent = timerPaused ? "继续计时" : "暂停计时"; });
  }

  function renderScores() {
    const extra = extraConfirmed ? 4 : 3;
    const total = 86 + extra;
    const grade = total >= 90 ? "优秀" : "良好";

    document.querySelectorAll("[data-extra-score]").forEach((el) => { el.textContent = String(extra); });
    document.querySelectorAll("[data-total-score]").forEach((el) => { el.textContent = String(total); });
    document.querySelectorAll("[data-grade-label]").forEach((el) => {
      el.textContent = grade;
      el.classList.toggle("is-excellent", extraConfirmed);
    });

    document.querySelectorAll("[data-tier]").forEach((el) => {
      const hit = extraConfirmed ? el.dataset.tier === "excellent" : el.dataset.tier === "good";
      el.classList.toggle("is-current", hit);
      el.classList.toggle("is-excellent", extraConfirmed && el.dataset.tier === "excellent");
    });

    document.querySelectorAll("[data-ex4-card]").forEach((c) => {
      c.classList.toggle("is-pending", !extraConfirmed);
      c.classList.toggle("is-verified", extraConfirmed);
    });
    document.querySelectorAll("[data-ex4-pill]").forEach((p) => {
      p.className = extraConfirmed ? "pill pill-ok" : "pill pill-warn";
      p.textContent = extraConfirmed ? "复盘核验 · +1 分" : "待核验";
    });
    document.querySelectorAll("[data-ex4-btn]").forEach((b) => {
      b.textContent = extraConfirmed ? "撤销复盘确认 (89 良好)" : "复盘确认有效 (+1 → 90 优秀)";
      b.className = extraConfirmed ? "btn btn-sm" : "btn btn-ok btn-sm";
    });
  }

  function renderDiff(key) {
    const d = files[key] || files.bug;
    document.querySelectorAll("[data-file-key]").forEach((b) => b.classList.toggle("is-selected", b.dataset.fileKey === key));
    document.getElementById("c-diff-s-title").textContent = d.sTitle;
    document.getElementById("c-diff-s-code").textContent = d.sBody;
    document.getElementById("c-diff-r-title").textContent = d.rTitle;
    document.getElementById("c-diff-r-code").textContent = d.rBody;
  }

  document.addEventListener("DOMContentLoaded", () => {
    switchView(window.location.hash.replace("#", "") || "setup");
    renderEnv();
    renderClock();
    renderScores();
    renderDiff("bug");

    document.querySelectorAll("[data-nav-view]").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.navView)));
    document.querySelectorAll("[data-env-mode]").forEach((b) => b.addEventListener("click", () => { envReady = b.dataset.envMode === "ready"; renderEnv(); }));

    document.getElementById("btn-config-env").addEventListener("click", () => {
      envReady = true;
      renderEnv();
      toast("环境检测通过，ERP v03 双测试机复位完成");
    });
    document.getElementById("btn-start-exam").addEventListener("click", () => {
      switchView("exam");
      toast("已进入赛场工作台，4 小时倒计时启动");
    });

    document.querySelectorAll("[data-toggle-timer]").forEach((b) => {
      b.addEventListener("click", () => {
        timerPaused = !timerPaused;
        renderClock();
        toast(timerPaused ? "倒计时已暂停并锁定剩余时间" : "倒计时继续运行");
      });
    });

    document.querySelectorAll("[data-copy]").forEach((b) => {
      b.addEventListener("click", () => {
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(b.dataset.copy).catch(() => {});
        toast("已复制：" + b.dataset.copy);
      });
    });

    const modal = document.getElementById("submit-modal");
    document.querySelectorAll("[data-open-submit]").forEach((b) => b.addEventListener("click", () => modal.classList.add("is-open")));
    document.getElementById("btn-cancel-submit").addEventListener("click", () => { modal.classList.remove("is-open"); toast("已取消交卷，返回赛场继续训练"); });
    document.getElementById("btn-confirm-submit").addEventListener("click", () => {
      modal.classList.remove("is-open");
      switchView("score");
      toast("第 4 轮（ERP v03）交卷归档成功，已生成成绩单");
    });

    document.querySelectorAll("[data-ex4-btn]").forEach((b) => {
      b.addEventListener("click", () => {
        extraConfirmed = !extraConfirmed;
        renderScores();
        toast(extraConfirmed ? "复盘核验有效：额外分 +1，总分升至 90（优秀）" : "已恢复待核验状态（89 分 · 良好）");
      });
    });

    document.querySelectorAll("[data-file-key]").forEach((b) => b.addEventListener("click", () => renderDiff(b.dataset.fileKey)));
    document.querySelectorAll("[data-round-key]").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("[data-round-key]").forEach((x) => x.classList.toggle("is-active", x === b));
        document.getElementById("c-round-banner").textContent = rounds[b.dataset.roundKey];
        toast("已切换历史轮次：" + b.dataset.roundKey.toUpperCase());
      });
    });

    document.getElementById("btn-rerun-c").addEventListener("click", () => {
      const ts = new Date().toTimeString().slice(0, 8);
      document.getElementById("c-rerun-log").textContent = [
        `[${ts}] py -3.13 scripts\\A7_页面查询.py --base http://127.0.0.1:13000`,
        `  ✓ test_01_refund_with_fee (105.00)  ✓ test_02_refund_without_fee (100.00)`,
        `  ✓ test_03_stock_threshold (LOW=1)   ✓ test_04_stock_value (23.40) [4/4 OK]`,
        `[${ts}] java -cp junit-4.13.2.jar;unit org.junit.runner.JUnitCore SettlementRuleTest`,
        `  ✓ OK (3 tests, 0 failures) — 重跑结果与自动判分完全一致`
      ].join("\n");
      toast("重跑 A7 与 A11 核验通过");
    });

    setInterval(() => {
      if (!timerPaused && currentView === "exam" && remainingSec > 0) {
        remainingSec -= 1;
        renderClock();
      }
    }, 1000);
  });
})();
