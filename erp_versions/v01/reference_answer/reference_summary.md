# v01 基础联调参考答案

日期筛选覆盖 2026 年 11 月 25 日。功能实例 `http://127.0.10.1:13000` 承担界面用例、Selenium 和 Postman。性能实例 `http://127.0.20.1:13000` 承担 JMeter 和 LoadRunner。采集会话标识时使用对应的实例。

## 功能测试

A2 以 R01–R15 划定范围。两名选手分工执行功能用例和工具任务，共同复核退款、库存预警、协作状态和跨模块对账。前 20 分钟核对环境和样本，最后 20 分钟复核证据和命名。环境异常时保留阻塞信息，恢复后重新登录并核对起始数据。

A3 见 `reference_cases.json`，A4 见 `reference_defects.json`。A5 按本轮用例记录统计通过、失败、阻塞及未执行数量，按模块与严重度汇总独立缺陷。复现下列偏差时，本轮对应验收断言判为未通过。

- BUG-01 · 待退金额反向扣除其它费用（FX-RETURN-FEE）。列表按 100.00 减 5.00 计算，待退 95.00 元。零费用对照为 100.00 元。
- BUG-02 · 库存恰等安全下限仍产生预警（FX-WARN-EQ）。列表有 1 条，建议入库量为空。接口 total=1，lowCritical 为空。
- BUG-03 · 总结存金额只显示整数（FX-PRICE）。页面总结存金额 23，明细和接口仍为 23.40 元。
- BUG-04 · 采购专员甲的欢迎栏显示占位名称（purchase01）。purchase01 显示训练显示占位。purchase02 显示采购专员乙。
- BUG-05 · 审核后销售专员乙仍看到未审核（TR-SALES-COOP）。sales01 显示已审核，sales02 仍显示未审核。TR-SALES-CTRL 两边均为已审核。
- BUG-06 · 收入单列表金额放大十倍（TR-FIN-IN）。TR-FIN-IN 列表为 234，详情是 23.40 元。TR-FIN-CTRL 两处均为 20.00 元。
- BUG-07 · 慢样本的 P95 超过 500 毫秒（FX-WARN-SLOW）。SLOW 的业务结果正确，P95 超过 500 ms。LOW 用作同负载对照。

## 工具题

- A7 四题依次为失败、通过、失败、失败。第 3 题偏差出现在 `FX-WARN-EQ`。运行 `A7_页面查询.py`，按提示登录后为采购退货和进销存准备日期筛选，按当轮实测保存截图。
- A9 先用 LOW 做 1 人 3 次回放。JMeter 与 LoadRunner 分别对 LOW 和 SLOW 跑 5 人各 10 次、升压 5 秒的场景。两样本的业务断言均应通过，SLOW 的 P95 预计超过 500 ms。使用当轮 50 个样本统计错误率、P95 和吞吐量。JMeter 在计划变量中切换 `erp_material`，LoadRunner 将配套 `Action.c` 放入 VuGen 的 Web HTTP/HTML 脚本。设置 `erp_host=127.0.20.1`、`erp_port=13000` 及 `erp_material` 参数，从带 `ERP_TOKEN` 环境变量的进程启动工具。
- A11 在 JUnit 4 环境运行 `SettlementRuleTest`。50000 分达到优惠门槛，50010 分的满额优惠为 2501 分。分别覆盖优惠券、实付下限和三个输入的两侧非法边界。
- A13 导入本目录 Postman 环境和集合，核对 `base_url` 和本地 `erp_token`。四个请求的 HTTP 与业务状态应通过。`FX-WARN-EQ` 的业务断言预计失败，其余三条业务断言应通过。保存当轮响应，遮蔽会话标识。

A7 术语依次为显式等待、隐式等待、Page Object、数据驱动测试、断言。A9 术语依次为 P95、吞吐量、事务、关联、Ramp-up。A13 术语依次为 GET、业务状态码、环境、Cookie、Tests（Post-response）。
