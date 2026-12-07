from pathlib import Path

import pytest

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
    script = next(TOOLS.glob("*.py"))
    tasks, errors = inspect_selenium([script])
    assert errors == {}
    assert tasks == {f"A7-{index:02}": {script} for index in range(1, 5)}

    java = inspect_junit(TOOLS.glob("*.java"))
    assert java["implementation"] == [TOOLS / "SettlementRule.java"]
    assert java["test_methods"] == 3
    assert java["boundary_cases"] == ["coupon", "invalid_inputs", "rounding", "threshold", "zero_floor"]

    jmeter = inspect_jmeter(next(TOOLS.glob("*.jmx")))
    assert jmeter["thread_groups"] == [{"threads": "1", "ramp_up": "5", "loops": "3"}]
    assert jmeter["samplers"] == [{"method": "GET", "path": "/jshERP-boot/depotItem/findStockWarningCount"}]
    assert set(jmeter["assertions"]) == {"ResponseAssertion", "JSONPathAssertion"}
    assert jmeter["session_header"]

    loadrunner = inspect_loadrunner(TOOLS / "A9-LoadRunner" / "Action.c")
    assert loadrunner["transactions"] == loadrunner["requests"] == ["stock_warning"]
    assert loadrunner["response_checks"]

    collection = inspect_postman(next(TOOLS.glob("*collection.json")))
    assert collection == {
        "requests": 4, "asserted_requests": 4, "status_checks": 4,
        "covered_samples": ["FX-PRICE", "FX-WARN-EQ", "FX-WARN-HIGH", "FX-WARN-LOW"],
    }
    environment = inspect_postman(next(TOOLS.glob("*environment.json")))
    assert environment == {"environment_variables": ["base_url", "erp_token"]}


def test_real_jtl_csv_and_xml_metrics(tmp_path):
    for sample, latency in (("LOW", 42), ("SLOW", 746)):
        stats = inspect_jtl(TOOLS / "实测证据" / f"FX-WARN-{sample}.jtl")
        assert stats == {
            "sample_count": 50, "p95_ms": latency, "error_rate": 0,
            "scenarios": [["findstockwarningcount", f"FX-WARN-{sample}"]],
        }
    xml = tmp_path / "samples.jtl"
    xml.write_text('<testResults><httpSample t="100" s="true"/><sample t="120" s="false"/></testResults>')
    assert inspect_jtl(xml) == {"sample_count": 2, "p95_ms": 120, "error_rate": 50, "scenarios": []}
