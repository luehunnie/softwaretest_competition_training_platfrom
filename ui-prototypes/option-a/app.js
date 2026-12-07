(function () {
  const views = ["setup", "exam", "score", "review"];
  let currentView = "setup";
  let envReady = true;
  let remainingSec = 3 * 3600 + 42 * 60 + 18;
  let timerPaused = false;
  let extraConfirmed = false;

  const sampleFiles = {
    bug: {
      title: "08-A4-Bug清单.xls（节选）",
      student: [
        "BUG-01 | 采购退货 | FX-RETURN-FEE 待退金额未计入其他费用",
        "       | 实测 100.00，预期 105.00；截图：A7-01.png",
        "BUG-02 | 销售协作 | TR-SALES-COOP sales01/sales02 并发覆盖",
        "       | 后提交覆盖前序审核态；截图：TR-SALES-COOP-sales02.png",
        "BUG-03 | 财务收入 | TR-FIN-IN 列表 23.4 与详情 23.40 显示差异",
        "BUG-EX4| 调拨出库 | TR-TRANSFER 跨仓调拨未校验目标仓负库存"
      ].join("\n"),
      refTitle: "ERP v03 参考答案 · 重点缺陷对照",
      ref: [
        "[重点缺陷 #1] 采购退货费用漏计（FX-RETURN-FEE）",
        "  期望待退金额 105.00，当前版本存在漏算 other_money 缺陷。",
        "[重点缺陷 #2] 销售订单双专员并发编辑冲突（TR-SALES-COOP）",
        "  已纳入自动核验额外/重点规则库。",
        "[重点缺陷 #3] 库存预警阈值边界（FX-WARN-LOW / EQ / HIGH）",
        "  仅 FX-WARN-LOW 应出现在预警列表，建议入库量 = 1。"
      ].join("\n")
    },
    py: {
      title: "scripts/A7_页面查询.py（答卷源码）",
      student: [
        "class ErpGuiTests(unittest.TestCase):",
        "    def test_01_refund_with_fee(self):",
        "        self.refund('FX-RETURN-FEE', '105.00', 'A7-01')",
        "",
        "    def test_02_refund_without_fee(self):",
        "        self.refund('FX-RETURN-ZERO', '100.00', 'A7-02')",
        "",
        "    def test_03_stock_threshold(self):",
        "        self.search('/report/stock_warning_report', PRODUCT_FIELD, 'FX-WARN-')",
        "        self.assertEqual(self.cell(low, '建议入库量'), '1')"
      ].join("\n"),
      refTitle: "ERP v03 参考答案 · A7_页面查询.py",
      ref: [
        "# 参考实现要点（4 题 Selenium 均支持等价写法）",
        "1. 采购退货含费用：单号 FX-RETURN-FEE -> 待退金额 105.00",
        "2. 采购退货无费用：单号 FX-RETURN-ZERO -> 待退金额 100.00",
        "3. 库存预警边界：仅 FX-WARN-LOW 命中，排除 EQ / HIGH",
        "4. 进销存统计：FX-PRICE 本期总结存 3.00，总结存金额 23.40",
        "核验结果：4/4 断言通过，截图证据 A7-01~04.png 完整。"
      ].join("\n")
    },
    java: {
      title: "unit/SettlementRuleTest.java（答卷源码）",
      student: [
        "public class SettlementRuleTest {",
        "  @Test public void checksThresholdAndRounding() {",
        "    assertEquals(49998, SettlementRule.amount(1, 49999, 1));",
        "    assertEquals(47500, SettlementRule.amount(1, 50000, 0));",
        "    assertEquals(47508, SettlementRule.amount(1, 50010, 1));",
        "  }",
        "  @Test public void rejectsOutOfRangeInputs() {",
        "    assertThrows(IllegalArgumentException.class,",
        "      () -> SettlementRule.amount(0, 1, 0));",
        "  }",
        "}"
      ].join("\n"),
      refTitle: "ERP v03 参考答案 · SettlementRuleTest.java",
      ref: [
        "// JUnit 4.13.2 + Temurin JDK 21 核验标准",
        "- 覆盖满减临界值 49999 / 50000 / 50010 与舍入规则",
        "- 覆盖归零下限与边界极值 (100, 100000, 10000000)",
        "- 覆盖 6 组非法入参抛出 IllegalArgumentException",
        "自动核验：javac + org.junit.runner.JUnitCore 全部通过。"
      ].join("\n")
    },
    plan: {
      title: "08-A2-测试计划.doc（节选）",
      student: "测试范围：采购/销售/仓库/财务四模块及双机隔离策略\n两人分工：成员A负责功能+接口，成员B负责自动化+性能+单元\n风险控制：性能压测严格隔离至 127.0.0.1:13001",
      refTitle: "ERP v03 参考答案 · A2 评分要点",
      ref: "满分 5 分：测试范围、人员分工、测试策略、进度安排与风险预案完整，表述清晰无遗漏。"
    },
    cases: {
      title: "08-A3-测试用例.xls（节选）",
      student: "TC-01 采购退货含其他费用(FX-RETURN-FEE) -> 预期待退 105.00\nTC-02 库存安全阈值边界(FX-WARN-LOW/EQ/HIGH)\nTC-03 多账号并发审核销售单(TR-SALES-COOP)",
      refTitle: "ERP v03 参考答案 · A3 评分要点",
      ref: "得分 14/15：核心需求与重点用例均覆盖，1 条边界值预期结果表述略简，扣 1 分。"
    },
    jmx: {
      title: "perf/A9-库存预警.jmx（摘要）",
      student: "目标主机：http://127.0.0.1:13001（仅性能测试机）\n并发线程：50 线程 / Ramp-Up 10s / 持续 120s\n接口：/jshERP-boot/depotItem/findStockWarningCount",
      refTitle: "ERP v03 参考答案 · A9 性能评分要点",
      ref: "满分 15/15：术语题全对，JMeter 5.6.3 与 LoadRunner 压测配置、响应时间及吞吐量证据齐全。"
    }
  };

  const rounds = {
    r4: {
      label: "第 4 轮（当前）",
      ver: "ERP v03",
      date: "2026-12-07 14:15",
      note: "缺交 A13 接口测试报告 · 含 1 项待核验额外缺陷"
    },
    r3: {
      label: "第 3 轮",
      ver: "ERP v07",
      date: "2026-12-05 16:40",
      note: "8 份交付完整 · 总分 93 分（优秀）· 额外分 2 分"
    },
    r2: {
      label: "第 2 轮",
      ver: "ERP v01",
      date: "2026-12-02 15:10",
      note: "8 份交付完整 · 总分 78 分（达标）· 额外分 0 分"
    }
  };

  function showToast(msg) {
    const t = document.getElementById("toast");
    if (!t) return;
    t.textContent = msg;
    t.classList.add("is-show");
    clearTimeout(t._timer);
    t._timer = setTimeout(() => t.classList.remove("is-show"), 2200);
  }

  function formatClock(sec) {
    const h = String(Math.floor(sec / 3600)).padStart(2, "0");
    const m = String(Math.floor((sec % 3600) / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  function switchView(view) {
    if (!views.includes(view)) view = "setup";
    currentView = view;
    document.querySelectorAll(".view-panel").forEach((el) => {
      el.classList.toggle("is-active", el.dataset.view === view);
    });
    const idx = views.indexOf(view);
    document.querySelectorAll("[data-nav-view]").forEach((btn) => {
      const bIdx = views.indexOf(btn.dataset.navView);
      btn.classList.toggle("is-active", btn.dataset.navView === view);
      btn.classList.toggle("is-done", bIdx < idx);
    });
    if (window.location.hash !== "#" + view) {
      history.replaceState(null, "", "#" + view);
    }
  }

  function renderEnvState() {
    const startBtn = document.getElementById("btn-start-exam");
    const note = document.getElementById("readiness-note");
    const badge = document.getElementById("env-overall-badge");
    const jmeterStatus = document.getElementById("tool-jmeter-status");
    const perfStatus = document.getElementById("tool-perf-status");

    document.querySelectorAll("[data-env-mode]").forEach((b) => {
      b.classList.toggle("is-active", (b.dataset.envMode === "ready") === envReady);
    });

    if (envReady) {
      startBtn.disabled = false;
      badge.className = "badge badge-ok";
      badge.textContent = "11/11 项全部就绪";
      note.className = "readiness-note";
      note.textContent = "环境检测通过，功能机与性能机已复位至 ERP v03 初始快照，原始素材已刷新且提交目录为空，可点击「考试开始」。";
      if (jmeterStatus) { jmeterStatus.className = "badge badge-ok"; jmeterStatus.textContent = "已就绪"; }
      if (perfStatus) { perfStatus.className = "badge badge-warn"; perfStatus.textContent = "200 OK · 仅性能"; }
    } else {
      startBtn.disabled = true;
      badge.className = "badge badge-warn";
      badge.textContent = "9/11 项通过 · 待配置";
      note.className = "readiness-note is-blocked";
      note.textContent = "尚有 2 项未通过（JMeter 路径未校验、性能测试机未完成复位），请先点击「配置环境」完成后再开考。";
      if (jmeterStatus) { jmeterStatus.className = "badge badge-danger"; jmeterStatus.textContent = "待检测"; }
      if (perfStatus) { perfStatus.className = "badge badge-danger"; perfStatus.textContent = "待复位"; }
    }
  }

  function renderScores() {
    const extra = extraConfirmed ? 4 : 3;
    const total = 86 + extra;
    const grade = total >= 90 ? "优秀" : "良好";

    document.querySelectorAll("[data-extra-score]").forEach((el) => {
      el.textContent = String(extra);
    });
    document.querySelectorAll("[data-total-score]").forEach((el) => {
      el.textContent = String(total);
    });
    document.querySelectorAll("[data-grade-label]").forEach((el) => {
      el.textContent = grade;
      el.classList.toggle("is-excellent", extraConfirmed);
    });

    document.querySelectorAll("[data-tier]").forEach((cell) => {
      const isGood = cell.dataset.tier === "good";
      const isExc = cell.dataset.tier === "excellent";
      cell.classList.toggle("is-current", extraConfirmed ? isExc : isGood);
      cell.classList.toggle("is-excellent", extraConfirmed && isExc);
    });

    document.querySelectorAll("[data-ex4-card]").forEach((card) => {
      card.classList.toggle("is-pending", !extraConfirmed);
      card.classList.toggle("is-verified", extraConfirmed);
    });
    document.querySelectorAll("[data-ex4-badge]").forEach((b) => {
      b.className = extraConfirmed ? "badge badge-ok" : "badge badge-warn";
      b.textContent = extraConfirmed ? "复盘核验 · 已加 1 分" : "待核验";
    });
    document.querySelectorAll("[data-ex4-toggle]").forEach((btn) => {
      btn.textContent = extraConfirmed ? "撤销复盘确认（恢复 89 分良好）" : "复盘确认有效（+1 分 → 90 分优秀）";
      btn.className = extraConfirmed ? "btn btn-outline btn-sm" : "btn btn-teal btn-sm";
    });
  }

  function renderFileDiff(key) {
    const data = sampleFiles[key] || sampleFiles.bug;
    document.querySelectorAll("[data-file-key]").forEach((btn) => {
      btn.classList.toggle("is-selected", btn.dataset.fileKey === key);
    });
    const stTitle = document.getElementById("diff-student-title");
    const stCode = document.getElementById("diff-student-code");
    const rfTitle = document.getElementById("diff-ref-title");
    const rfCode = document.getElementById("diff-ref-code");
    if (stTitle) stTitle.textContent = data.title;
    if (stCode) stCode.textContent = data.student;
    if (rfTitle) rfTitle.textContent = data.refTitle;
    if (rfCode) rfCode.textContent = data.ref;
  }

  function renderClock() {
    const txt = formatClock(remainingSec);
    document.querySelectorAll("[data-clock]").forEach((el) => { el.textContent = txt; });
    const pill = document.getElementById("timer-state-pill");
    const btn = document.getElementById("btn-toggle-timer");
    if (pill) {
      pill.textContent = timerPaused ? "计时已暂停（保留剩余时间）" : "训练计时运行中";
      pill.classList.toggle("is-paused", timerPaused);
    }
    if (btn) {
      btn.textContent = timerPaused ? "继续计时" : "暂停计时";
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const initial = window.location.hash.replace("#", "") || "setup";
    switchView(initial);
    renderEnvState();
    renderScores();
    renderFileDiff("bug");
    renderClock();

    document.querySelectorAll("[data-nav-view]").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.navView));
    });

    document.querySelectorAll("[data-env-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        envReady = btn.dataset.envMode === "ready";
        renderEnvState();
      });
    });

    const configBtn = document.getElementById("btn-config-env");
    if (configBtn) {
      configBtn.addEventListener("click", () => {
        envReady = true;
        renderEnvState();
        showToast("已完成环境检测与 ERP v03 双机复位，可开始考试");
      });
    }

    const startBtn = document.getElementById("btn-start-exam");
    if (startBtn) {
      startBtn.addEventListener("click", () => {
        switchView("exam");
        showToast("第 4 轮训练已开考，4 小时倒计时启动");
      });
    }

    const toggleTimerBtn = document.getElementById("btn-toggle-timer");
    if (toggleTimerBtn) {
      toggleTimerBtn.addEventListener("click", () => {
        timerPaused = !timerPaused;
        renderClock();
        showToast(timerPaused ? "计时已暂停，剩余时间已锁定" : "计时已恢复");
      });
    }

    document.querySelectorAll("[data-copy]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.dataset.copy;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(val).catch(() => {});
        }
        showToast("已复制：" + val);
      });
    });

    document.querySelectorAll("[data-open-dir]").forEach((btn) => {
      btn.addEventListener("click", () => showToast("已在本地资源管理器打开：" + btn.dataset.openDir));
    });

    const modal = document.getElementById("submit-modal");
    const openModalBtn = document.getElementById("btn-open-submit");
    const cancelModalBtn = document.getElementById("btn-cancel-submit");
    const confirmModalBtn = document.getElementById("btn-confirm-submit");

    if (openModalBtn && modal) {
      openModalBtn.addEventListener("click", () => modal.classList.add("is-open"));
    }
    if (cancelModalBtn && modal) {
      cancelModalBtn.addEventListener("click", () => {
        modal.classList.remove("is-open");
        showToast("已取消交卷，可继续训练");
      });
    }
    if (confirmModalBtn && modal) {
      confirmModalBtn.addEventListener("click", () => {
        modal.classList.remove("is-open");
        switchView("score");
        showToast("答卷已按第 4 轮（ERP v03）归档并完成自动判分");
      });
    }

    document.querySelectorAll("[data-ex4-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => {
        extraConfirmed = !extraConfirmed;
        renderScores();
        showToast(extraConfirmed ? "复盘核验已确认：额外分 +1，总分升至 90 分（优秀）" : "已恢复为待核验状态（89 分 · 良好）");
      });
    });

    document.querySelectorAll("[data-file-key]").forEach((btn) => {
      btn.addEventListener("click", () => renderFileDiff(btn.dataset.fileKey));
    });

    document.querySelectorAll("[data-round-key]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const r = rounds[btn.dataset.roundKey];
        if (!r) return;
        document.querySelectorAll("[data-round-key]").forEach((b) => b.classList.toggle("is-active", b === btn));
        const banner = document.getElementById("review-round-summary");
        if (banner) banner.textContent = `${r.label} · ${r.ver} · 交卷时间 ${r.date} · ${r.note}`;
        showToast(`已切换至 ${r.label}（${r.ver}）历史答卷快照`);
      });
    });

    const rerunBtn = document.getElementById("btn-rerun-tests");
    const consoleOut = document.getElementById("rerun-console");
    if (rerunBtn && consoleOut) {
      rerunBtn.addEventListener("click", () => {
        const now = new Date();
        const ts = now.toTimeString().slice(0, 8);
        consoleOut.innerHTML = [
          `<div class="dim-line">[${ts}] &gt; py -3.13 scripts\\A7_页面查询.py --base http://127.0.0.1:13000</div>`,
          `<div class="ok-line">test_01_refund_with_fee (FX-RETURN-FEE=105.00) ... ok</div>`,
          `<div class="ok-line">test_02_refund_without_fee (FX-RETURN-ZERO=100.00) ... ok</div>`,
          `<div class="ok-line">test_03_stock_threshold (FX-WARN-LOW=1) ... ok</div>`,
          `<div class="ok-line">test_04_stock_value (FX-PRICE=23.40) ... ok  [4 passed in 17.8s]</div>`,
          `<div class="dim-line">[${ts}] &gt; java -cp junit-4.13.2.jar;unit org.junit.runner.JUnitCore SettlementRuleTest</div>`,
          `<div class="ok-line">OK (3 tests) · 已重新核验完毕，与交卷快照一致</div>`
        ].join("");
        showToast("已完成 A7 与 A11 程序重跑核验");
      });
    }

    setInterval(() => {
      if (!timerPaused && currentView === "exam" && remainingSec > 0) {
        remainingSec -= 1;
        renderClock();
      }
    }, 1000);
  });
})();
