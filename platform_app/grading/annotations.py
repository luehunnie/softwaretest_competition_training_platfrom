from .artifacts import SCRIPT_EXTENSIONS


def _concept_feedback(criterion, details):
    groups = criterion["concept_groups"]
    matched = details["matched_groups"]
    required = details["required_groups"]
    reference = "参考要点包括" + "、".join(group[0] for group in groups) + "。"
    if len(matched) >= required:
        return "", reference
    missing = "、".join(group[0] for index, group in enumerate(groups) if index not in matched)
    return f"至少需要覆盖 {required} 组要点，识别到 {len(matched)} 组。可补充{missing}。", reference


def _feedback(code, criterion, details, expected_defects):
    kind = criterion["kind"]
    location = f"检查与「{criterion['name']}」相关的报告段落。"

    if kind == "case_coverage":
        missing = [f"{case['id']} {case['name']}" for case in criterion["key_case_groups"]
                   if case["id"] not in details["covered_case_groups"]]
        reason = []
        if details["case_count"] < criterion["min_cases"]:
            reason.append(f"识别到 {details['case_count']} 条不同用例，要求至少 {criterion['min_cases']} 条。")
        if missing:
            reason.append("缺少重点用例覆盖 " + "、".join(missing) + "。")
        return "".join(reason), "检查用例表的用例编号、需求编号和测试步骤列。", "对照 reference_cases.json 中的需求编号、样本与预期结果。"

    if code == "A3" and kind == "semantic_concepts":
        return (
            f"识别到 {details['case_count']} 条用例，其中 {details['complete_cases']} 条记录完整。",
            "检查用例表中用例编号、名称、步骤、预期结果和执行记录等列。",
            "对照 reference_cases.json 中的角色、操作步骤、预期结果和证据。",
        )

    if kind == "bug_coverage":
        missing = [f"{item} {expected_defects[item]['title']}" for item in criterion["defect_ids"]
                   if item not in details["matched_defect_ids"]]
        incomplete = [item for item in details["matched_defect_ids"] if item not in details["complete_defect_ids"]]
        reason = "未识别到缺陷 " + "、".join(missing) + "。" if missing else ""
        if incomplete:
            reason += "缺陷记录不完整 " + "、".join(incomplete) + "。请核对模块、复现步骤、预期结果、实际结果和严重程度。"
        return reason, "检查缺陷表的模块、复现步骤、预期结果、实际结果和严重程度列。", "对照 reference_defects.json 中的复现步骤、实际偏差和取证提示。"

    if kind == "terminology":
        missing = [term for term in criterion["terms"] if term["id"] not in details["matched_terms"]]
        questions = "、".join(term["id"] for term in missing)
        answers = "、".join(f"{term['id']}（{term['accepted'][0]}）" for term in missing)
        return f"题目 {questions} 的术语答案缺失或未匹配。", f"检查术语填空章节中的 {questions}。", f"参考答案为 {answers}。"

    if kind == "script_artifact":
        missing = [check for check in criterion["required_checks"] if check["id"] not in details["matched_checks"]]
        reason = ""
        if details["task_count"] < criterion["min_tasks"]:
            reason = f"识别到 {details['task_count']} 项有效脚本任务，要求至少 {criterion['min_tasks']} 项。"
        if missing:
            reason += "未验证的脚本要点包括" + "、".join(check["name"] for check in missing) + "。"
        if boundaries := details["artifacts"].get("missing_boundary_cases"):
            reason += "未覆盖的边界用例包括" + "、".join(boundaries) + "。"
        checks = missing or criterion["required_checks"]
        reference = "、".join(
            f"{check['name']}（{'、'.join(group[0] for group in check['concept_groups'])}）" for check in checks
        )
        hint = f"对照参考脚本的{reference}。" if reference else f"对照参考脚本完成{criterion['name']}。"
        return reason, "检查代码中对应的测试方法、样本请求和断言所在行。", hint

    if kind == "evidence_artifact":
        reason, reference = _concept_feedback(criterion, details)
        if len(details["evidence"]) < criterion["min_evidence_files"]:
            extensions = "、".join(criterion["file_extensions"])
            reason += (f"找到 {len(details['evidence'])} 份可用证据，要求至少 {criterion['min_evidence_files']} 份"
                       f"（{extensions}）。请核对截图或运行记录的引用。")
        return reason, f"检查「{criterion['name']}」的截图、运行记录和文件引用。", reference

    if kind == "professionalism_naming":
        names = "、".join(details["other_files"])
        reason = f"文件命名未符合要求 {names}。" if names else "未找到可检查命名的交付文档。"
        return reason, "检查答卷目录中的交付文档文件名。", "参考模板的「队号-交付编号-名称」命名方式。"

    if kind == "professionalism_template":
        gaps = "。".join(f"{item} 缺少{'、'.join(fields)}" for item, fields in details["missing_fields"].items() if fields)
        reason = gaps + "。" if gaps else "未找到可检查模板结构的交付文档。"
        return reason, "检查报告的章节标题和表头。", "对照对应交付模板的章节和字段。"

    if kind == "professionalism_references":
        unresolved = "、".join(details["unresolved"])
        reason = f"找不到报告引用的截图或脚本 {unresolved}。" if unresolved else "报告中未找到可核对的截图或脚本引用。"
        return reason, "检查报告中的图号、截图文件名和脚本引用。", "将报告中的引用与答卷目录中的文件或文档内嵌图片对应。"

    reason, reference = _concept_feedback(criterion, details)
    return reason, location, reference


def deduction_annotation(section, criterion, scored, submission, expected_defects):
    code, title = section["code"], section["title"]
    kind, details = criterion["kind"], scored["details"]
    paths = list(submission.deliverables[code])
    if kind == "script_artifact":
        for path in submission.by_extension[SCRIPT_EXTENSIONS[criterion["language"]]]:
            relative = submission.files[path]
            if path.suffix.lower() != ".json" or relative in details.get("artifacts", {}) or "postman" in relative.lower():
                paths.append(relative)
    elif kind == "evidence_artifact":
        paths.extend(item.split("#", 1)[0] for item in details.get("evidence", ()))
    elif kind == "professionalism_naming":
        paths = details["other_files"]
    elif kind == "professionalism_template":
        paths = [path for item, fields in details["missing_fields"].items() if fields
                 for path in submission.deliverables[item]]
    elif kind == "professionalism_references":
        paths = [item.split(" → ", 1)[0] for item in details["unresolved"]] or [
            path for documents in submission.deliverables.values() for path in documents
        ]

    if details.get("reason") == "missing_deliverable":
        reason = f"缺交「{title}」，无法核对「{criterion['name']}」。"
        location = "检查答卷目录和交付文档的文件名。"
        reference = f"对照「{title}」的交付要求和参考答案。"
    elif details.get("reason") == "unreadable_deliverable":
        reason = f"无法读取「{title}」的交付文档，无法核对评分内容。"
        location = "检查答卷中的文档能否正常打开。"
        reference = f"对照「{title}」的交付模板。"
    else:
        reason, location, reference = _feedback(code, criterion, details, expected_defects)

    deducted = round(float(scored["max_score"] - scored["score"]), 2)
    return {
        "id": f"{code}:{criterion['id']}", "section_code": code, "section_title": title,
        "criterion_id": criterion["id"], "criterion_name": criterion["name"],
        "deliverable_paths": sorted(set(paths)), "deducted_points": deducted,
        "score": scored["score"], "max_score": scored["max_score"],
        "reason": reason, "location_hint": location, "reference_hint": reference,
    }
