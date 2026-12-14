import re
import unicodedata
from functools import lru_cache

_SYNONYMS = (
    ("测试范围", "受测范围", "覆盖范围", "验证范围", "测试边界", "test scope", "scope of testing"),
    ("测试目标", "测试目的", "验证目的", "test objective", "test purpose"),
    ("测试策略", "测试方法", "测试设计方法", "test strategy", "testing approach"),
    ("分工", "任务分配", "各自负责", "职责划分", "职责分配", "责任分配", "roles and responsibilities", "task allocation"),
    ("进度", "时间安排", "时间规划", "时间表", "排期", "测试安排", "timeline", "schedule", "test schedule"),
    ("风险", "潜在问题", "风险点", "risk", "risks"),
    ("应对措施", "缓解措施", "处置预案", "应急预案", "风险对策", "mitigation", "contingency plan"),
    ("准入", "开始准则", "开测条件", "开测标准", "entry criteria"),
    ("准出", "结束准则", "验收标准", "结束条件", "结束标准", "exit criteria", "acceptance criteria"),
    ("需求", "业务要求", "requirement", "requirements"),
    ("场景法", "场景测试", "场景覆盖", "业务流测试", "scenario testing", "scenario based testing"),
    ("等价类", "等价划分", "等价类划分", "equivalence partitioning", "equivalence class"),
    ("边界值", "临界值", "边界测试", "边界分析", "boundary value", "boundary value analysis"),
    ("功能测试", "功能验证", "functional testing", "functional test"),
    ("自动化测试", "自动化验证", "automated testing", "test automation"),
    ("接口测试", "api测试", "api testing", "interface testing"),
    ("性能测试", "负载测试", "performance testing", "load testing"),
    ("单元测试", "单测", "unit testing", "unit test"),
    ("用例", "测试案例", "测例", "test case", "test cases"),
    ("前置条件", "先决条件", "前提条件", "前提", "预置条件", "precondition", "preconditions", "prerequisites"),
    ("预期", "期望", "expected", "expectation"),
    ("预期结果", "期望结果", "标准结果", "expected result", "expected outcome"),
    ("实际", "实测", "actual", "observed"),
    ("实际结果", "实测结果", "观测结果", "实际表现", "actual result", "observed result"),
    ("缺陷", "故障", "bug", "defect", "defects", "bugs"),
    ("截图", "截屏", "屏幕截图", "screenshot", "screenshots", "screen capture"),
    ("通过", "合格", "passed", "pass"),
    ("失败", "未通过", "不通过", "failed", "failure", "fail"),
    ("阻塞", "受阻", "blocked"),
    ("未执行", "未运行", "not run", "not executed"),
    ("采购退货", "采购退单", "退货单", "采购退货单", "purchase return"),
    ("待退金额", "应退金额", "待退款", "待退款金额", "应退额", "refund amount", "amount to refund"),
    ("退货费用", "退货手续费", "手续费", "附加费", "附加费用", "其他费用", "其它费用", "return fee"),
    ("相减", "减去", "反向扣除", "算成减法", "被扣掉", "subtract", "deducted"),
    ("库存预警", "存货预警", "库存告警", "stock warning", "inventory warning"),
    ("下限", "最低库存", "安全库存下限", "安全库存", "安全下限", "threshold", "stock threshold"),
    ("等于", "正好达到", "恰好达到", "等值", "等同于", "equal to", "equals"),
    ("低于", "小于", "少于", "below", "less than"),
    ("高于", "大于", "多于", "above", "greater than"),
    ("建议入库", "建议补货", "补货建议", "建议进货", "建议入库量", "suggested restock", "restock suggestion"),
    ("进销存", "库存收发存", "库存出入库统计", "stock movement"),
    ("结存金额", "总结存金额", "结余金额", "存货余额", "库存总金额", "total stock value", "stock value"),
    ("结存数量", "结余数量", "总结存数量", "库存结余", "stock quantity"),
    ("小数丢失", "丢掉小数", "小数位消失", "小数部分被截掉", "小数被截去", "小数点丢失", "截掉小数", "truncated decimals"),
    ("账号", "账户", "帐号", "account"),
    ("显示名", "显示名称", "展示名", "用户名称", "display name"),
    ("占位", "占位符", "placeholder"),
    ("销售出库", "销售出库单", "销售发货", "sales outbound"),
    ("审核前", "审核之前", "尚未审核时", "批准前", "before approval"),
    ("审核后", "审核之后", "已完成审核后", "批准后", "after approval"),
    ("未审核", "待审核", "未审", "pending approval", "unapproved"),
    ("已审核", "审核通过", "已审", "approved"),
    ("收入单", "收入凭证", "收入记录", "income entry", "income receipt"),
    ("收款", "应收款", "receipt of payment", "receivable"),
    ("付款", "应付款", "payment", "payable"),
    ("十倍", "10倍", "10 倍", "tenfold", "10 times"),
    ("单据号", "单号", "单据编号", "bill number", "document number"),
    ("响应时间", "响应耗时", "请求耗时", "时延", "response time", "latency"),
    ("响应慢", "响应缓慢", "请求过慢", "耗时超过验收线", "超时延验收线", "slow response", "slow query"),
    ("p95", "95th percentile", "95% line", "第95百分位", "第 95 百分位", "第95百分位响应时间",
     "第 95 百分位响应时间"),
    ("错误率", "失败率", "error rate", "failure rate"),
    ("吞吐量", "吞吐率", "throughput", "transactions per second", "tps"),
    ("事务", "transaction"),
    ("关联", "correlation"),
    ("升压", "升压时间", "爬升时间", "启动时长", "ramp-up", "ramp up"),
    ("回放", "脚本回放", "replay", "playback"),
    ("对照组", "对照场景", "基准场景", "baseline scenario", "control group"),
    ("并发", "并行访问", "同时访问", "concurrency", "concurrent"),
    ("显式等待", "显性等待", "明确等待", "explicit wait", "webdriverwait"),
    ("隐式等待", "隐性等待", "implicit wait", "implicitly_wait"),
    ("页面对象模式", "页面对象", "page object model", "page object", "pom"),
    ("数据驱动测试", "数据驱动", "data-driven testing", "data driven", "ddt"),
    ("断言", "assertion", "assert"),
    ("业务状态码", "业务状态", "业务返回码", "business status code", "business code"),
    ("环境变量", "环境作用域", "environment variable", "environment variables"),
    ("post-response", "post response", "响应后脚本", "测试脚本页", "tests"),
)

_UNIT_SPACES = re.compile(
    r"(?<=\d)[^\S\r\n]+(?=(?:ms|s)(?![a-z0-9])|毫秒|秒|元|%|倍|次|件|用户|(?:个|条)?样本|虚拟用户)"
)
_PUNCTUATION = re.compile(r"(?:[^\w.%]|_|(?<!\d)\.|\.(?!\d)|(?<!\d)%)+")
_HAN = r"[\u3400-\u9fff]"
_HAN_SPACES = re.compile(rf"(?<={_HAN}) +(?={_HAN})")


def folded(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def normalized(text: str) -> str:
    text = _UNIT_SPACES.sub("", folded(text))
    return _HAN_SPACES.sub("", _PUNCTUATION.sub(" ", text).strip())


def _boundary(term):
    word = r"[a-z0-9]"
    left = rf"(?<!{word})" if term[0].isascii() else ""
    right = rf"(?!{word})" if term[-1].isascii() else ""
    if term[0].isdigit():
        left += r"(?<!\d\.)"
    if term[-1].isdigit():
        right += r"(?!\.\d|%)"
    return left + re.escape(term) + right


_CANONICAL_TERMS = {
    normalized(term): normalized(group[0])
    for group in _SYNONYMS
    for term in group
}
_SYNONYM_PATTERN = re.compile(
    "|".join(_boundary(term) for term in sorted(_CANONICAL_TERMS, key=len, reverse=True))
)


def canonical(text: str) -> str:
    return _SYNONYM_PATTERN.sub(lambda match: _CANONICAL_TERMS[match[0]], normalized(text))


@lru_cache(maxsize=2048)
def _term_pattern(term):
    term = canonical(term)
    return re.compile(_boundary(term)) if term else None


def concept_hits(text: str, groups) -> list[int]:
    return canonical_hits(canonical(text), groups)


def canonical_hits(equivalent: str, groups) -> list[int]:
    return [
        index for index, group in enumerate(groups)
        if any((pattern := _term_pattern(term)) and pattern.search(equivalent) for term in group)
    ]


def matching_terms(answer: str, alternatives) -> bool:
    answer = answer.strip(" \t`*[]【】()（）:：。.、")
    return canonical(answer) in {canonical(term) for term in alternatives}
