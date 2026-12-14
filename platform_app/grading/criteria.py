import re
from collections import defaultdict

from .records import filled, record_text
from .semantic import canonical, canonical_hits, concept_hits, folded, matching_terms, normalized

_TEMPLATE_FIELDS = {
    "A2": (("概述",), ("测试任务", "测试目标"), ("测试资源", "环境与数据"), ("功能分解", "受测范围"),
           ("测试安排", "测试设计"), ("开始暂停与结束准则", "通过与终止准则"), ("相关风险", "风险及产物")),
    "A3": (("用例编号", "用例ID"), ("需求编号", "需求ID"), ("角色",), ("前置条件",), ("执行步骤", "测试步骤"),
           ("预期结果",), ("实际结果",), ("执行状态",), ("证据与缺陷", "证据")),
    "A4": (("缺陷编号", "Bug编号"), ("模块名称", "模块"), ("摘要与影响", "缺陷描述", "缺陷标题"), ("前置条件及操作步骤", "复现步骤"),
           ("预期结果",), ("实际结果",), ("严重程度",), ("截图或证据", "证据")),
    "A5": (("概述", "环境和样本"), ("人员安排", "执行批次"), ("测试设计",), ("用例汇总", "用例执行记录"),
           ("测试回顾", "异常与复测"), ("Bug 汇总", "执行汇总"), ("测试结论", "结论")),
    "A7": (("目的",), ("术语填空",), ("脚本与执行证据",), ("题目 1",), ("题目 2",), ("题目 3",), ("题目 4",), ("执行小结",)),
    "A9": (("目的",), ("术语填空",), ("测试拓扑和环境", "测试环境"), ("测试策略",),
           ("JMeter 实施",), ("LoadRunner 实施",), ("执行结果",)),
    "A11": (("测试任务及覆盖", "测试数据"), ("程序源代码",), ("单元测试代码",), ("执行结果",)),
    "A13": (("目的",), ("术语填空",), ("接口环境",), ("接口实施过程",), ("执行结果",)),
}
_QUESTION = re.compile(r"^(?:[-*#|>\s]+)?\**(a(?:7|9|13)\s*[-‐‑–—]\s*\d{1,2})(?!\d)\**[\s|:：.)、-]*(.*)", re.I)
_ANSWER_CUE = re.compile(r"称为定义|称为|叫作|叫做|又称|叫|定义为|写在|放入|方法是|中的|通常通过")
_ANSWER_BRACKETS = re.compile(r"\[([^\]]+)\]|【([^】]+)】")


def _heading(text):
    return normalized(re.sub(r"^\s*(?:#{1,6}\s*|\d+(?:[.、]\d+)*[.、]?\s+)", "", text))


def report_content(code, documents):
    headings = {
        _heading(name) for group in _TEMPLATE_FIELDS[code]
        for name in group
    }
    return "\n".join(
        cleaned for document in documents for line in document.text.splitlines()
        if (cleaned := filled(line)) and _heading(cleaned) not in headings
    )


def template_coverage(code, documents):
    present = {
        _heading(line) for document in documents
        for line in document.text.splitlines()
    }
    present.update(
        _heading(cell) for document in documents for table in document.tables
        for row in table for cell in row
    )
    groups = _TEMPLATE_FIELDS[code]
    matched = [group[0] for group in groups if any(_heading(field) in present for field in group)]
    missing = [group[0] for group in groups if group[0] not in matched]
    return len(matched) / len(groups), matched, missing


def _question_id(text):
    return re.sub(r"[\s‐‑–—]+", "-", text).replace("--", "-")


def terminology(terms, documents):
    answers = defaultdict(list)
    for document in documents:
        lines = document.text.splitlines()
        for index, line in enumerate(lines):
            match = _QUESTION.match(folded(line))
            if not match:
                continue
            question_id = _question_id(match[1])
            statement = match[2].strip(" |`*")
            if not statement and index + 1 < len(lines):
                statement = lines[index + 1]
            answers[question_id].append(statement)
            answers[question_id].extend(value for groups in _ANSWER_BRACKETS.findall(statement) for value in groups if value)
            for candidate in _ANSWER_CUE.split(statement)[1:]:
                answers[question_id].append(re.split(r"[，,。；;]|发送[。.]?$|，才能", candidate)[0])
        for table in document.tables:
            for row in table:
                if row and (match := _QUESTION.match(folded(row[0]))):
                    answers[_question_id(match[1])].extend(row[1:])
    return [
        term["id"] for term in terms if any(
            matching_terms(part, term["accepted"])
            for answer in answers[folded(term["id"])]
            for part in re.split(r"\s+[/／]\s+|[（(]", answer)
            if filled(part)
        )
    ]


def semantic_score(canonical_text, criterion):
    groups = criterion["concept_groups"]
    hits = canonical_hits(canonical_text, groups)
    required = criterion.get("min_groups", len(groups))
    return float(len(hits) >= required), {"matched_groups": hits, "required_groups": required}


def case_coverage(records, criterion):
    cases = []
    known_ids, known_text = set(), set()
    related = defaultdict(list)
    for _, entry in records:
        text = record_text(entry)
        key = canonical(text)
        identity = normalized(entry.get("case_id") or entry.get("id", ""))
        if key in known_text or (identity and identity in known_ids):
            continue
        known_ids.add(identity)
        known_text.add(key)
        cases.append(key)
        if entry.get("requirement"):
            related[folded(entry["requirement"])].append(text)
    key_cases = criterion["key_case_groups"]
    covered = []
    for case in key_cases:
        required = case.get("min_groups", len(case["concept_groups"]))
        requirement = case["id"].split("-", 1)[0].lower()
        groups = case["concept_groups"]
        if (any(len(canonical_hits(text, groups)) >= required for text in cases)
                or len(concept_hits("\n".join(related[requirement]), groups)) >= required):
            covered.append(case["id"])
    count_score = min(len(cases) / criterion["min_cases"], 1)
    coverage_score = len(covered) / len(key_cases) if key_cases else count_score
    return (count_score + coverage_score) / 2, {"case_count": len(cases), "covered_case_groups": covered}


def case_structure(records, criterion):
    groups = criterion["concept_groups"]
    required = criterion.get("min_groups", len(groups))
    complete = 0
    for _, row in records:
        fields = (
            row.get("case_id") or row.get("id"),
            row.get("requirement"),
            row.get("role") or row.get("preconditions"),
            row.get("steps"),
            row.get("expected"),
            row.get("actual"),
            row.get("evidence") or row.get("status"),
        )
        complete += bool(row.get("title")) and bool(row.get("steps")) and bool(row.get("expected")) and (
            bool(fields[0]) and sum(bool(field) for field in fields) >= required
        )
    return (complete / len(records) if records else 0), {"complete_cases": complete, "case_count": len(records)}
