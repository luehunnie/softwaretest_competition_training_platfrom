import csv
import re
import shutil
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from platform_app.config import PROJECT_DIR, read_json
from platform_app.grading import apply_extra_defect_verification, calculate_grade_tier, grade_submission
from platform_app.grading.evidence import usable_evidence
from platform_app.grading.parsers import WORDML
from platform_app.grading.semantic import concept_hits

VERSIONS = PROJECT_DIR / "erp_versions"
VERSION_IDS = [version["version_id"] for version in read_json(VERSIONS / "catalog.json")["versions"]]
SCREENSHOT = PROJECT_DIR / "赛后训练资料/04 标准答案/工具答案/实测证据/A7-01.png"
BUG_HEADERS = (
    "缺陷编号", "用例编号", "模块名称", "缺陷标题", "复现步骤", "预期结果", "实际结果", "严重程度", "截图或证据",
)


def _section(result, code):
    return next(section for section in result["sections"] if section["code"] == code)


def _criterion(result, identifier):
    return next(item for section in result["sections"] for item in section["criteria"] if item["id"] == identifier)


def _table(path, headers, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)


def _word_report(path, paragraphs):
    document = ET.Element(WORDML + "document")
    body = ET.SubElement(document, WORDML + "body")
    for line in paragraphs.splitlines():
        paragraph = ET.SubElement(body, WORDML + "p")
        ET.SubElement(ET.SubElement(paragraph, WORDML + "r"), WORDML + "t").text = line
    with ZipFile(path, "w") as package:
        package.writestr("word/document.xml", ET.tostring(document, encoding="utf-8"))
        package.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        package.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>',
        )


def _performance_results(path, spec, sample_code, latency, count):
    query = urlencode({**spec["query"], "materialParam": sample_code})
    url = f"{spec['base_url']}{spec['path']}?{query}"
    _table(path, ("elapsed", "success", "URL"), [(latency, "true", url)] * count)


def _bug_rows(reference):
    return [
        (defect["id"], "", defect["module"], defect["title"], "\n".join(defect["reproduction_steps"]),
         defect["expected"], defect["actual"], defect["severity"], f"{defect['id']}.png")
        for defect in read_json(reference / "reference_defects.json")["defects"]
    ]


def _reference_submission(root, version_id):
    version = VERSIONS / version_id
    rubric, manifest = (read_json(version / name) for name in ("rubric.json", "manifest.json"))
    reference = version / "reference_answer"
    for entry in read_json(reference / "index.json")["files"]:
        source = reference / entry["path"]
        if not source.name.startswith("reference_"):
            target = root / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    cases = read_json(reference / "reference_cases.json")["cases"]
    _table(
        root / "07-A3-测试用例.csv",
        ("用例编号", "需求编号", "模块名称", "角色", "用例标题", "前置条件", "测试数据", "执行步骤",
         "预期结果", "实际结果", "执行状态", "证据与缺陷"),
        ([case[key] for key in ("id", "requirement_id", "module", "role", "title", "preconditions", "input",
                               "steps", "expected", "actual", "status", "evidence")] for case in cases),
    )
    bugs = _bug_rows(reference)
    _table(root / "07-A4-Bug清单.csv", BUG_HEADERS, bugs)
    for filename in [*(row[-1] for row in bugs), "A7-run.png", "A9-LoadRunner-run.png", "A11-run.png", "A13-run.png"]:
        shutil.copyfile(SCREENSHOT, root / filename)

    a9 = rubric["artifact_specs"]["A9"]
    slow_latency = a9["slow_sample_delay_ms"] + 42
    for name, latency in (("control", 42), ("slow", slow_latency)):
        _performance_results(
            root / f"{name}.jtl", a9, a9[f"{name}_sample"]["sample_code"], latency, a9["sample_count"],
        )
    java = rubric["artifact_specs"]["A11"]
    class_name = java["class_name"]
    summary = (reference / "reference_summary.md").read_text(encoding="utf-8")
    plan = summary.split("## A2 测试计划\n\n")[1].split("\n\n##", 1)[0]
    statuses = Counter(case["status"] for case in cases)
    reports = {
        "A2-测试计划": (
            "概述\n测试任务\n测试资源\n功能分解\n测试安排\n开始暂停与结束准则\n相关风险\n"
            f"{plan}\n选手甲和选手乙按业务流转与边界值设计用例。功能实例与性能实例分别使用对应数据。\n"
            "四小时内依次准备、执行、汇总和交卷。环境阻塞时暂停，重置后恢复，再用同一条用例复验。"
        ),
        "A5-测试报告": (
            "概述\n人员安排\n测试设计\n用例汇总\n测试回顾\nBug 汇总\n测试结论\n"
            f"测试范围为 A1，功能实例与性能实例固定业务日期 {manifest['business_date']}。\n"
            f"用例总数 {len(cases)}，通过 {statuses['预期通过']}，失败 {statuses['预期失败']}，阻塞和未执行均为 0。\n"
            f"缺陷汇总共 {len(bugs)} 条。按模块与严重度登记，用例编号和缺陷编号关联截图。\n"
            f"验收结论为未通过，遗留问题待复验。现场证据见 {bugs[0][-1]}。"
        ),
        "A7-自动化测试报告": (
            "目的\n术语填空\nA7-01 显式等待\nA7-02 隐式等待\nA7-03 Page Object\nA7-04 数据驱动测试\nA7-05 断言\n"
            "脚本与执行证据\n题目 1\n题目 2\n题目 3\n题目 4\n执行小结\n"
            "Selenium 预期与实际断言结果见 A7-run.png。脚本见 A7_页面查询.py。"
        ),
        "A9-性能测试报告": (
            "目的\n术语填空\nA9-01 P95\nA9-02 吞吐量\nA9-03 事务\nA9-04 关联\nA9-05 Ramp-up\n"
            "测试拓扑和环境\n测试策略\n"
            f"回放及对照使用 {a9['control_sample']['sample_code']}，慢样本为 {a9['slow_sample']['sample_code']}。"
            f"两轮均为 {a9['users']} 用户、{a9['ramp_up_seconds']} 秒升压，每人{a9['iterations']} 次，"
            f"共 {a9['sample_count']} 条样本。P95 验收线 {a9['p95_limit_ms']} ms，错误率上限 {a9['max_error_rate_pct']}%。\n"
            f"JMeter 实施\n查看聚合报告，P95 为 42 ms 和 {slow_latency} ms，错误率 0%，同时比较吞吐量。"
            "原始结果为 control.jtl 与 slow.jtl，脚本见 A9-库存预警.jmx。\n"
            "LoadRunner 实施\n在 Analysis 核对事务 P95、错误率与吞吐量，证据见 A9-LoadRunner-run.png。\n"
            "执行结果\n慢样本超过验收线。"
        ),
        "A11-单元测试报告": (
            "测试任务及覆盖\n程序源代码\n单元测试代码\n执行结果\n"
            + "、".join(parameter["name"] for parameter in java["parameters"])
            + f" 的预期与实测一致。源码见 {class_name}.java 与 {class_name}Test.java。"
            f"JUnit 用例数 {len(java['boundary_cases'])}，全部通过，见 A11-run.png。"
        ),
        "A13-接口测试报告": (
            "目的\n术语填空\nA13-01 GET\nA13-02 业务状态码\nA13-03 环境\nA13-04 Cookie\nA13-05 Tests\n"
            "接口环境\n接口实施过程\n执行结果\n"
            "Postman 请求、响应与断言的预期和实际结果见 A13-run.png。"
            "导入 A13-库存接口.postman_collection.json 和 A13-功能环境.postman_environment.json。"
        ),
    }
    for name, report in reports.items():
        _word_report(root / f"07-{name}.docx", report)
    return rubric, manifest


@pytest.mark.parametrize("version_id", VERSION_IDS)
def test_all_reference_submissions_score_100(tmp_path, version_id):
    rubric, manifest = _reference_submission(tmp_path, version_id)
    result = grade_submission(tmp_path, rubric, manifest)
    coverage = _criterion(result, "A4-coverage")["details"]
    assert coverage["matched_defect_ids"] == sorted(manifest["defect_ids"])
    assert coverage["complete_defect_ids"] == coverage["matched_defect_ids"]
    assert coverage["defects_with_screenshots"] == coverage["matched_defect_ids"]
    assert result["extra_defects"] == result["deduction_annotations"] == result["missing_deliverables"] == []
    assert result["file_errors"] == {}
    assert [(section["code"], section["score"]) for section in result["sections"]] == [
        ("A2", 5), ("A3", 15), ("A4", 20), ("A5", 5), ("A7", 15),
        ("A9", 15), ("A11", 10), ("A13", 10), ("PROF", 5),
    ]
    assert result["base_score"] == result["total_score"] == 100.0
    assert result["grade_tier_tagline"] == "满分边缘游走，妥妥天花板"


@pytest.fixture
def answer(tmp_path):
    rubric, manifest = _reference_submission(tmp_path, "v02")
    return tmp_path, rubric, manifest


def test_missing_a13_zeros_all_criteria_even_with_artifacts(answer):
    root, rubric, manifest = answer
    (root / "07-A13-接口测试报告.docx").unlink()
    result = grade_submission(root, rubric, manifest)
    section = _section(result, "A13")
    assert result["missing_deliverables"] == ["A13"]
    assert section["missing"] and section["score"] == 0
    assert all(item["score"] == 0 for item in section["criteria"])
    annotations = [item for item in result["deduction_annotations"] if item["section_code"] == "A13"]
    assert sum(item["deducted_points"] for item in annotations) == 10
    assert all("缺交" in item["reason"] for item in annotations)
    assert _section(result, "A7")["score"] == 15


def test_deductions_describe_actual_missing_concepts(answer):
    root, rubric, manifest = answer
    path = root / "07-A2-测试计划.docx"
    _word_report(path, "R01 包含功能实例和性能实例。")
    result = grade_submission(root, rubric, manifest)
    note = next(item for item in result["deduction_annotations"] if item["criterion_id"] == "A2-strategy")
    assert (note["section_code"], note["deliverable_paths"], note["deducted_points"]) == ("A2", [path.name], 1)
    assert "场景法" in note["reason"] and "Selenium" in note["reference_hint"]
    assert sum(item["deducted_points"] for item in result["deduction_annotations"]) == 100 - result["base_score"]


def test_normalizes_units_without_matching_other_values(answer):
    root, rubric, manifest = answer
    assert concept_hits("P95 475 ms，待退 １２７．６０ 元，错误率 １ ％", [["475ms"], ["127.60元"], ["1%"]]) == [0, 1, 2]
    assert concept_hits("1475ms，127.601 元，1.1 %", [["475 ms"], ["127.60 元"], ["1%"]]) == []
    bugs = _bug_rows(VERSIONS / "v02/reference_answer")
    _table(root / "07-A4-Bug清单.csv", BUG_HEADERS, [
        (*row[:6], re.sub(r"(?<=\d) (?=ms|元)", "", row[6]), *row[7:]) for row in bugs
    ])
    result = grade_submission(root, rubric, manifest)
    assert _section(result, "A4")["score"] == 20
    assert result["extra_defects"] == []


def test_other_version_scripts_and_defects_are_marked_down(answer):
    root, rubric, manifest = answer
    previous = VERSIONS / "v01/reference_answer"
    for entry in read_json(previous / "index.json")["files"]:
        source = previous / entry["path"]
        if source.suffix in {".py", ".jmx", ".c"} or "postman" in source.name:
            shutil.copyfile(source, root / entry["path"])
    for path in root.glob("*.java"):
        path.unlink()
    for path in previous.glob("*.java"):
        shutil.copyfile(path, root / path.name)
    old_bug = next(row for row in _bug_rows(previous) if row[0] == "BUG-02")
    _table(root / "07-A4-Bug清单.csv", BUG_HEADERS, [
        old_bug if row[0] == old_bug[0] else row for row in _bug_rows(VERSIONS / "v02/reference_answer")
    ])
    result = grade_submission(root, rubric, manifest)
    assert "BUG-02" not in _criterion(result, "A4-coverage")["details"]["matched_defect_ids"]
    assert result["extra_score"] == 0
    wrong = {"A7-script", "A9-jmeter", "A9-loadrunner", "A11-code", "A13-postman"}
    assert all(_criterion(result, identifier)["score"] == 0 for identifier in wrong)
    assert wrong | {"A4-coverage"} <= {item["criterion_id"] for item in result["deduction_annotations"]}


def test_right_sample_with_wrong_assertion_or_workload_loses_points(answer):
    root, rubric, manifest = answer
    for name, before, after in (
        ("A7_页面查询.py", '"6.35", "127.60", "A7-01"', '"6.35", "127.61", "A7-01"'),
        ("A9-库存预警.jmx", "replay' ? 1 : 6", "replay' ? 1 : 5"),
        ("A9-LoadRunner/Action.c", 'NULL) == 2.0', 'NULL) == 1.0'),
        ("FreightRuleTest.java", "assertEquals(600,", "assertEquals(601,"),
        ("A13-库存接口.postman_collection.json", "totalCount).to.eql(34.76)", "totalCount).to.eql(34.77)"),
    ):
        path = root / name
        source = path.read_text(encoding="utf-8")
        assert before in source
        path.write_text(source.replace(before, after), encoding="utf-8")
    report = root / "07-A9-性能测试报告.docx"
    _word_report(
        report, "回放、V02-WARN-LOW 对照、V02-WARN-SLOW 慢样本。6 用户、6 秒升压、66 条样本，"
        "P95 ≤ 500 ms，错误率 ≤ 1%。\nJMeter 实施\nP95、错误率和吞吐量见 control.jtl 和 slow.jtl。",
    )
    _performance_results(root / "slow.jtl", rubric["artifact_specs"]["A9"], "V02-WARN-SLOW", 700, 50)
    result = grade_submission(root, rubric, manifest)
    for identifier in ("A7-script", "A9-strategy", "A9-jmeter", "A9-jmeter-evidence", "A9-loadrunner", "A11-code", "A13-postman"):
        criterion = _criterion(result, identifier)
        assert criterion["score"] < criterion["max_score"]
    assert _criterion(result, "A11-code")["details"]["artifacts"]["missing_boundary_cases"] == ["lastGramOfBaseRate"]


def test_extra_defects_review_and_grade_tier_acceptance(answer):
    root, rubric, manifest = answer
    rows = _bug_rows(VERSIONS / "v02/reference_answer")
    extras = [
        (f"EX-{i}", "", module, f"{module}关闭后可编辑", f"打开{module}输入 SO-{700+i}，关闭后点击编辑。",
         "关闭后禁止编辑", "已关闭的数据仍被更改", "中", "A7-run.png")
        for i, module in enumerate(("采购", "销售", "库存", "财务"), 1)
    ]
    duplicate = ("EX-05", *extras[0][1:-1], "A13-run.png")
    unverifiable = ("EX-06", "", "库存", "查询无结果", "打开库存执行查询", "有结果", "无结果", "低", "")
    _table(root / "07-A4-Bug清单.csv", BUG_HEADERS, [*rows, *extras, duplicate, unverifiable])
    with patch("platform_app.grading.engine.usable_evidence", wraps=usable_evidence) as inspect:
        result = grade_submission(root, rubric, manifest)
    assert [call.args[0] for call in inspect.call_args_list].count(root / "A7-run.png") == 1
    assert len(result["extra_defects"]) == 4
    assert result["total_score"] == 100
    defect = result["extra_defects"][0]
    assert defect["status"] == "pending_review"
    assert defect["evidence"] == ["A13-run.png", "A7-run.png", "SO-701"]
    reviewed = apply_extra_defect_verification(result, defect["id"], True, "独立复现")
    assert (reviewed["base_score"], reviewed["extra_score"], reviewed["total_score"], reviewed["grade_tier"]) == (
        100, 1, 101, "超满分大魔王",
    )
    assert reviewed["grade_tiers"] == rubric["grade_tiers"]
    assert reviewed["extra_defects"][0]["verification_note"] == "独立复现"
    assert apply_extra_defect_verification(reviewed, defect["id"], True)["extra_score"] == 1
    assert apply_extra_defect_verification(reviewed, defect["id"], False)["total_score"] == 100


def test_extra_performance_defect_uses_round_threshold_and_corresponding_jtl(answer):
    root, rubric, manifest = answer
    a9 = rubric["artifact_specs"]["A9"]
    control, slow = (a9[f"{key}_sample"]["sample_code"] for key in ("control", "slow"))
    _performance_results(root / "control.jtl", a9, control, 490, 66)
    rows = [
        ("EX-01", "", "库存预警", "对照查询响应过慢", f"访问性能实例并查询 {control}",
         "P95 ≤ 475 ms", "P95 为 490ms", "中", "control.jtl"),
        ("EX-02", "", "库存预警", "对照查询偶发变慢", f"重新登录并查询 {control}",
         "P95 ≤ 475 ms", "P95 为 692 ms", "中", f"slow.jtl，另附场景 {slow}"),
    ]
    _table(root / "07-A4-Bug清单.csv", BUG_HEADERS, rows)
    result = grade_submission(root, rubric, manifest)
    assert [(bug["status"], bug["verification_source"]) for bug in result["extra_defects"]] == [
        ("verified", "auto"), ("pending_review", "pending"),
    ]
    assert result["extra_score"] == 1


def test_collaboration_defect_distinguishes_approval_timing(tmp_path):
    rubric = read_json(VERSIONS / "v03/rubric.json")
    manifest = read_json(VERSIONS / "v03/manifest.json")
    path = tmp_path / "07-A4-Bug清单.csv"
    shutil.copyfile(SCREENSHOT, tmp_path / "approval.png")
    row = ["EX-01", "", "销售订单", "同一订单状态不一致", "主管审核 V03-SALES-COOP 后，两个专员分别查询",
           "两边已审核", "sales01 已审核，sales02 未审核", "中", "approval.png"]
    _table(path, BUG_HEADERS, [row])
    result = grade_submission(tmp_path, rubric, manifest)
    assert _criterion(result, "A4-coverage")["details"]["matched_defect_ids"] == []
    assert len(result["extra_defects"]) == 1
    row[4:7] = ["审核之前，打开销售订单并查询 V03-SALES-COOP", "两边未审核", "sales01 显示已审核，sales02 未审核"]
    _table(path, BUG_HEADERS, [row])
    result = grade_submission(tmp_path, rubric, manifest)
    assert result["extra_defects"] == []
    assert _criterion(result, "A4-coverage")["details"]["matched_defect_ids"] == ["BUG-10"]


@pytest.mark.parametrize(("total", "tier"), [
    (19, "刚进考场热身"), (20, "三等奖已锁单"), (29, "三等奖已锁单"),
    (30, "二等奖稳拿捏"), (39, "二等奖稳拿捏"), (40, "一等奖扛把子"),
    (59, "一等奖扛把子"), (60, "考场乱杀选手"), (89, "考场乱杀选手"),
    (90, "测试界扫地僧"), (100, "测试界扫地僧"), (100.01, "超满分大魔王"), (101, "超满分大魔王"),
])
def test_grade_tier_boundaries(total, tier):
    assert calculate_grade_tier(total, read_json(VERSIONS / "v01/rubric.json")["grade_tiers"]) == tier
