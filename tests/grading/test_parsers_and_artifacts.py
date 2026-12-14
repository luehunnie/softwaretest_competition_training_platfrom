from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

import pytest

from platform_app.config import PROJECT_DIR, read_json
from platform_app.grading.artifacts import (
    inspect_jmeter,
    inspect_jtl,
    inspect_junit,
    inspect_loadrunner,
    inspect_postman,
    inspect_selenium,
)
from platform_app.grading.parsers import parse_document
from platform_app.grading.records import extract_records

MATERIALS = Path(__file__).resolve().parents[2] / "赛后训练资料"
TEMPLATES = MATERIALS / "01 选手材料" / "提交模板"
ANSWERS = MATERIALS / "04 标准答案"
TOOLS = ANSWERS / "工具答案"


@pytest.mark.parametrize(("pattern", "text"), [
    ("*A2*.doc", "开始暂停与结束准则"),
    ("*A5*.doc", "测试回顾"),
    ("*A7*.doc", "在限定时间内反复检查某个条件"),
    ("*A9*.doc", "5 名虚拟用户在 5 秒内逐步启动"),
    ("*A11*.doc", "单元测试代码"),
    ("*A13*.doc", "HTTP 状态 200 时还要核对 JSON"),
    ("*方案.docx", "通过与终止准则"),
    ("*记录.docx", "异常与复测"),
])
def test_training_word_templates(pattern, text):
    document = parse_document(next(TEMPLATES.glob(pattern)))
    assert text in document.text
    assert "[工位号]" in document.text
    assert "\ufffd" not in document.text


def test_real_word_tables_and_embedded_image():
    legacy = parse_document(next(MATERIALS.glob("附件5-1*.doc")))
    assert any(
        row[:3] == ("任务项", "任务名称", "主要内容")
        for table in legacy.tables for row in table
    )
    assert legacy.images
    modern = parse_document(ANSWERS / "标准答案与讲评.docx")
    assert any(("A7-01", "显式等待") in table for table in modern.tables)


@pytest.mark.parametrize(("pattern", "kind", "header"), [
    ("*A3*.xls", "case", ("用例编号", "需求编号", "模块名称")),
    ("*A4*.xls", "bug", ("缺陷编号", "用例编号", "模块名称")),
])
def test_training_biff8_templates(pattern, kind, header):
    document = parse_document(next(TEMPLATES.glob(pattern)))
    assert len(document.tables) == 2
    assert document.tables[1][3][:3] == header
    assert "预期结果" in document.tables[1][3]
    assert extract_records(document, kind) == []


def test_reference_workbook_rows_with_chinese_cells():
    document = parse_document(ANSWERS / "标准用例与缺陷清单.xlsx")
    cases = extract_records(document, "case")
    defects = extract_records(document, "bug")
    assert cases[0]["expected"] == "100.00 + 5.00 = 105.00 元"
    assert len(cases) >= 18
    assert {entry["bug_id"] for entry in defects} == {f"BUG-{index:02}" for index in range(1, 8)}


def test_static_inspection_of_real_reference_artifacts():
    version = PROJECT_DIR / "erp_versions/v09"
    reference = version / "reference_answer"
    spec = read_json(version / "rubric.json")["artifact_specs"]
    script = reference / "A7_页面查询.py"
    tasks, errors = inspect_selenium([script], spec["A7"])
    assert errors == {}
    assert tasks == {task["id"]: {script} for task in spec["A7"]["tasks"]}

    java = inspect_junit(reference.glob("*.java"), spec["A11"])
    assert java["implementation"] == [reference / "LedgerBalanceRule.java"]
    assert java["test_methods"] == 6
    assert java["boundary_cases"] == [case["id"] for case in spec["A11"]["boundary_cases"]]

    performance = {**spec["A9"], "http_status": 200, "code": 200}
    token = spec["A13"]["token_header"]
    jmeter = inspect_jmeter(next(reference.glob("*.jmx")), performance, token)
    assert jmeter["samplers"] == [{"method": "GET", "path": "/jshERP-boot/depotItem/findStockWarningCount"}]
    assert set(jmeter["assertions"]) == {"ResponseAssertion", "JSONPathAssertion"}
    assert jmeter["matched"]

    loadrunner = inspect_loadrunner(reference / "A9-LoadRunner" / "Action.c", performance, token)
    assert loadrunner["transactions"] == loadrunner["requests"] == ["findStockWarningCount"]
    assert loadrunner["response_checks"] and loadrunner["matched"]

    collection = inspect_postman(next(reference.glob("*collection.json")), spec["A13"])
    assert collection == {
        "requests": 4, "asserted_requests": 4, "status_checks": 4,
        "covered_requests": ["A13-T1", "A13-T2", "A13-T3", "A13-T4"],
    }
    environment = inspect_postman(next(reference.glob("*environment.json")), spec["A13"])
    assert environment == {"environment_variables": ["base_url", "erp_token"]}


def test_real_jtl_csv_and_xml_metrics(tmp_path):
    for sample, latency in (("LOW", 42), ("SLOW", 746)):
        with patch("platform_app.grading.artifacts.parse_qs", wraps=parse_qs) as parse_query:
            stats = inspect_jtl(TOOLS / "实测证据" / f"FX-WARN-{sample}.jtl")
            parse_query.assert_called_once()
        assert stats == {
            "sample_count": 50, "p95_ms": latency, "error_rate": 0,
            "scenarios": [["/jsherp-boot/depotitem/findstockwarningcount", f"FX-WARN-{sample}"]],
        }
    xml = tmp_path / "samples.jtl"
    xml.write_text('<testResults><httpSample t="100" s="true"/><sample t="120" s="false"/></testResults>')
    assert inspect_jtl(xml) == {"sample_count": 2, "p95_ms": 120, "error_rate": 50, "scenarios": []}
