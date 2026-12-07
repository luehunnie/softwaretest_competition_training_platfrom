import csv
import json
import shutil
from pathlib import Path

import pytest

from platform_app.grading import apply_extra_defect_verification, calculate_grade_tier, grade_submission

MATERIALS = Path(__file__).resolve().parents[2] / "赛后训练资料"
TOOLS = MATERIALS / "04 标准答案" / "工具答案"


def _criterion(id, name, kind, max_score, **settings):
    return {"id": id, "name": name, "kind": kind, "max_score": max_score, **settings}


@pytest.fixture
def rubric():
    def semantic(code, score, groups):
        return _criterion(f"{code}-content", "报告内容", "semantic_concepts", score, concept_groups=groups)

    def artifact(code, score, language, checks, minimum):
        return _criterion(
            f"{code}-{language}", "工具答卷", "script_artifact", score, language=language, min_tasks=minimum,
            required_checks=[
                {"id": f"{code}-check-{index}", "name": "验证点", "concept_groups": groups}
                for index, groups in enumerate(checks)
            ],
        )

    def evidence(code, score, extensions=(".png",), minimum=1):
        return _criterion(
            f"{code}-evidence", "截图与运行记录", "evidence_artifact", score,
            file_extensions=list(extensions), min_evidence_files=minimum,
            concept_groups=[["执行结果", "截图"]], min_groups=1,
        )

    def terms(code, score, accepted):
        return _criterion(
            f"{code}-terms", "术语填空", "terminology", score,
            terms=[{"id": f"{code}-{index:02}", "accepted": alternatives}
                   for index, alternatives in enumerate(accepted, 1)],
        )

    sections = [
        ("A2", "测试计划", 5, [semantic("A2", 5, [["测试范围"], ["边界值"], ["人员分工", "分工"], ["风险"]])]),
        ("A3", "测试用例", 15, [
            _criterion("A3-coverage", "用例及重点覆盖", "case_coverage", 11, min_cases=1, key_case_groups=[
                {"id": "R03", "name": "采购退货", "concept_groups": [["采购退货"], ["待退金额"]], "min_groups": 2},
            ]),
            _criterion("A3-structure", "可执行字段", "semantic_concepts", 4, min_groups=6, concept_groups=[
                ["用例编号"], ["需求编号"], ["角色", "前置条件"], ["步骤"], ["预期"], ["实测"], ["证据", "执行状态"],
            ]),
        ]),
        ("A4", "Bug清单", 20, [
            _criterion("A4-coverage", "有效缺陷", "bug_coverage", 17, defect_ids=["BUG-01"], key_defect_ids=["BUG-01"],
                       required_fields=["steps", "expected", "actual", "module", "severity"]),
            evidence("A4", 3),
        ]),
        ("A5", "测试报告", 5, [semantic("A5", 5, [["用例统计"], ["缺陷汇总"], ["测试结论"]])]),
        ("A7", "自动化测试报告", 15, [
            terms("A7", 5, [["显式等待"], ["隐式等待"], ["页面对象模式"], ["数据驱动测试"], ["断言"]]),
            artifact("A7", 8, "python_selenium", [
                [["FX-RETURN-FEE"], ["105.00"]],
                [["FX-RETURN-ZERO"], ["100.00"]],
                [["FX-WARN-LOW"], ["FX-WARN-EQ"], ["FX-WARN-HIGH"], ["建议入库"]],
                [["FX-PRICE"], ["总结存"], ["23.40"]],
            ], 4),
            evidence("A7", 2),
        ]),
        ("A9", "性能测试报告", 15, [
            terms("A9", 5, [["P95"], ["吞吐量"], ["事务"], ["关联"], ["Ramp-up"]]),
            semantic("A9", 2, [["回放"], ["并发"], ["P95"]]),
            artifact("A9", 2, "jmeter", [[["ThreadGroup"], ["findStockWarningCount"], ["Assertion"], ["X-Access-Token"]]], 1),
            artifact("A9", 2, "loadrunner", [[["findStockWarningCount"], ["响应检查"]]], 1),
            evidence("A9-jmeter", 2, (".jtl",), 2),
            evidence("A9-loadrunner", 2),
        ]),
        ("A11", "单元测试报告", 10, [
            artifact("A11", 6, "java_junit", [
                [["SettlementRule"], ["50000"], ["实付归零"]],
                [["IllegalArgumentException"], ["assertThrows"]],
                [["49999"], ["50010"], ["优惠券"]],
            ], 3),
            semantic("A11", 2, [["覆盖"], ["优惠券"], ["实测"]]),
            evidence("A11", 2),
        ]),
        ("A13", "接口测试报告", 10, [
            terms("A13", 5, [["GET"], ["业务状态码"], ["环境"], ["Cookie"], ["Tests", "Post-response"]]),
            artifact("A13", 3, "postman", [
                [["findStockWarningCount"], ["FX-WARN-LOW"], ["FX-WARN-EQ"], ["FX-WARN-HIGH"]],
                [["getInOutStockCountMoney"], ["FX-PRICE"]],
                [["HTTP 200"], ["业务状态码"]],
            ], 4),
            evidence("A13", 2),
        ]),
        ("PROF", "交付规范", 5, [
            _criterion("PROF-naming", "文件命名", "professionalism_naming", 1),
            _criterion("PROF-template", "模板结构", "professionalism_template", 2),
            _criterion("PROF-references", "引用", "professionalism_references", 2),
        ]),
    ]
    return {
        "schema_version": 1, "version_id": "v01", "version_name": "基础训练", "base_max_score": 100, "extra_bug_point": 1,
        "grade_tiers": json.loads((MATERIALS.parent / "erp_versions/v01/rubric.json").read_text(encoding="utf-8"))["grade_tiers"],
        "expected_defects": [{
            "id": "BUG-01", "module": "采购退货", "category": "business", "severity": "高", "priority": "key",
            "title": "待退金额反向扣除其它费用", "sample_code": "FX-RETURN-FEE", "summary": "待退少算",
            "semantic_concepts": [["采购退货"], ["其他费用"], ["相减", "95.00"]], "evidence_hints": ["看列表待退金额"],
        }],
        "sections": [
            {"code": code, "title": title, "section_group": code, "max_score": score,
             "deliverable_patterns": [f"*{code}*{title}*"] if code != "PROF" else [], "criteria": criteria}
            for code, title, score, criteria in sections
        ],
    }


def _section(result, code):
    return next(section for section in result["sections"] if section["code"] == code)


def _extra_defect(index):
    module, title, actual = [
        ("资料管理", "商品无名称仍保存", "空名称记录已写入"),
        ("销售订单", "关闭后可以改客户", "关闭订单的客户已经变化"),
        ("财务", "日期筛选未生效", "列表仍显示两个月前的记录"),
        ("库存", "仓库名不可编辑", "提交后名称不变"),
    ][index - 1]
    return [
        f"EX-{index:02}", module, title, f"登录测试环境，打开{module}，输入单号 SO-{731 + index} 后点击操作",
        "按照校验规则处理", actual, "中", f"单据号 SO-{731 + index}",
    ]


def _bugs(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["缺陷编号", "模块名称", "缺陷标题", "复现步骤", "预期结果", "实际结果", "严重程度", "截图或证据"])
        writer.writerows(rows)


@pytest.fixture
def answer(tmp_path):
    for directory in ("reports", "project", "evidence"):
        (tmp_path / directory).mkdir()
    docs = {
        "A2-测试计划": "概述\n测试任务\n测试资源\n功能分解\n测试安排\n开始暂停与结束准则\n相关风险\n"
                       "测试范围：采购。边界值验证。人员分工：甲乙。风险：数据未复位。",
        "A3-测试用例": "用例编号\t需求编号\t角色\t前置条件\t执行步骤\t预期结果\t实际结果\t执行状态\t证据与缺陷\t用例标题\n"
                       "FT-01\tR03\t主管\t已登录\t打开采购退货页面并查询\t核对待退金额\t实测95元\t失败\tBUG-01\t费用计算",
        "A5-测试报告": "概述\n人员安排\n测试设计\n用例汇总\n测试回顾\nBug 汇总\n测试结论\n"
                       "用例统计共 1 个，缺陷汇总共 1 个。测试结论为未通过。",
        "A7-自动化测试报告": "目的\n术语填空\n脚本与执行证据\n题目 1\n题目 2\n题目 3\n题目 4\n执行小结\n"
                            "A7-01：Ｅｘｐｌｉｃｉｔ　Ｗａｉｔ\nA7-02：隐性等待\nA7-03：POM\nA7-04：数据驱动\nA7-05：assert\n"
                            "执行结果见 A7-01.png。",
        "A9-性能测试报告": "目的\n术语填空\n测试拓扑和环境\n测试策略\n"
                          "A9-01 又称 [第 95 百分位响应时间]。\nA9-02 吞吐率\nA9-03：Transaction\n"
                          "A9-04 为服务端数据，称为 Correlation。\nA9-05：RAMP UP\n"
                          "回放完成后开始并发，P95 超线。\nJMeter 实施\n执行结果见 FX-WARN-LOW.jtl 与 FX-WARN-SLOW.jtl\n"
                          "LoadRunner 实施\n执行结果见 JUnit-run.png。\n执行结果",
        "A11-单元测试报告": "测试任务及覆盖\n程序源代码\n单元测试代码\n执行结果\n"
                          "覆盖优惠券与实测结果，执行结果见 JUnit-run.png。源码见 SettlementRule.java。",
        "A13-接口测试报告": "目的\n术语填空\n接口环境\n接口实施过程\n执行结果\n"
                          "| A13-01 | ＧＥＴ |\n| A13-02 | 业务返回码 |\n| A13-03 | 环境 |\n"
                          "| A13-04 | Cookie |\n| A13-05 | Post response |\n执行结果见 A13-run.png。",
    }
    for deliverable, text in docs.items():
        (tmp_path / "reports" / f"07-{deliverable}.md").write_text(text, encoding="utf-8")

    expected = [
        "LOCAL-1", "采购退款", "附加费被扣掉", "登录功能实例，打开采购退货并查询 FX-RETURN-FEE",
        "应退额 105.00 元", "实际待退款金额 95.00 元", "高", "截图 A4-refund.png",
    ]
    _bugs(tmp_path / "reports" / "07-A4-Bug清单.csv", [expected])
    for source in (p for p in TOOLS.rglob("*") if p.suffix in {".py", ".jmx", ".c", ".jtl", ".java", ".json"}):
        shutil.copyfile(source, tmp_path / "project" / source.name)
    for name in ("A4-refund.png", "A7-01.png", "JUnit-run.png", "A13-run.png"):
        shutil.copyfile(TOOLS / "实测证据" / "A7-01.png", tmp_path / "evidence" / name)
    return tmp_path


def test_missing_a13_zeros_all_criteria_even_with_artifacts(answer, rubric):
    (answer / "reports" / "07-A13-接口测试报告.md").unlink()
    result = grade_submission(answer, rubric)
    section = _section(result, "A13")
    assert result["missing_deliverables"] == ["A13"]
    assert section["missing"] and section["score"] == 0
    assert all(item["score"] == 0 for item in section["criteria"])
    annotations = [item for item in result["deduction_annotations"] if item["section_code"] == "A13"]
    assert sum(item["deducted_points"] for item in annotations) == 10
    assert all("缺交「接口测试报告」" in item["reason"] for item in annotations)
    assert _section(result, "A7")["score"] == 15


def test_deductions_describe_actual_missing_concepts(answer, rubric):
    path = "reports/07-A2-测试计划.md"
    (answer / path).write_text("测试范围覆盖采购。", encoding="utf-8")
    result = grade_submission(answer, rubric)
    note = next(item for item in result["deduction_annotations"] if item["section_code"] == "A2")
    assert (note["criterion_id"], note["section_title"], note["deliverable_paths"]) == (
        "A2-content", "测试计划", [path],
    )
    assert (note["score"], note["max_score"], note["deducted_points"]) == (0, 5, 5)
    assert all(word in note["reason"] for word in ("边界值", "人员分工", "风险"))
    assert "段落" in note["location_hint"] and "测试范围" in note["reference_hint"]
    assert sum(item["deducted_points"] for item in result["deduction_annotations"]) == 100 - result["base_score"]


def test_equivalent_reports_have_identical_scores(tmp_path, rubric):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "07-A2-测试计划.md").write_text(
        "测试范围覆盖采购。采用边界值。人员分工已定。预留风险处置时间。", encoding="utf-8",
    )
    (second / "07-A2-测试计划.md").write_text(
        "受测范围为采购。采用临界值设计。各自负责不同事项。预留潜在问题处置时间。", encoding="utf-8",
    )
    a = grade_submission(first, rubric)
    b = grade_submission(second, rubric)
    assert _section(a, "A2") == _section(b, "A2")
    assert a["base_score"] == b["base_score"] == 6
    assert _section(a, "A2")["score"] == 5


def test_grade_all_criterion_kinds_and_resolve_real_files(answer, rubric):
    (answer / "reports" / "A13-newman.txt").write_text("4 requests, 1 failed")
    result = grade_submission(answer, rubric)
    assert result["file_errors"] == {}
    assert not result["missing_deliverables"]
    assert result["extra_defects"] == []
    for code in ("A2", "A3", "A4", "A5", "A7", "A9", "A11", "A13"):
        section = _section(result, code)
        assert section["score"] == section["max_score"]
    assert result["base_score"] == 100
    assert result["grade_tier_tagline"] == "满分边缘游走，妥妥天花板"
    assert result["grade_tiers"] == rubric["grade_tiers"]
    assert result["deduction_annotations"] == []
    professionalism = {criterion["kind"]: criterion for criterion in _section(result, "PROF")["criteria"]}
    assert professionalism["professionalism_naming"]["score"] == 1
    assert professionalism["professionalism_template"]["score"] > 0
    assert professionalism["professionalism_references"]["details"]["unresolved"] == []
    assert professionalism["professionalism_references"]["score"] == 2
    json.dumps(result)


def test_extra_defects_review_and_grade_tier_acceptance(answer, rubric):
    path = answer / "reports" / "07-A4-Bug清单.csv"
    extras = [_extra_defect(index) for index in range(1, 5)]
    duplicate = ["EX-05", *extras[0][1:-1], "单据号 SO-732，另附 A4-refund.png"]
    unverifiable = ["EX-06", "商品", "没有证据", "打开商品页面，执行查询", "有结果", "无结果", "低", "missing.png"]
    _bugs(path, [*extras, duplicate, unverifiable])
    result = grade_submission(answer, rubric)
    assert len(result["extra_defects"]) == 4
    assert result["extra_score"] == 0
    assert all((defect["status"], defect["verification_source"]) == ("pending_review", "pending")
               for defect in result["extra_defects"])
    assert "evidence/A4-refund.png" in result["extra_defects"][0]["evidence"]

    result["base_score"] = 86
    for defect in result["extra_defects"][:3]:
        result = apply_extra_defect_verification(result, defect["id"], True)
    assert (result["base_score"], result["extra_score"], result["total_score"], result["grade_tier"]) == (
        86, 3, 89, "考场乱杀选手",
    )
    assert result["grade_tier_tagline"] == "断层领跑，裁判直呼内行"
    fourth = result["extra_defects"][3]["id"]
    reviewed = apply_extra_defect_verification(result, fourth, True, "复现实测")
    assert (reviewed["extra_score"], reviewed["total_score"], reviewed["grade_tier"]) == (4, 90, "测试界扫地僧")
    assert reviewed["deduction_annotations"] == result["deduction_annotations"]
    assert reviewed["extra_defects"][3]["verification_source"] == "review"
    assert reviewed["extra_defects"][3]["verification_note"] == "复现实测"
    assert apply_extra_defect_verification(reviewed, fourth, True)["extra_score"] == 4
    assert apply_extra_defect_verification(reviewed, fourth, False)["total_score"] == 89
    assert result["extra_defects"][3]["status"] == "pending_review"

    reviewed["base_score"] = 97
    hundred = apply_extra_defect_verification(reviewed, fourth, False)
    hundred_and_one = apply_extra_defect_verification(reviewed, fourth, True)
    assert (hundred["total_score"], hundred["grade_tier"]) == (100, "测试界扫地僧")
    assert (hundred_and_one["total_score"], hundred_and_one["grade_tier"]) == (101, "超满分大魔王")
    assert hundred_and_one["grade_tier_tagline"] == "把出题人藏的 Bug 全揪出来了"


def test_extra_defect_with_corresponding_jtl_is_verified_automatically(answer, rubric):
    rows = [
        ["EX-01", "库存预警", "慢样本耗时超过验收线", "打开性能实例并发送 FX-WARN-SLOW 查询",
         "P95 不超过 500 ms", "P95 为 746 ms", "中", "FX-WARN-SLOW.jtl"],
        ["EX-02", "库存预警", "对照耗时超过验收线", "打开性能实例并发送 FX-WARN-LOW 查询",
         "P95 不超过 500 ms", "P95 为 746 ms", "中", "FX-WARN-SLOW.jtl"],
    ]
    _bugs(answer / "reports" / "07-A4-Bug清单.csv", rows)
    result = grade_submission(answer, rubric)
    assert [(bug["status"], bug["verification_source"]) for bug in result["extra_defects"]] == [
        ("verified", "auto"), ("pending_review", "pending"),
    ]
    assert result["extra_score"] == 1


def test_collaboration_defect_distinguishes_approval_timing(answer, rubric):
    expected = {
        **rubric["expected_defects"][0],
        "id": "BUG-10", "sample_code": "TR-SALES-COOP", "title": "主管审核前销售专员甲已看到已审核",
        "semantic_concepts": [["销售订单"], ["sales01"], ["审核前", "未审核"], ["已审核"]],
    }
    rubric["expected_defects"] = [expected]
    criterion = next(section for section in rubric["sections"] if section["code"] == "A4")["criteria"][0]
    criterion["defect_ids"] = criterion["key_defect_ids"] = [expected["id"]]
    row = ["EX-01", "销售订单", "同一订单状态不一致", "主管审核 TR-SALES-COOP 后，两个专员分别查询",
           "两边已审核", "sales01 已审核，sales02 未审核", "中", "单据号 TR-SALES-COOP"]
    path = answer / "reports" / "07-A4-Bug清单.csv"
    _bugs(path, [row])
    assert len(grade_submission(answer, rubric)["extra_defects"]) == 1
    row[3:6] = ["审核之前，打开销售订单并查询 TR-SALES-COOP", "两边未审核", "sales01 已审核，sales02 未审核"]
    _bugs(path, [row])
    result = grade_submission(answer, rubric)
    assert result["extra_defects"] == []
    assert _section(result, "A4")["criteria"][0]["details"]["matched_defect_ids"] == ["BUG-10"]


@pytest.mark.parametrize(("total", "tier"), [
    (19, "刚进考场热身"), (20, "三等奖已锁单"), (29, "三等奖已锁单"),
    (30, "二等奖稳拿捏"), (39, "二等奖稳拿捏"), (40, "一等奖扛把子"),
    (59, "一等奖扛把子"), (60, "考场乱杀选手"), (89, "考场乱杀选手"),
    (90, "测试界扫地僧"), (100, "测试界扫地僧"), (100.01, "超满分大魔王"), (101, "超满分大魔王"),
])
def test_grade_tier_boundaries(total, tier):
    assert calculate_grade_tier(total) == tier
