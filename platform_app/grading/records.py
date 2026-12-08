import re

from .models import Document
from .semantic import canonical, folded, normalized

_HEADERS = {
    "id": ("编号", "序号", "id"),
    "case_id": ("用例编号", "测试用例编号", "用例ID", "案例编号", "case id", "test case id", "关联用例"),
    "bug_id": ("缺陷编号", "Bug编号", "缺陷ID", "bug id", "defect id"),
    "requirement": ("需求编号", "需求ID", "requirement", "requirement id"),
    "module": ("模块名称", "功能模块", "所属模块", "模块", "module"),
    "role": ("角色", "角色或账号", "账号", "role", "user"),
    "title": (
        "功能项与用例说明", "功能项", "测试点", "用例说明", "用例标题", "标题", "缺陷标题", "缺陷名称",
        "场景或检查点", "title", "scenario", "feature", "test case title", "bug title", "summary",
    ),
    "summary": ("摘要与影响", "摘要", "问题概述", "缺陷描述", "现象及影响", "描述", "description", "impact"),
    "preconditions": ("前置条件", "前提条件", "前提", "preconditions", "precondition"),
    "steps": (
        "执行步骤", "复现步骤", "测试步骤", "操作步骤", "前置条件及操作步骤", "前置步骤",
        "步骤", "steps", "steps to reproduce", "reproduction steps",
    ),
    "input": ("输入", "测试数据", "输入数据", "input", "test data"),
    "expected": ("预期结果", "期望结果", "预期", "期望", "expected result", "expected"),
    "actual": ("实际结果", "实测结果", "实际", "实测", "actual result", "actual", "observed"),
    "priority": ("重要程度", "优先级", "priority"),
    "severity": ("严重程度", "严重级别", "严重性", "严重度", "severity"),
    "status": ("执行状态", "处理状态", "状态", "status"),
    "evidence": ("证据与缺陷", "截图或证据", "证据路径及缺陷编号", "证据", "截图", "附件", "evidence", "screenshot"),
}
_FIELD_NAMES = {normalized(alias): name for name, aliases in _HEADERS.items() for alias in aliases}
_FILLER = re.compile(
    r"\[(?:(?:填|待填|按|说明|粘贴)[^\]\n]*|工位号|测试人员|测试日期|版本或环境|用例编号|需求编号"
    r"|模块名称|角色或账号|场景或检查点|前置条件|测试数据|复现步骤与顺序|可观察的标准结果|优先级"
    r"|当次实测结果|执行状态|证据路径及缺陷编号|缺陷编号|关联用例|功能项|现象及影响|环境、样本、顺序"
    r"|需求规定的结果|实测结果|严重程度|截图或日志路径|姓名与日期|状态|措施、验证人及结果)\]"
)
_EMPTY = {"", "-", "—", "/", "待补", "待填写", "todo"}
_ENTRY_HEADING = re.compile(
    r"^(?:#{1,6}\s*)?((?:bug|defect|tc|ft|case|缺陷|用例)[-_ ]?\d+)(?:[.、:：\s]+(.*))?$", re.I,
)
_FIELD = re.compile(r"^\s*(?:[-*+]\s*)?(?:\*\*)?([^:：]{1,32})[:：](?:\*\*)?\s*(.*?)\s*$")


def filled(value: str) -> str:
    value = _FILLER.sub("", value).strip()
    return "" if folded(value) in _EMPTY else value


def _identities(kind):
    return ("bug_id", "id") if kind == "bug" else ("case_id", "id")


def _record_exists(fields, kind):
    identity = any(fields.get(name) for name in _identities(kind))
    content = any(fields.get(name) for name in ("steps", "expected", "actual", "summary"))
    return content and (identity or fields.get("title") or fields.get("module"))


def _tabular_records(document, kind):
    for table in document.tables:
        headers = ()
        for row in table:
            names = tuple(_FIELD_NAMES.get(normalized(cell)) for cell in row)
            columns = set(names)
            if len({"expected", "steps", "actual", "title", "summary"} & columns) >= 2:
                other_kind = ("bug_id" in columns if kind == "case" else
                              "case_id" in columns and not {"bug_id", "severity", "summary"} & columns)
                headers = () if other_kind else names
                continue
            if headers:
                fields = {name: filled(cell) for name, cell in zip(headers, row) if name and filled(cell)}
                if _record_exists(fields, kind):
                    yield fields


def _text_records(document, kind):
    fields = {}
    current = None
    id_fields = _identities(kind)
    for line in document.text.splitlines():
        heading = _ENTRY_HEADING.fullmatch(line.strip())
        labeled = _FIELD.match(line)
        if heading:
            name, value = id_fields[0], heading[1]
        elif labeled:
            name = _FIELD_NAMES.get(normalized(labeled[1].strip("*")))
            value = filled(labeled[2])
        else:
            if current in {"steps", "summary", "evidence", "actual", "expected"} and filled(line):
                fields[current] += "\n" + line.strip()
            continue
        if name in id_fields and (set(fields) & set(id_fields) or _record_exists(fields, kind)):
            if _record_exists(fields, kind):
                yield fields
            fields = {}
        if name and value:
            fields[name] = value
            if heading and heading[2]:
                fields["title"] = heading[2]
        current = name if name in fields else None
    if _record_exists(fields, kind):
        yield fields


def extract_records(document: Document, kind: str) -> list[dict[str, str]]:
    return list(_tabular_records(document, kind)) or list(_text_records(document, kind))


def record_text(fields, *, include_expected=True):
    return "\n".join(
        fields[name] for name in ("module", "title", "summary", "role", "requirement", "preconditions",
                                  "input", "steps", "expected", "actual", "evidence")
        if name in fields and (include_expected or name != "expected")
    )


def reproducible(steps):
    actions = (
        r"登录|打开|进入|访问|切换|选择|输入|填写|点击|查询|审核|提交|执行|调用|发送|保存|删除|修改|录入|查看"
        r"|\b(?:login|log in|navigate|open|select|enter|click|query|submit|send|run|update|delete|check)\b"
    )
    return bool(re.search(rf"(?:{actions})\s*[\w/].", folded(steps)))


def defect_keys(fields):
    module = canonical(fields.get("module", ""))
    title = canonical(fields.get("title") or fields.get("summary", ""))
    steps = canonical(fields["steps"])
    expected = canonical(fields.get("expected", ""))
    actual = canonical(fields.get("actual", ""))
    return (
        (module, "title", title, actual) if title and actual else (module, title, steps),
        (module, "result", expected, actual, steps),
    )
