(function () {
  const views = ["setup", "exam", "score", "review"];
  let currentView = "setup";
  let envReady = true;
  let remainingSec = 3 * 3600 + 42 * 60 + 18;
  let timerPaused = false;
  let extraConfirmed = false;
  let drawerOpen = false;

  const files = {
    bug: {
      sTitle: "08-A4-Bug清单.xls（交卷原件节选）",
      sCode: [
        "BUG-01 | 采购退货 | FX-RETURN-FEE 待退金额 100.00（预期 105.00）",
        "BUG-02 | 销售协作 | TR-SALES-COOP sales01/02 并发覆盖审核状态",
        "BUG-03 | 财务收入 | TR-FIN-IN 列表与详情小数精度显示差异",
        "BUG-EX4| 调拨出库 | TR-TRANSFER 跨仓调拨未校验源仓负库存（待核验）"
      ].join("\n"),
      rTitle: "ERP v03 参考答案 · 缺陷对照",
      rCode: [
        "• 重点缺陷 #1：FX-RETURN-FEE 漏算 other_money (+5.00)",
        "• 重点缺陷 #2：FX-WARN-LOW 预警边界，建议入库量 = 1",
        "• 自动核验额外分：TR-SALES-COOP (+1)、TR-FIN-IN (+1)",
        "• 复盘核验额外分：FX-RETURN-ZERO (+1)",
        "• 候选待核验：TR-TRANSFER 需复盘亲自复现后补记"
      ].join("\n")
    },
    py: {
      sTitle: "scripts/A7_页面查询.py（交卷源码）",
      sCode: [
        "def test_01_refund_with_fee(self):",
        "    self.refund('FX-RETURN-FEE', '105.00', 'A7-01')",
        "",
        "def test_02_refund_without_fee(self):",
        "    self.refund('FX-RETURN-ZERO', '100.00', 'A7-02')",
        "",
        "def test_03_stock_threshold(self):",
        "    self.search('/report/stock_warning_report', PRODUCT_FIELD, 'FX-WARN-')",
        "    self.assertEqual(self.cell(low, '建议入库量'), '1')"
      ].join("\n"),
      rTitle: "ERP v03 参考答案 · A7 Selenium 对照",
      rCode: [
        "# 四题 Selenium 接受不同等价实现，核验目标：",
        "1. FX-RETURN-FEE -> 待退金额 105.00（A7-01.png）",
        "2. FX-RETURN-ZERO -> 待退金额 100.00（A7-02.png）",
        "3. FX-WARN-LOW 建议入库量 1，排除 EQ 与 HIGH",
        "4. FX-PRICE 总结存 3.00 / 总结存金额 23.40"
      ].join("\n")
    },
    java: {
      sTitle: "unit/SettlementRuleTest.java（交卷源码）",
      sCode: [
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
      rTitle: "ERP v03 参考答案 · JUnit 4 核验标准",
      rCode: [
        "// Temurin JDK 21 + JUnit 4.13.2",
        "• 满减临界值 49999 / 50000 / 50010 全部通过",
        "• 归零下限与边界极值断言全部通过",
        "• 6 组非法参数抛出 IllegalArgumentException",
        "• A11 单元测试报告满分 10 / 10"
      ].join("\n")
    },
    plan: {
      sTitle: "08-A2-测试计划.doc（交卷原件节选）",
      sCode: "范围：采购/销售/仓库/财务及双测试机隔离策略\n分工：A 负责功能与接口，B 负责自动化/性能/单元\n风险：性能测试限定于 127.0.0.1:13001",
      rTitle: "ERP v03 参考答案 · A2 评分要点",
      rCode: "满分 5/5：测试范围、分工、策略、进度与风险预案完整。"
    },
    jmx: {
      sTitle: "perf/A9-库存预警.jmx（交卷原件摘要）",
      sCode: "目标主机：http://127.0.0.1:13001（仅性能测试机）\n并发策略：50 线程 / Ramp-Up 10s / 持续 120s\n压测接口：/jshERP-boot/depotItem/findStockWarningCount",
      rTitle: "ERP v03 参考答案 · A9 性能评分要点",
      rCode: "满分 15/15：术语题、JMeter 5.6.3 与 LoadRunner 压测证据齐全。"
    }
  };

  const rounds = {
    r4: "第 4 轮（当前）· ERP v03 · 2026-12-07 14:15 · 缺交 A13 接口测试报告",
    r3: "第 3 轮 · ERP v07 · 2026-12-05 16:40 · 93 分（优秀）· 全部交付",
    r2: "第 2 轮 · ERP v01 · 2026-12-02 15:10 · 78 分（达标）· 全部交付"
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

  function setDrawer(open) {
    drawerOpen = open;
    document.getElementById("env-drawer").classList.toggle("is-open", open);
    document.getElementById("drawer-scrim").classList.toggle("is-open", open);
    document.getElementById("btn-drawer-toggle").classList.toggle("is-open", open);
  }

  function switchView(v) {
    if (!views.includes(v)) v = "setup";
    currentView = v;
    document.querySelectorAll(".view-panel").forEach((el) => el.classList.toggle("is-active", el.dataset.view === v));
    document.querySelectorAll("[data-nav-view]").forEach((btn) => btn.classList.toggle("is-active", btn.dataset.navView === v));
    if (window.location.hash !== "#" + v && !(v === "exam" && window.location.hash === "#exam-drawer")) {
      history.replaceState(null, "", "#" + v);
    }
  }

  function renderEnv() {
    const startBtn = document.getElementById("btn-start-exam");
    const hint = document.getElementById("d-cta-hint");
    const jm = document.getElementById("d-jmeter-chip");
    const pf = document.getElementById("d-perf-chip");

    document.querySelectorAll("[data-env-mode]").forEach((b) => b.classList.toggle("is-active", (b.dataset.envMode === "ready") === envReady));

    if (envReady) {
      startBtn.disabled = false;
      hint.className = "cta-hint";
      hint.textContent = "全部 11 项环境与双机复位已就绪，可以开始第 4 轮考试。";
      if (jm) { jm.className = "chip chip-ok"; jm.textContent = "已就绪"; }
      if (pf) { pf.className = "chip chip-warn"; pf.textContent = "200 OK · 仅性能"; }
    } else {
      startBtn.disabled = true;
      hint.className = "cta-hint is-blocked";
      hint.textContent = "尚有 2 项未就绪（JMeter 与性能测试机复位），请先点击「配置环境」。";
      if (jm) { jm.className = "chip chip-err"; jm.textContent = "待检测"; }
      if (pf) { pf.className = "chip chip-err"; pf.textContent = "待复位"; }
    }
  }

  function renderClock() {
    const s = fmt(remainingSec);
    document.querySelectorAll("[data-clock]").forEach((el) => { el.textContent = s; });
    const mini = document.getElementById("d-mini-clock");
    const stage = document.getElementById("d-clock-stage");
    const st = document.getElementById("d-clock-status");
    if (mini) mini.classList.toggle("is-paused", timerPaused);
    if (stage) stage.classList.toggle("is-paused", timerPaused);
    if (st) {
      st.className = timerPaused ? "chip chip-warn" : "chip chip-ok";
      st.textContent = timerPaused ? "计时已暂停（保留当前剩余时间）" : "4 小时倒计时进行中";
    }
    document.querySelectorAll("[data-toggle-timer]").forEach((b) => { b.textContent = timerPaused ? "继续计时" : "暂停计时"; });
  }

  function renderScore() {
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

    document.querySelectorAll("[data-ex4-row]").forEach((r) => {
      r.classList.toggle("is-pending", !extraConfirmed);
      r.classList.toggle("is-verified", extraConfirmed);
    });
    document.querySelectorAll("[data-ex4-chip]").forEach((c) => {
      c.className = extraConfirmed ? "chip chip-ok" : "chip chip-warn";
      c.textContent = extraConfirmed ? "复盘核验 · +1 分" : "待核验";
    });
    document.querySelectorAll("[data-ex4-btn]").forEach((b) => {
      b.textContent = extraConfirmed ? "撤销复盘确认（恢复 89 分良好）" : "复盘确认有效（+1 分 → 90 分优秀）";
      b.className = extraConfirmed ? "btn btn-sm" : "btn btn-pine btn-sm";
    });
  }

  function renderDiff(key) {
    const d = files[key] || files.bug;
    document.querySelectorAll("[data-file-key]").forEach((b) => b.classList.toggle("is-selected", b.dataset.fileKey === key));
    document.getElementById("d-diff-s-head").textContent = d.sTitle;
    document.getElementById("d-diff-s-code").textContent = d.sCode;
    document.getElementById("d-diff-r-head").textContent = d.rTitle;
    document.getElementById("d-diff-r-code").textContent = d.rCode;
  }

  document.addEventListener("DOMContentLoaded", () => {
    const rawHash = window.location.hash.replace("#", "");
    if (rawHash === "exam-drawer") {
      switchView("exam");
      setDrawer(true);
    } else {
      switchView(rawHash || "setup");
    }
    renderEnv();
    renderClock();
    renderScore();
    renderDiff("bug");

    document.querySelectorAll("[data-nav-view]").forEach((b) => b.addEventListener("click", () => switchView(b.dataset.navView)));
    document.getElementById("btn-drawer-toggle").addEventListener("click", () => setDrawer(!drawerOpen));
    document.getElementById("btn-drawer-close").addEventListener("click", () => setDrawer(false));
    document.getElementById("drawer-scrim").addEventListener("click", () => setDrawer(false));
    document.querySelectorAll("[data-open-drawer]").forEach((b) => b.addEventListener("click", () => setDrawer(true)));

    document.querySelectorAll("[data-env-mode]").forEach((b) => b.addEventListener("click", () => { envReady = b.dataset.envMode === "ready"; renderEnv(); }));
    document.getElementById("btn-config-env").addEventListener("click", () => {
      envReady = true;
      renderEnv();
      toast("环境检测与 ERP v03 双机复位完成");
    });
    document.getElementById("btn-start-exam").addEventListener("click", () => {
      switchView("exam");
      toast("已进入考场主线，4 小时倒计时开始");
    });

    document.querySelectorAll("[data-toggle-timer]").forEach((b) => {
      b.addEventListener("click", () => {
        timerPaused = !timerPaused;
        renderClock();
        toast(timerPaused ? "倒计时已暂停" : "倒计时已恢复");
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
    document.getElementById("btn-cancel-submit").addEventListener("click", () => { modal.classList.remove("is-open"); toast("已取消交卷，可继续作答"); });
    document.getElementById("btn-confirm-submit").addEventListener("click", () => {
      modal.classList.remove("is-open");
      switchView("score");
      toast("答卷已归档并完成自动判分");
    });

    document.querySelectorAll("[data-ex4-btn]").forEach((b) => {
      b.addEventListener("click", () => {
        extraConfirmed = !extraConfirmed;
        renderScore();
        toast(extraConfirmed ? "复盘确认有效：总分升至 90 分（优秀）" : "已恢复待核验状态（89 分 · 良好）");
      });
    });

    document.querySelectorAll("[data-file-key]").forEach((b) => b.addEventListener("click", () => renderDiff(b.dataset.fileKey)));
    document.querySelectorAll("[data-round-key]").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("[data-round-key]").forEach((x) => x.classList.toggle("is-active", x === b));
        document.getElementById("d-round-desc").textContent = rounds[b.dataset.roundKey];
        toast("已切换历史轮次");
      });
    });

    document.getElementById("btn-rerun-d").addEventListener("click", () => {
      const ts = new Date().toTimeString().slice(0, 8);
      document.getElementById("d-run-log").textContent = [
        `[${ts}] py -3.13 scripts\\A7_页面查询.py --base http://127.0.0.1:13000`,
        `  ok  test_01_refund_with_fee (105.00)`,
        `  ok  test_02_refund_without_fee (100.00)`,
        `  ok  test_03_stock_threshold (FX-WARN-LOW=1)`,
        `  ok  test_04_stock_value (23.40) — 4 tests passed`,
        `[${ts}] java -cp junit-4.13.2.jar;unit org.junit.runner.JUnitCore SettlementRuleTest`,
        `  ok  OK (3 tests, 0 failures) — 重跑核验通过`
      ].join("\n");
      toast("已完成 A7 与 A11 重跑核验");
    });

    setInterval(() => {
      if (!timerPaused && currentView === "exam" && remainingSec > 0) {
        remainingSec -= 1;
        renderClock();
      }
    }, 1000);
  });
})();
