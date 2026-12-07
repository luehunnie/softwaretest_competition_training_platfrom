(function () {
  const views = ["setup", "exam", "score", "review"];
  let currentView = "setup";
  let envReady = true;
  let remainingSec = 3 * 3600 + 42 * 60 + 18;
  let timerPaused = false;
  let extraConfirmed = false;
  let previewScore = null;
  let activeRoundId = "r10";
  let activeFileKey = "plan";

  const TIERS = [
    { key: "warm", min: -Infinity, max: 20, name: "刚进考场热身", desc: "离三等奖就差临门一脚", cls: "tier-warm", badge: "badge-warn" },
    { key: "bronze", min: 20, max: 30, name: "三等奖已锁单", desc: "奖状已在路上，再冲二等", cls: "tier-bronze", badge: "badge-warn" },
    { key: "silver", min: 30, max: 40, name: "二等奖稳拿捏", desc: "实力在线，离一等一步之遥", cls: "tier-silver", badge: "badge-navy" },
    { key: "gold", min: 40, max: 60, name: "一等奖扛把子", desc: "实打实一等奖水平，已经很强", cls: "tier-gold", badge: "badge-navy" },
    { key: "ace", min: 60, max: 90, name: "考场乱杀选手", desc: "断层领跑，裁判直呼内行", cls: "tier-a", badge: "badge-navy" },
    { key: "master", min: 90, max: 100.0001, name: "测试界扫地僧", desc: "满分边缘游走，妥妥天花板", cls: "tier-s", badge: "badge-ok" },
    { key: "boss", min: 100.0001, max: Infinity, name: "超满分大魔王", desc: "把出题人藏的 Bug 全揪出来了", cls: "tier-ss", badge: "badge-ok" }
  ];

  function getTier(score) {
    for (const t of TIERS) {
      if (score >= t.min && score < t.max) return t;
    }
    return TIERS[TIERS.length - 1];
  }

  const HISTORY_ROUNDS = [
    { id: "r10", num: "第 10 轮", ver: "ERP v03", date: "2026-12-07 14:15", score: 89, note: "缺交 A13 · 含 1 项待核验额外缺陷", current: true },
    { id: "r9",  num: "第 9 轮",  ver: "ERP v07", date: "2026-12-05 16:40", score: 102, note: "8 份交付齐全 · 额外分 +4 分" },
    { id: "r8",  num: "第 8 轮",  ver: "ERP v01", date: "2026-12-03 15:20", score: 94,  note: "8 份交付齐全 · 额外分 +2 分" },
    { id: "r7",  num: "第 7 轮",  ver: "ERP v05", date: "2026-12-01 11:05", score: 76,  note: "8 份交付齐全 · 自动化 1 题超时" },
    { id: "r6",  num: "第 6 轮",  ver: "ERP v09", date: "2026-11-28 16:10", score: 54,  note: "功能与性能稳健 · 单元部分未完成" },
    { id: "r5",  num: "第 5 轮",  ver: "ERP v02", date: "2026-11-26 14:30", score: 45,  note: "已达一等奖水平 · 需补齐接口断言" },
    { id: "r4",  num: "第 4 轮",  ver: "ERP v08", date: "2026-11-23 17:00", score: 36,  note: "用例与 Bug 规范较好 · 自动化待提速" },
    { id: "r3",  num: "第 3 轮",  ver: "ERP v04", date: "2026-11-20 15:45", score: 26,  note: "完成功能主线与基础计划" },
    { id: "r2",  num: "第 2 轮",  ver: "ERP v06", date: "2026-11-18 10:25", score: 21,  note: "首次独立跑通功能与接口流程" },
    { id: "r1",  num: "第 1 轮",  ver: "ERP v10", date: "2026-11-15 16:50", score: 16,  note: "环境熟悉轮次 · 初步探索 ERP 业务" }
  ];

  /* Dual-pane Word Document & Syntax Code Datasets */
  function buildDocPlanStudent() {
    return `
      <div class="doc-sheet">
        <div class="doc-title-block">
          <h4>08-A2 华夏 ERP 系统测试计划</h4>
          <span>选手提交文档 · 第 10 轮 · ERP v03 · 2026-12-07</span>
        </div>
        <div class="doc-h">一、测试目标与双机范围</div>
        <p class="doc-p">4 小时内协同完成华夏 ERP（v03）功能、自动化、性能、单元与接口测试。功能机地址 <code>http://127.0.10.1:13000</code>，性能机地址 <code>http://127.0.20.1:13000</code>（仅用于压测），基准单据日 <code>2026-11-25</code>。</p>

        <div class="doc-h">二、测试风险识别与应对措施</div>
        <div class="doc-deduct-block">
          <div class="orig-text">暂无特殊风险，按计划依次推进即可。</div>
          <div class="deduct-callout">
            <span class="deduct-pts">-1.0 分</span>
            <span><strong>扣分依据（A2 风险与预案缺失）：</strong>未识别并发写入污染、双机混用及检索未覆盖基准日 <code>2026-11-25</code> 等核心风险，也未给出通过 <code>127.0.10.1:8080</code> / <code>127.0.20.1:8080</code> 复位 ERP 与留证回退策略。</span>
          </div>
        </div>

        <div class="doc-h">三、人员分工与进度安排</div>
        <table class="doc-table">
          <thead>
            <tr><th>成员</th><th>负责任务</th><th>时间窗口</th><th>核心交付物</th></tr>
          </thead>
          <tbody>
            <tr><td>成员 A</td><td>需求分析、功能用例编写、多角色缺陷探索、接口测试</td><td>00:00–03:30</td><td>A2 / A3 / A4 / A5 / A13</td></tr>
            <tr><td>成员 B</td><td>Selenium 4 自动化脚本、JMeter/LR 压测、JUnit 4 单元测试</td><td>00:15–03:30</td><td>A7 / A9 / A11 及源程序</td></tr>
            <tr><td>两人协同</td><td>交叉核对截图命名、汇总提交目录与最终复核</td><td>03:30–04:00</td><td>全部 8 份报告与实测证据</td></tr>
          </tbody>
        </table>

        <div class="doc-h">四、测试策略</div>
        <p class="doc-p">功能测试采用等价类划分、边界值分析与多账号并发状态切换法（使用 Chrome 多配置文件登录 sales01/sales02 等 11 个账号）；自动化脚本基于 Python 3.13 + Selenium 4.27 覆盖 4 项重点单据校验；单元测试基于 Temurin JDK 21 + JUnit 4 验证结算规则临界值。</p>

        <div class="doc-h">五、交付物命名与准出标准</div>
        <p class="doc-p">所有报告均沿用提交模板字段与结构，前缀统一编号 <code>08-</code>，确保报告中引用的每一张截图、Python 脚本与 Java 工程文件均可在提交目录中直接追溯，倒计时结束前 15 分钟冻结修改并复核目录。</p>
      </div>`;
  }

  function buildDocPlanRef() {
    return `
      <div class="doc-sheet">
        <div class="doc-title-block">
          <h4>ERP v03 参考答案 · A2 测试计划（满分 5 分）</h4>
          <span>标准参考示例 · 评分维度：范围 / 分工 / 策略 / 进度 / 风险</span>
        </div>
        <div class="doc-h">一、测试目标与双机隔离约定</div>
        <p class="doc-p">覆盖功能（45 分）、自动化（15 分）、性能（15 分）、单元（10 分）、接口（10 分）及交付规范（5 分）。功能/接口指向 <code>http://127.0.10.1:13000</code>，性能压测独立指向 <code>http://127.0.20.1:13000</code>，复刻独立 IP、同端口 13000 的考场隔离条件。</p>

        <div class="doc-h">二、测试风险识别与应对措施</div>
        <div class="doc-ref-highlight">
          <span class="ref-tag">得分点 +1.0 分 · 风险与应急预案</span>
          <p class="doc-p" style="margin-bottom:6px;">1. <strong>ERP 数据污染或异常：</strong>暂停受影响实例，访问 <code>http://127.0.10.1:8080/</code>（功能机）或 <code>http://127.0.20.1:8080/</code>（性能机）输入 <code>ERP_RESET_KEY</code> 执行复位，待 <code>/healthz</code> 返回 <code>1</code> 后继续。</p>
          <p class="doc-p" style="margin-bottom:6px;">2. <strong>性能压测干扰功能测试：</strong>性能脚本硬编码绑定 <code>127.0.20.1:13000</code>，开跑前二次核对主机 IP。</p>
          <p class="doc-p" style="margin-bottom:0;">3. <strong>检索漏单风险：</strong>所有单据查询先将日期筛选覆盖至基准日 <code>2026-11-25</code>，避免误判漏单。</p>
        </div>

        <div class="doc-h">三、人员分工与里程碑</div>
        <table class="doc-table">
          <thead>
            <tr><th>阶段</th><th>成员 A</th><th>成员 B</th><th>阶段输出</th></tr>
          </thead>
          <tbody>
            <tr><td>0–40 min</td><td>拆解需求书、撰写 A2 计划与 A3 用例</td><td>校验 JDK/Python/JMeter 与 A11 源码</td><td>A2 终稿、A11 通过</td></tr>
            <tr><td>40–180 min</td><td>多角色执行功能测试、记录 A4 Bug 与截图</td><td>编写 A7 四题脚本、执行 A9 压测与 A13 接口</td><td>核心缺陷与工具证据</td></tr>
            <tr><td>180–240 min</td><td>汇总 A5 测试报告、核对全部引用证据</td><td>导出脚本/JMX/Postman 集合并终检目录</td><td>8 份报告完整汇交</td></tr>
          </tbody>
        </table>

        <div class="doc-h">四、测试策略</div>
        <p class="doc-p">功能优先覆盖金额核算、安全库存边界、多角色权限与并发修改；自动化与单元测试均执行回归并保留完整运行日志与截图证据。</p>

        <div class="doc-h">五、交付与准出准则</div>
        <p class="doc-p">倒计时结束前 15 分钟冻结修改，逐项核验 A2–A13 报告、源程序与引用截图全部位于提交目录后统一交卷。</p>
      </div>`;
  }

  function buildDocBugStudent() {
    return `
      <div class="doc-sheet">
        <div class="doc-title-block">
          <h4>08-A4 华夏 ERP 缺陷清单（Bug 清单）</h4>
          <span>选手提交表格 · 第 10 轮 · ERP v03 · 得分 18.5 / 20</span>
        </div>
        <p class="doc-p">测试环境：功能测试机 <code>http://127.0.10.1:13000</code> · 单据基准日：<code>2026-11-25</code> · 共提交有效缺陷 10 条（含 4 条参考外发现）。</p>
        <table class="doc-table">
          <thead>
            <tr><th style="width:14%">编号</th><th style="width:16%">模块/单号</th><th style="width:46%">问题描述与复现步骤</th><th style="width:24%">证据截图</th></tr>
          </thead>
          <tbody>
            <tr>
              <td class="mono"><strong>BUG-01</strong></td>
              <td>采购退货<br><span class="mono">FX-RETURN-FEE</span></td>
              <td>采购退货含其他费用 5.00 时，列表“待退金额”显示 100.00，漏计 other_money（预期 105.00）。使用 purchaselead 查询 2026-11-25 单据可稳定复现。</td>
              <td class="mono">A7-01.png</td>
            </tr>
            <tr class="doc-cell-err">
              <td class="mono"><strong>BUG-04</strong></td>
              <td>多账号权限<br>登录身份</td>
              <td>
                <div>切换账号后右上角显示身份不对。</div>
                <div class="deduct-callout">
                  <span class="deduct-pts">-1.0 分</span>
                  <span>仅写结论，未说明具体登录账号序列、复现操作步骤，且未提供可核验的证据截图。</span>
                </div>
              </td>
              <td class="mono">（未附截图）</td>
            </tr>
            <tr>
              <td class="mono"><strong>BUG-02</strong></td>
              <td>库存预警<br><span class="mono">FX-WARN-LOW</span></td>
              <td>商品库存 9 低于安全下限 10，预警列表正确命中，但安全下限相等商品 FX-WARN-EQ 在刷新筛选后偶发残留。</td>
              <td class="mono">A7-03.png</td>
            </tr>
            <tr>
              <td class="mono"><strong>BUG-03</strong></td>
              <td>销售协作<br><span class="mono">TR-SALES-COOP</span></td>
              <td>普通窗口登录 sales01、无痕窗口登录 sales02 同时编辑草稿销售单并先后保存，后者直接覆盖前序审核状态且无并发提示。</td>
              <td class="mono">TR-SALES-COOP-sales02.png</td>
            </tr>
            <tr>
              <td class="mono"><strong>BUG-05</strong></td>
              <td>财务收入<br><span class="mono">TR-FIN-IN</span></td>
              <td>财务收入单列表金额显示 23.4，点开详情显示 23.40，小计汇总存在浮点舍入不一致。</td>
              <td class="mono">TR-FIN-IN-列表.png<br>TR-FIN-IN-详情.png</td>
            </tr>
            <tr>
              <td class="mono"><strong>BUG-06</strong></td>
              <td>进销存报表<br><span class="mono">FX-PRICE</span></td>
              <td>查询 2026-11-01 至 2026-11-30 进销存汇总，本期总结存 3.00，但总结存金额未按移动加权单价重算。</td>
              <td class="mono">A7-04.png</td>
            </tr>
            <tr class="doc-cell-err">
              <td class="mono"><strong>BUG-07</strong></td>
              <td>采购入库<br>（未填单号）</td>
              <td>
                <div>反审核入库单后库存数量未扣减回原值。</div>
                <div class="deduct-callout">
                  <span class="deduct-pts">-0.5 分</span>
                  <span>缺少测试单据编号（如 <code>TR-PUR-IN</code>）与基准日期说明，且未标注缺陷严重级别。</span>
                </div>
              </td>
              <td class="mono">BUG07-stock.png</td>
            </tr>
            <tr>
              <td class="mono"><strong>BUG-EX4</strong></td>
              <td>调拨出库<br><span class="mono">TR-TRANSFER</span></td>
              <td>stocklead 发起跨仓调拨 4 件超出源仓可用余量时未拦截，提交后源仓现存量变为负数（候选额外缺陷，待复盘核验）。</td>
              <td class="mono">TR-TRANSFER-neg.png</td>
            </tr>
          </tbody>
        </table>
      </div>`;
  }

  function buildDocBugRef() {
    return `
      <div class="doc-sheet">
        <div class="doc-title-block">
          <h4>ERP v03 参考答案 · A4 重点缺陷对照表（满分 20 分）</h4>
          <span>标准评分对照 · 有效缺陷 + 重点覆盖 + 记录规范 + 证据截图</span>
        </div>
        <p class="doc-p">每条缺陷需包含：<strong>模块与单号、前置账号/日期条件、清晰复现步骤、实际 vs 预期结果、可追溯截图证据</strong>。表述不限字面一致，语义完整即给分。</p>
        <table class="doc-table">
          <thead>
            <tr><th style="width:15%">对照编号</th><th style="width:17%">模块/单号</th><th style="width:45%">标准缺陷描述与关键核验点</th><th style="width:23%">必需证据</th></tr>
          </thead>
          <tbody>
            <tr>
              <td class="mono"><strong>v03-B01</strong></td>
              <td>采购退货<br><span class="mono">FX-RETURN-FEE</span></td>
              <td>退货单含其他费用 5.00，待退金额应为 105.00，当前版本漏计 <code>other_money</code> 仅展示 100.00。</td>
              <td class="mono">列表页/详情页截图</td>
            </tr>
            <tr class="doc-cell-ok">
              <td class="mono"><strong>v03-B04</strong></td>
              <td>多账号权限<br><span class="mono">purchase01 / fin01</span></td>
              <td>
                <span class="ref-tag">得分点 +1.0 分 · 规范记录示例</span>
                <div>步骤：① 同一浏览器先登 <code>purchase01</code>；② 新标签页退出并改登 <code>fin01</code>；③ 刷新原标签页后顶栏仍显示“采购专员甲”，但菜单已切换为财务部。预期：会话变更后顶栏用户名与权限同步刷新。</div>
              </td>
              <td class="mono">顶栏身份错位截图</td>
            </tr>
            <tr>
              <td class="mono"><strong>v03-B02</strong></td>
              <td>库存预警<br><span class="mono">FX-WARN-*</span></td>
              <td>安全库存下限为 10：仅 <code>FX-WARN-LOW(9)</code> 应预警且建议入库量=1；<code>EQ(10)</code> 与 <code>HIGH(50)</code> 不得入列。</td>
              <td class="mono">预警查询截图</td>
            </tr>
            <tr>
              <td class="mono"><strong>v03-B03</strong></td>
              <td>销售协作<br><span class="mono">TR-SALES-COOP</span></td>
              <td>双专员并发编辑同一草稿订单缺少版本乐观锁校验，后提交直接覆盖前序审核态（已入自动核验额外规则）。</td>
              <td class="mono">双窗口对比截图</td>
            </tr>
            <tr>
              <td class="mono"><strong>v03-B05</strong></td>
              <td>财务收入<br><span class="mono">TR-FIN-IN</span></td>
              <td>收入单列表与详情金额小数位格式化及汇总精度存在不一致（自动核验额外分 +1）。</td>
              <td class="mono">列表+详情双图</td>
            </tr>
            <tr>
              <td class="mono"><strong>v03-B06</strong></td>
              <td>进销存报表<br><span class="mono">FX-PRICE</span></td>
              <td>2026-11-01 至 2026-11-30 汇总区本期总结存 3.00，总结存金额应为 23.40。</td>
              <td class="mono">报表底部汇总截图</td>
            </tr>
            <tr class="doc-cell-ok">
              <td class="mono"><strong>v03-B07</strong></td>
              <td>采购入库<br><span class="mono">TR-PUR-IN</span></td>
              <td>
                <span class="ref-tag">得分点 +0.5 分 · 必填字段</span>
                <div>明确标出单号 <code>TR-PUR-IN</code>、单据日期 <code>2026-11-25</code>、严重度「严重」，记录反审核前后库存由 26 保持 26（预期回滚至 18）的完整证据。</div>
              </td>
              <td class="mono">反审核前后对比图</td>
            </tr>
          </tbody>
        </table>
      </div>`;
  }

  function renderCodeLines(lines) {
    return `<div class="code-lines">${lines.map((item) => {
      let html = `<div class="code-line ${item.cls || ""}"><span class="ln">${String(item.n).padStart(2, "0")}</span><span class="lc">${item.code}</span></div>`;
      if (item.annot) {
        const isDeduct = item.annot.type === "deduct";
        html += `<div class="code-annot ${isDeduct ? "is-deduct" : "is-ref"}">${
          isDeduct
            ? `<span class="deduct-pts">${item.annot.pts}</span><span>${item.annot.text}</span>`
            : `<span class="ref-tag" style="margin:0;">${item.annot.pts}</span><span>${item.annot.text}</span>`
        }</div>`;
      }
      return html;
    }).join("")}</div>`;
  }

  const PY_STUDENT = [
    { n: 1, code: `<span class="tok-kw">import</span> argparse, unittest` },
    { n: 2, code: `<span class="tok-kw">from</span> selenium <span class="tok-kw">import</span> webdriver` },
    { n: 3, code: `<span class="tok-kw">from</span> selenium.webdriver.common.by <span class="tok-kw">import</span> By` },
    { n: 4, code: `<span class="tok-kw">from</span> selenium.webdriver.support <span class="tok-kw">import</span> expected_conditions <span class="tok-kw">as</span> EC` },
    { n: 5, code: `PRODUCT_FIELD = <span class="tok-str">"请输入条码、名称、助记码、规格、型号等信息"</span>` },
    { n: 6, code: `` },
    { n: 7, code: `<span class="tok-kw">class</span> <span class="tok-cls">ErpGuiTests</span>(unittest.TestCase):` },
    { n: 8, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_03_stock_threshold</span>(self):` },
    { n: 9, code: `        self.search(<span class="tok-str">"/report/stock_warning_report"</span>, PRODUCT_FIELD, <span class="tok-str">"FX-WARN-"</span>)` },
    { n: 10, code: `        low = self.wait.until(EC.visibility_of_element_located(self.row(<span class="tok-str">"FX-WARN-LOW"</span>)))` },
    { n: 11, code: `        self.evidence(<span class="tok-str">"A7-03"</span>)` },
    { n: 12, cls: "is-err", code: `        self.assertEqual(self.cell(low, <span class="tok-str">"建议入库量"</span>), <span class="tok-str">"1"</span>)  <span class="tok-cm"># 仅校验了 LOW</span>`,
      annot: { type: "deduct", pts: "-1.0 分", text: "<strong>缺失边界排除断言：</strong>未覆盖 <code>FX-WARN-EQ</code>（库存恰等于安全下限 <code>10 == 10</code>）与 <code>FX-WARN-HIGH</code> 不得入预警列表的负向断言。" }
    },
    { n: 13, code: `` },
    { n: 14, code: `    <span class="tok-kw">def</span> <span class="tok-fn">refund</span>(self, bill, expected, evidence):` },
    { n: 15, code: `        self.search(<span class="tok-str">"/bill/purchase_back"</span>, <span class="tok-str">"请输入单据编号"</span>, bill, use_seed_dates=<span class="tok-kw">True</span>)` },
    { n: 16, code: `        row = self.wait.until(EC.visibility_of_element_located(self.row(bill)))` },
    { n: 17, code: `        actual = self.cell(row, <span class="tok-str">"待退金额"</span>)` },
    { n: 18, code: `        self.evidence(evidence)` },
    { n: 19, code: `        self.assertEqual(actual, expected, bill)` },
    { n: 20, code: `` },
    { n: 21, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_01_refund_with_fee</span>(self):` },
    { n: 22, code: `        self.refund(<span class="tok-str">"FX-RETURN-FEE"</span>, <span class="tok-str">"105.00"</span>, <span class="tok-str">"A7-01"</span>)` },
    { n: 23, code: `` },
    { n: 24, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_02_refund_without_fee</span>(self):` },
    { n: 25, code: `        self.refund(<span class="tok-str">"FX-RETURN-ZERO"</span>, <span class="tok-str">"100.00"</span>, <span class="tok-str">"A7-02"</span>)` },
    { n: 26, code: `` },
    { n: 27, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_04_stock_value</span>(self):` },
    { n: 28, code: `        self.search(<span class="tok-str">"/report/in_out_stock_report"</span>, PRODUCT_FIELD, <span class="tok-str">"FX-PRICE"</span>, use_seed_dates=<span class="tok-kw">True</span>)` },
    { n: 29, code: `        summary = self.wait.until(EC.visibility_of_element_located((By.XPATH, SUMMARY_XP))).text` },
    { n: 30, code: `        self.evidence(<span class="tok-str">"A7-04"</span>)` },
    { n: 31, code: `        self.assertEqual(summary.split(<span class="tok-str">"总结存金额："</span>)[<span class="tok-num">-1</span>].strip(), <span class="tok-str">"23.40"</span>)` },
    { n: 32, code: `` },
    { n: 33, code: `<span class="tok-kw">if</span> __name__ == <span class="tok-str">"__main__"</span>:` },
    { n: 34, code: `    parser = argparse.ArgumentParser()` },
    { n: 35, code: `    parser.add_argument(<span class="tok-str">"--base"</span>, default=<span class="tok-str">"http://127.0.10.1:13000"</span>)` },
    { n: 36, code: `    args, rest = parser.parse_known_args()` }
  ];

  const PY_REF = [
    { n: 1, code: `<span class="tok-cm"># ERP v03 参考实现 · scripts/A7_页面查询.py</span>` },
    { n: 2, code: `<span class="tok-kw">import</span> argparse, unittest` },
    { n: 3, code: `<span class="tok-kw">from</span> selenium <span class="tok-kw">import</span> webdriver` },
    { n: 4, code: `<span class="tok-kw">from</span> selenium.webdriver.common.by <span class="tok-kw">import</span> By` },
    { n: 5, code: `PRODUCT_FIELD = <span class="tok-str">"请输入条码、名称、助记码、规格、型号等信息"</span>` },
    { n: 6, code: `` },
    { n: 7, code: `<span class="tok-kw">class</span> <span class="tok-cls">ErpGuiTests</span>(unittest.TestCase):` },
    { n: 8, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_03_stock_threshold</span>(self):` },
    { n: 9, code: `        self.search(<span class="tok-str">"/report/stock_warning_report"</span>, PRODUCT_FIELD, <span class="tok-str">"FX-WARN-"</span>)` },
    { n: 10, code: `        low = self.wait.until(EC.visibility_of_element_located(self.row(<span class="tok-str">"FX-WARN-LOW"</span>)))` },
    { n: 11, code: `        self.evidence(<span class="tok-str">"A7-03"</span>)` },
    { n: 12, code: `        self.assertEqual(self.cell(low, <span class="tok-str">"建议入库量"</span>), <span class="tok-str">"1"</span>)` },
    { n: 13, cls: "is-ok", code: `        <span class="tok-kw">for</span> code <span class="tok-kw">in</span> (<span class="tok-str">"FX-WARN-EQ"</span>, <span class="tok-str">"FX-WARN-HIGH"</span>):` },
    { n: 14, cls: "is-ok", code: `            <span class="tok-kw">with</span> self.subTest(code=code):` },
    { n: 15, cls: "is-ok", code: `                self.assertEqual(len(self.driver.find_elements(*self.row(code))), <span class="tok-num">0</span>, code)`,
      annot: { type: "ref", pts: "得分点 +1.0 分", text: "显式验证 <code>FX-WARN-EQ</code>（10==10）与 <code>FX-WARN-HIGH</code> 均不触发预警。" }
    },
    { n: 16, code: `` },
    { n: 17, code: `    <span class="tok-kw">def</span> <span class="tok-fn">refund</span>(self, bill, expected, evidence):` },
    { n: 18, code: `        self.search(<span class="tok-str">"/bill/purchase_back"</span>, <span class="tok-str">"请输入单据编号"</span>, bill, use_seed_dates=<span class="tok-kw">True</span>)` },
    { n: 19, code: `        row = self.wait.until(EC.visibility_of_element_located(self.row(bill)))` },
    { n: 20, code: `        actual = self.cell(row, <span class="tok-str">"待退金额"</span>)` },
    { n: 21, code: `        self.evidence(evidence)` },
    { n: 22, code: `        self.assertEqual(actual, expected, bill)` },
    { n: 23, code: `` },
    { n: 24, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_01_refund_with_fee</span>(self):` },
    { n: 25, code: `        self.refund(<span class="tok-str">"FX-RETURN-FEE"</span>, <span class="tok-str">"105.00"</span>, <span class="tok-str">"A7-01"</span>)` },
    { n: 26, code: `` },
    { n: 27, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_02_refund_without_fee</span>(self):` },
    { n: 28, code: `        self.refund(<span class="tok-str">"FX-RETURN-ZERO"</span>, <span class="tok-str">"100.00"</span>, <span class="tok-str">"A7-02"</span>)` },
    { n: 29, code: `` },
    { n: 30, code: `    <span class="tok-kw">def</span> <span class="tok-fn">test_04_stock_value</span>(self):` },
    { n: 31, code: `        self.search(<span class="tok-str">"/report/in_out_stock_report"</span>, PRODUCT_FIELD, <span class="tok-str">"FX-PRICE"</span>, use_seed_dates=<span class="tok-kw">True</span>)` },
    { n: 32, code: `        summary = self.wait.until(EC.visibility_of_element_located((By.XPATH, SUMMARY_XP))).text` },
    { n: 33, code: `        self.evidence(<span class="tok-str">"A7-04"</span>)` },
    { n: 34, code: `        self.assertEqual(summary.split(<span class="tok-str">"总结存金额："</span>)[<span class="tok-num">-1</span>].strip(), <span class="tok-str">"23.40"</span>)` },
    { n: 35, code: `` },
    { n: 36, code: `<span class="tok-kw">if</span> __name__ == <span class="tok-str">"__main__"</span>:` },
    { n: 37, code: `    parser.add_argument(<span class="tok-str">"--base"</span>, default=<span class="tok-str">"http://127.0.10.1:13000"</span>)` }
  ];

  const JAVA_STUDENT = [
    { n: 1, code: `<span class="tok-kw">import static</span> org.junit.Assert.assertEquals;` },
    { n: 2, code: `<span class="tok-kw">import static</span> org.junit.Assert.assertThrows;` },
    { n: 3, code: `<span class="tok-kw">import</span> org.junit.Test;` },
    { n: 4, code: `` },
    { n: 5, code: `<span class="tok-kw">public class</span> <span class="tok-cls">SettlementRuleTest</span> {` },
    { n: 6, code: `    @Test` },
    { n: 7, code: `    <span class="tok-kw">public void</span> <span class="tok-fn">rejectsOutOfRangeInputs</span>() {` },
    { n: 8, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">0</span>, <span class="tok-num">1</span>, <span class="tok-num">0</span>));` },
    { n: 9, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">101</span>, <span class="tok-num">1</span>, <span class="tok-num">0</span>));` },
    { n: 10, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">0</span>, <span class="tok-num">0</span>));` },
    { n: 11, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">100001</span>, <span class="tok-num">0</span>));` },
    { n: 12, cls: "is-err", code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">1</span>, <span class="tok-num">-1</span>));`,
      annot: { type: "deduct", pts: "-0.5 分", text: "<strong>非法优惠上限漏测：</strong>未补充“优惠金额大于商品总价（<code>amount(1, 1, 2)</code>）”的越界异常断言，6 组异常边界仅覆盖 5 组。" }
    },
    { n: 13, code: `    }` },
    { n: 14, code: `` },
    { n: 15, code: `    <span class="tok-cm">// 满 50000 享 95 折并扣除优惠券，验证临界值与四舍五入</span>` },
    { n: 16, code: `    @Test` },
    { n: 17, code: `    <span class="tok-kw">public void</span> <span class="tok-fn">checksThresholdAndRounding</span>() {` },
    { n: 18, code: `        assertEquals(<span class="tok-num">49998</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">49999</span>, <span class="tok-num">1</span>));` },
    { n: 19, code: `        assertEquals(<span class="tok-num">47500</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">50000</span>, <span class="tok-num">0</span>));` },
    { n: 20, code: `        assertEquals(<span class="tok-num">47508</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">50010</span>, <span class="tok-num">1</span>));` },
    { n: 21, code: `    }` },
    { n: 22, code: `` },
    { n: 23, code: `    @Test` },
    { n: 24, code: `    <span class="tok-kw">public void</span> <span class="tok-fn">floorsAtZeroAndAcceptsLimits</span>() {` },
    { n: 25, code: `        assertEquals(<span class="tok-num">0</span>, SettlementRule.amount(<span class="tok-num">100</span>, <span class="tok-num">100000</span>, <span class="tok-num">10000000</span>));` },
    { n: 26, code: `        assertEquals(<span class="tok-num">1</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">1</span>, <span class="tok-num">0</span>));` },
    { n: 27, code: `    }` },
    { n: 28, code: `}` }
  ];

  const JAVA_REF = [
    { n: 1, code: `<span class="tok-cm">// ERP v03 参考实现 · JUnit 4.13.2 + Temurin JDK 21</span>` },
    { n: 2, code: `<span class="tok-kw">import static</span> org.junit.Assert.assertEquals;` },
    { n: 3, code: `<span class="tok-kw">import static</span> org.junit.Assert.assertThrows;` },
    { n: 4, code: `<span class="tok-kw">import</span> org.junit.Test;` },
    { n: 5, code: `` },
    { n: 6, code: `<span class="tok-kw">public class</span> <span class="tok-cls">SettlementRuleTest</span> {` },
    { n: 7, code: `    @Test` },
    { n: 8, code: `    <span class="tok-kw">public void</span> <span class="tok-fn">rejectsOutOfRangeInputs</span>() {` },
    { n: 9, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">0</span>, <span class="tok-num">1</span>, <span class="tok-num">0</span>));` },
    { n: 10, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">101</span>, <span class="tok-num">1</span>, <span class="tok-num">0</span>));` },
    { n: 11, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">0</span>, <span class="tok-num">0</span>));` },
    { n: 12, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">100001</span>, <span class="tok-num">0</span>));` },
    { n: 13, code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">1</span>, <span class="tok-num">-1</span>));` },
    { n: 14, cls: "is-ok", code: `        assertThrows(IllegalArgumentException.<span class="tok-kw">class</span>, () -> SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">1</span>, <span class="tok-num">2</span>));`,
      annot: { type: "ref", pts: "得分点 +0.5 分", text: "补齐优惠金额大于总价的异常边界校验，6 组非法参数全部触发 <code>IllegalArgumentException</code>。" }
    },
    { n: 15, code: `    }` },
    { n: 16, code: `` },
    { n: 17, code: `    @Test` },
    { n: 18, code: `    <span class="tok-kw">public void</span> <span class="tok-fn">checksThresholdAndRounding</span>() {` },
    { n: 19, code: `        assertEquals(<span class="tok-num">49998</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">49999</span>, <span class="tok-num">1</span>));` },
    { n: 20, code: `        assertEquals(<span class="tok-num">47500</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">50000</span>, <span class="tok-num">0</span>));` },
    { n: 21, code: `        assertEquals(<span class="tok-num">47508</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">50010</span>, <span class="tok-num">1</span>));` },
    { n: 22, code: `    }` },
    { n: 23, code: `` },
    { n: 24, code: `    @Test` },
    { n: 25, code: `    <span class="tok-kw">public void</span> <span class="tok-fn">floorsAtZeroAndAcceptsLimits</span>() {` },
    { n: 26, code: `        assertEquals(<span class="tok-num">0</span>, SettlementRule.amount(<span class="tok-num">100</span>, <span class="tok-num">100000</span>, <span class="tok-num">10000000</span>));` },
    { n: 27, code: `        assertEquals(<span class="tok-num">1</span>, SettlementRule.amount(<span class="tok-num">1</span>, <span class="tok-num">1</span>, <span class="tok-num">0</span>));` },
    { n: 28, code: `    }` },
    { n: 29, code: `}` }
  ];

  const FILES = {
    plan: {
      mode: "doc",
      modeLabel: "Word 文档双栏独立滚动对照",
      deductBadge: "发现 1 处扣分 · -1.0 分",
      sTitle: "08-A2-测试计划.doc（选手答卷）",
      rTitle: "ERP v03 参考答案 · A2 测试计划",
      renderStudent: buildDocPlanStudent,
      renderRef: buildDocPlanRef
    },
    bug: {
      mode: "doc",
      modeLabel: "表格文档双栏独立滚动对照",
      deductBadge: "发现 2 处扣分 · -1.5 分",
      sTitle: "08-A4-Bug清单.xls（选手答卷）",
      rTitle: "ERP v03 参考答案 · A4 重点缺陷清单",
      renderStudent: buildDocBugStudent,
      renderRef: buildDocBugRef
    },
    py: {
      mode: "code",
      modeLabel: "Python 代码编辑器双栏对照",
      deductBadge: "发现 1 处代码扣分 · -1.0 分",
      sTitle: "scripts/A7_页面查询.py（选手源码）",
      rTitle: "ERP v03 参考答案 · A7_页面查询.py",
      renderStudent: () => renderCodeLines(PY_STUDENT),
      renderRef: () => renderCodeLines(PY_REF)
    },
    java: {
      mode: "code",
      modeLabel: "Java 代码编辑器双栏对照",
      deductBadge: "发现 1 处代码扣分 · -0.5 分",
      sTitle: "unit/SettlementRuleTest.java（选手源码）",
      rTitle: "ERP v03 参考答案 · SettlementRuleTest.java",
      renderStudent: () => renderCodeLines(JAVA_STUDENT),
      renderRef: () => renderCodeLines(JAVA_REF)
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

  function applyTheme(theme, persist) {
    const isDark = theme === "dark";
    document.documentElement.setAttribute("data-theme", isDark ? "dark" : "light");
    const label = document.getElementById("theme-toggle-label");
    if (label) label.textContent = isDark ? "切换浅色" : "切换深色";
    if (persist) {
      try { localStorage.setItem("sttp_theme_a", isDark ? "dark" : "light"); } catch (e) {}
    }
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
      note.textContent = "环境检测通过，功能机（127.0.10.1:13000）与性能机（127.0.20.1:13000）已复位至 ERP v03 初始快照，原始素材已刷新且提交目录为空，可点击「考试开始」。";
      if (jmeterStatus) { jmeterStatus.className = "badge badge-ok"; jmeterStatus.textContent = "已就绪"; }
      if (perfStatus) { perfStatus.className = "badge badge-warn"; perfStatus.textContent = "200 OK · 仅性能"; }
    } else {
      startBtn.disabled = true;
      badge.className = "badge badge-warn";
      badge.textContent = "9/11 项通过 · 待配置";
      note.className = "readiness-note is-blocked";
      note.textContent = "尚有 2 项未通过（JMeter 5.6.3 路径未校验、性能机 127.0.20.1:13000 待复位），请先点击「配置环境」完成后再开考。";
      if (jmeterStatus) { jmeterStatus.className = "badge badge-danger"; jmeterStatus.textContent = "待检测"; }
      if (perfStatus) { perfStatus.className = "badge badge-danger"; perfStatus.textContent = "待复位"; }
    }
  }

  function renderHistoryList() {
    const container = document.getElementById("history-list");
    if (!container) return;
    const r10Score = 86 + (extraConfirmed ? 4 : 3);
    container.innerHTML = HISTORY_ROUNDS.map((r) => {
      const sc = r.current ? r10Score : r.score;
      const tier = getTier(sc);
      const isActive = r.id === activeRoundId;
      return `
        <button class="history-row ${isActive ? "is-active" : ""}" type="button" data-round-id="${r.id}">
          <span class="history-left">
            <strong>${r.num} · ${r.ver}${r.current ? "（当前）" : ""}</strong>
            <span>${r.date}</span>
          </span>
          <span class="history-right">
            <span class="history-score">${sc} 分</span>
            <span class="badge ${tier.badge}">${tier.name}</span>
          </span>
        </button>`;
    }).join("");

    container.querySelectorAll("[data-round-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeRoundId = btn.dataset.roundId;
        renderHistoryList();
        const found = HISTORY_ROUNDS.find((x) => x.id === activeRoundId);
        if (found) {
          const sc = found.current ? r10Score : found.score;
          const t = getTier(sc);
          const summary = document.getElementById("review-round-summary");
          if (summary) summary.textContent = `${found.num} · ${found.ver} · ${found.date} · 总分 ${sc} 分（${t.name}）· ${found.note}`;
          showToast(`已切换至 ${found.num}（${found.ver} · ${sc} 分）`);
        }
      });
    });
  }

  function renderScores() {
    const realExtra = extraConfirmed ? 4 : 3;
    const realTotal = 86 + realExtra;
    const shownTotal = previewScore !== null ? previewScore : realTotal;
    const tier = getTier(shownTotal);
    const realTier = getTier(realTotal);

    document.querySelectorAll("[data-extra-score]").forEach((el) => { el.textContent = String(realExtra); });
    document.querySelectorAll("[data-total-score]").forEach((el) => { el.textContent = String(shownTotal); });
    document.querySelectorAll("[data-real-total]").forEach((el) => { el.textContent = String(realTotal); });

    const stamp = document.getElementById("score-grade-stamp");
    if (stamp) {
      stamp.textContent = tier.name;
      stamp.className = "grade-stamp " + tier.cls;
    }
    const quip = document.getElementById("score-tier-quip");
    if (quip) {
      const prefix = previewScore !== null ? `【档位试看 ${shownTotal} 分】` : "";
      quip.textContent = `${prefix}${tier.name}：${tier.desc}`;
    }

    document.querySelectorAll("[data-real-grade]").forEach((el) => { el.textContent = realTier.name; });

    document.querySelectorAll("[data-tier-row]").forEach((row) => {
      const hit = row.dataset.tierRow === tier.key;
      row.classList.toggle("is-current", hit);
      row.classList.toggle("is-top", hit && (tier.key === "master" || tier.key === "boss"));
    });

    document.querySelectorAll("[data-preview-score]").forEach((btn) => {
      const val = btn.dataset.previewScore;
      const isAct = (val === "real" && previewScore === null) || (val !== "real" && Number(val) === previewScore);
      btn.classList.toggle("is-active", isAct);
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
      btn.textContent = extraConfirmed
        ? "撤销确认（回退 89 分乱杀）"
        : "确认有效（+1 分 → 90 分扫地僧）";
      btn.className = extraConfirmed ? "btn btn-outline btn-sm" : "btn btn-teal btn-sm";
    });

    renderHistoryList();
  }

  function renderFileComparison(key) {
    const f = FILES[key] || FILES.plan;
    activeFileKey = key in FILES ? key : "plan";

    document.querySelectorAll("[data-file-key]").forEach((btn) => {
      btn.classList.toggle("is-selected", btn.dataset.fileKey === activeFileKey);
    });

    const modeBadge = document.getElementById("compare-mode-badge");
    const deductBadge = document.getElementById("compare-deduct-badge");
    const sTitle = document.getElementById("pane-student-title");
    const rTitle = document.getElementById("pane-ref-title");
    const sScroll = document.getElementById("pane-student-scroll");
    const rScroll = document.getElementById("pane-ref-scroll");

    if (modeBadge) modeBadge.textContent = f.modeLabel;
    if (deductBadge) deductBadge.textContent = f.deductBadge;
    if (sTitle) sTitle.textContent = f.sTitle;
    if (rTitle) rTitle.textContent = f.rTitle;

    const isCode = f.mode === "code";
    sScroll.classList.toggle("is-code", isCode);
    rScroll.classList.toggle("is-code", isCode);

    sScroll.innerHTML = f.renderStudent();
    rScroll.innerHTML = f.renderRef();
    sScroll.scrollTop = 0;
    rScroll.scrollTop = 0;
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
    if (btn) btn.textContent = timerPaused ? "继续计时" : "暂停计时";
  }

  function parseHash() {
    const raw = window.location.hash.replace(/^#/, "");
    const parts = raw.split("&");
    const result = { view: parts[0] || "setup" };
    parts.slice(1).forEach((kv) => {
      const [k, v] = kv.split("=");
      if (k) result[k] = v || "1";
    });
    return result;
  }

  document.addEventListener("DOMContentLoaded", () => {
    const h = parseHash();
    let savedTheme = "light";
    try { savedTheme = localStorage.getItem("sttp_theme_a") || "light"; } catch (e) {}
    if (h.theme === "dark" || h.theme === "light") savedTheme = h.theme;
    applyTheme(savedTheme, false);

    switchView(h.view);
    if (h.file && FILES[h.file]) activeFileKey = h.file;
    if (h.preview && !Number.isNaN(Number(h.preview))) previewScore = Number(h.preview);

    renderEnvState();
    renderScores();
    renderFileComparison(activeFileKey);
    renderClock();

    if (h.modal === "1") {
      const modal = document.getElementById("submit-modal");
      if (modal) modal.classList.add("is-open");
    }

    document.getElementById("btn-theme-toggle").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next, true);
      showToast(next === "dark" ? "已切换至深色模式" : "已切换至浅色模式");
    });

    document.querySelectorAll("[data-nav-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        switchView(btn.dataset.navView);
        history.replaceState(null, "", "#" + btn.dataset.navView);
      });
    });

    document.querySelectorAll("[data-env-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        envReady = btn.dataset.envMode === "ready";
        renderEnvState();
      });
    });

    document.getElementById("btn-config-env").addEventListener("click", () => {
      envReady = true;
      renderEnvState();
      showToast("已完成环境检测与双机（127.0.10.1 / 127.0.20.1）ERP v03 复位");
    });

    document.getElementById("btn-start-exam").addEventListener("click", () => {
      switchView("exam");
      history.replaceState(null, "", "#exam");
      showToast("第 10 轮训练已开考，4 小时倒计时启动");
    });

    document.getElementById("btn-toggle-timer").addEventListener("click", () => {
      timerPaused = !timerPaused;
      renderClock();
      showToast(timerPaused ? "计时已暂停，剩余时间已锁定" : "计时已恢复");
    });

    document.querySelectorAll("[data-copy]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.dataset.copy;
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(val).catch(() => {});
        showToast("已复制：" + val);
      });
    });

    document.querySelectorAll("[data-open-dir]").forEach((btn) => {
      btn.addEventListener("click", () => showToast("已在本地资源管理器打开：" + btn.dataset.openDir));
    });

    const modal = document.getElementById("submit-modal");
    document.getElementById("btn-open-submit").addEventListener("click", () => modal.classList.add("is-open"));
    document.getElementById("btn-cancel-submit").addEventListener("click", () => {
      modal.classList.remove("is-open");
      showToast("已取消交卷，可继续训练");
    });
    document.getElementById("btn-confirm-submit").addEventListener("click", () => {
      modal.classList.remove("is-open");
      previewScore = null;
      switchView("score");
      history.replaceState(null, "", "#score");
      renderScores();
      showToast("答卷已按第 10 轮（ERP v03）归档并完成自动判分");
    });

    document.querySelectorAll("[data-preview-score]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const v = btn.dataset.previewScore;
        previewScore = v === "real" ? null : Number(v);
        renderScores();
      });
    });

    document.querySelectorAll("[data-ex4-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => {
        extraConfirmed = !extraConfirmed;
        previewScore = null;
        renderScores();
        showToast(extraConfirmed
          ? "复盘核验已确认：额外分 +1，总分跃升 90 分（测试界扫地僧）"
          : "已恢复为待核验状态（89 分 · 考场乱杀选手）");
      });
    });

    document.querySelectorAll("[data-file-key]").forEach((btn) => {
      btn.addEventListener("click", () => renderFileComparison(btn.dataset.fileKey));
    });

    const jumpBtn = document.getElementById("btn-jump-deduct");
    if (jumpBtn) {
      jumpBtn.addEventListener("click", () => {
        const sPane = document.getElementById("pane-student-scroll");
        const target = sPane && sPane.querySelector(".doc-deduct-block, .doc-cell-err, .code-annot.is-deduct");
        if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    }

    document.getElementById("btn-rerun-tests").addEventListener("click", () => {
      const ts = new Date().toTimeString().slice(0, 8);
      document.getElementById("rerun-console").innerHTML = [
        `<div class="dim-line">[${ts}] &gt; py -3.13 scripts\\A7_页面查询.py --base http://127.0.10.1:13000</div>`,
        `<div class="ok-line">test_01_refund_with_fee (FX-RETURN-FEE=105.00) ... ok</div>`,
        `<div class="ok-line">test_02_refund_without_fee (FX-RETURN-ZERO=100.00) ... ok</div>`,
        `<div class="ok-line">test_03_stock_threshold (FX-WARN-LOW=1; 缺 EQ/HIGH 断言扣 1.0 分) ... partial</div>`,
        `<div class="ok-line">test_04_stock_value (FX-PRICE=23.40) ... ok  [Ran 4 tests in 17.6s]</div>`,
        `<div class="dim-line">[${ts}] &gt; java -cp junit-4.13.2.jar;unit org.junit.runner.JUnitCore SettlementRuleTest</div>`,
        `<div class="ok-line">OK (3 tests, 缺 1 组越界断言扣 0.5 分) · 重跑结果与评分明细一致</div>`
      ].join("");
      showToast("已完成 A7 与 A11 程序重跑核验");
    });

    setInterval(() => {
      if (!timerPaused && currentView === "exam" && remainingSec > 0) {
        remainingSec -= 1;
        renderClock();
      }
    }, 1000);
  });
})();
