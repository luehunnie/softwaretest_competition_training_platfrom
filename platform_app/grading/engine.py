import re
import struct
from copy import deepcopy
from fnmatch import fnmatchcase
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from olefile.olefile import OleFileError
from xlrd import XLRDError

from .annotations import deduction_annotation
from .artifacts import (
    SCRIPT_EXTENSIONS, inspect_jmeter, inspect_jtl, inspect_junit, inspect_loadrunner, inspect_postman, inspect_selenium,
)
from .criteria import case_coverage, case_structure, report_content, semantic_score, template_coverage, terminology
from .defects import collect_defects, score_bug_coverage
from .evidence import evidence_artifacts, report_references
from .parsers import DOCUMENT_EXTENSIONS, parse_document
from .records import extract_records
from .semantic import concept_hits, folded

_GRADE_TIERS = (
    {"max_exclusive": 20, "label": "刚进考场热身", "tagline": "离三等奖就差临门一脚"},
    {"min_inclusive": 20, "max_exclusive": 30, "label": "三等奖已锁单", "tagline": "奖状已在路上，再冲二等"},
    {"min_inclusive": 30, "max_exclusive": 40, "label": "二等奖稳拿捏", "tagline": "实力在线，离一等一步之遥"},
    {"min_inclusive": 40, "max_exclusive": 60, "label": "一等奖扛把子", "tagline": "实打实一等奖水平，已经很强"},
    {"min_inclusive": 60, "max_exclusive": 90, "label": "考场乱杀选手", "tagline": "断层领跑，裁判直呼内行"},
    {"min_inclusive": 90, "max_inclusive": 100, "label": "测试界扫地僧", "tagline": "满分边缘游走，妥妥天花板"},
    {"min_exclusive": 100, "label": "超满分大魔王", "tagline": "把出题人藏的 Bug 全揪出来了"},
)
_SECTION_CODE = re.compile(r"(?<![a-z0-9])a(?:11|13|[234579])(?![a-z0-9])")
_FORMAT_ERRORS = (
    ValueError, ParseError, BadZipFile, OleFileError, XLRDError, struct.error, KeyError, IndexError, AttributeError,
)


class Submission:
    def __init__(self, root, sections):
        self.root = root
        self.files = {
            path: path.relative_to(root).as_posix()
            for path in sorted(root.rglob("*"))
            if path.is_file() and not path.name.startswith(("~$", "._"))
        }
        self.errors = {}
        self.documents = {section["code"]: [] for section in sections}
        self.deliverables = {section["code"]: [] for section in sections}
        self.jtl = {}
        for path in self.files:
            if path.suffix.lower() in DOCUMENT_EXTENSIONS and (code := _deliverable_section(path, self.files[path], sections)):
                self.deliverables[code].append(self.files[path])
                document = self.parse(path, parse_document)
                if document is not None:
                    self.documents[code].append(document)

    def parse(self, path, parser):
        try:
            return parser(path)
        except _FORMAT_ERRORS as exc:
            self.errors[self.files[path]] = str(exc)
            return None

    def by_extension(self, suffix):
        return [path for path in self.files if path.suffix.lower() == suffix]

    def jtl_metrics(self, path):
        if path not in self.jtl:
            self.jtl[path] = self.parse(path, inspect_jtl)
        return self.jtl[path]

    def records(self, code, kind):
        return [(doc, row) for doc in self.documents[code] for row in extract_records(doc, kind)]


def deliverable_codes(name):
    return [code.upper() for code in _SECTION_CODE.findall(folded(name))]


def _deliverable_section(path, relative, sections):
    name = folded(path.name)
    codes = set(deliverable_codes(path.name))
    matches = [
        (section["code"] in codes, len(re.sub(r"[*?\[\]]", "", pattern)), section["code"])
        for section in sections if not codes or section["code"] in codes
        for pattern in section["deliverable_patterns"]
        if fnmatchcase(name, folded(pattern)) or fnmatchcase(folded(relative), folded(pattern))
    ]
    return max(matches)[-1] if matches else None


def calculate_grade_tier(total_score: float, grade_tiers=None) -> str:
    return _grade_tier(total_score, _GRADE_TIERS if grade_tiers is None else grade_tiers)["label"]


def _grade_tier(total_score, grade_tiers):
    for tier in grade_tiers:
        if (
            tier.get("min_inclusive", float("-inf")) <= total_score <= tier.get("max_inclusive", float("inf"))
            and tier.get("min_exclusive", float("-inf")) < total_score < tier.get("max_exclusive", float("inf"))
        ):
            return tier
    raise ValueError(f"评分表没有涵盖 {total_score} 分")


def _settle_score(result):
    verified = sum(defect["status"] == "verified" for defect in result["extra_defects"])
    result["extra_score"] = round(verified * result["extra_bug_point"], 2)
    result["total_score"] = round(result["base_score"] + result["extra_score"], 2)
    tier = _grade_tier(result["total_score"], result["grade_tiers"])
    result["grade_tier"] = tier["label"]
    result["grade_tier_tagline"] = tier["tagline"]
    return result


def apply_extra_defect_verification(grade_result: dict, defect_id: str, verified: bool, note: str = "") -> dict:
    result = deepcopy(grade_result)
    for defect in result["extra_defects"]:
        if defect["id"] == defect_id:
            defect["status"] = "verified" if verified else "rejected"
            defect["verification_source"] = "review"
            defect["verification_note"] = note
            result["grade_tiers"] = deepcopy(list(_GRADE_TIERS))
            result.setdefault("deduction_annotations", [])
            return _settle_score(result)
    raise KeyError(defect_id)


def _script_artifact(submission, criterion):
    language = criterion["language"]
    paths = submission.by_extension(SCRIPT_EXTENSIONS[language])
    files = submission.files
    findings = []
    if language == "python_selenium":
        tasks, errors = inspect_selenium(paths)
        submission.errors.update({files[path]: error for path, error in errors.items()})
        task_facts = {
            "A7-01": "FX-RETURN-FEE 105.00 断言",
            "A7-02": "FX-RETURN-ZERO 100.00 断言",
            "A7-03": "FX-WARN-LOW FX-WARN-EQ FX-WARN-HIGH 建议入库",
            "A7-04": "FX-PRICE 总结存 23.40",
        }
        findings = [task_facts[task] for task in tasks]
        count = len(tasks)
        details = {"tasks": {task: sorted(files[path] for path in paths) for task, paths in sorted(tasks.items())}}
    elif language == "java_junit":
        result = inspect_junit(paths)
        submission.errors.update({files[path]: error for path, error in result.pop("errors").items()})
        boundaries = set(result["boundary_cases"])
        if result["implementation"] and "zero_floor" in boundaries:
            findings.append("SettlementRule amount 50000 实付归零")
        if "invalid_inputs" in boundaries:
            findings.append("IllegalArgumentException assertThrows")
        if {"threshold", "rounding", "coupon"} <= boundaries:
            findings.append("49999 50010 优惠券")
        count = len(findings)
        details = result
        for key in ("implementation", "tests"):
            details[key] = [files[path] for path in result[key]]
    elif language == "jmeter":
        details = {}
        for path in paths:
            plan = submission.parse(path, inspect_jmeter)
            if plan is None:
                continue
            details[files[path]] = plan
            stock_warning = any(
                sampler["method"] and sampler["method"].upper() == "GET"
                and "findstockwarningcount" in folded(sampler["path"] or "")
                for sampler in plan["samplers"]
            )
            if plan["thread_groups"] and stock_warning and plan["assertions"]:
                facts = "ThreadGroup findStockWarningCount Assertion"
                findings.append(facts + (" X-Access-Token" if plan["session_header"] else ""))
        count = int(bool(findings))
    elif language == "loadrunner":
        details = {}
        for path in paths:
            result = submission.parse(path, inspect_loadrunner)
            if result and result["transactions"] and result["requests"]:
                details[files[path]] = result
                if result["response_checks"] and result["stock_warning_request"]:
                    findings.append("lr_start_transaction lr_end_transaction findStockWarningCount 响应检查")
        count = int(bool(findings))
    elif language == "postman":
        details, covered = {}, set()
        for path in paths:
            result = submission.parse(path, inspect_postman)
            if result:
                details[files[path]] = result
                covered.update(result.get("covered_samples", ()))
        if {"FX-WARN-LOW", "FX-WARN-EQ", "FX-WARN-HIGH"} <= covered:
            findings.append("findStockWarningCount FX-WARN-LOW FX-WARN-EQ FX-WARN-HIGH lowCritical")
        if "FX-PRICE" in covered:
            findings.append("getInOutStockCountMoney FX-PRICE totalStock totalCount")
        if covered:
            findings.append("pm.test HTTP 200 业务状态码")
        count = len(covered)
    else:
        raise ValueError(f"不支持的脚本类型：{language}")
    checks = criterion["required_checks"]
    checked = [check["id"] for check in checks if any(semantic_score(fact, check)[0] for fact in findings)]
    score = min(count / criterion["min_tasks"], 1)
    if checks and (language != "postman" or count >= criterion["min_tasks"]):
        score = min(score, len(checked) / len(checks))
    return score, {"task_count": count, "matched_checks": checked, "artifacts": details}


def _evidence_artifact(submission, code, criterion, text):
    paths, embedded = evidence_artifacts(code, criterion, submission.documents[code], submission.files, submission.root)
    metrics = {}
    for path in sorted(paths):
        if path.suffix.lower() == ".jtl" and (stats := submission.jtl_metrics(path)) and stats["sample_count"]:
            metrics[submission.files[path]] = stats
    paths = {path for path in paths if path.suffix.lower() != ".jtl" or submission.files[path] in metrics}
    targets = sorted({submission.files[path] for path in paths} | embedded)
    semantics, details = semantic_score(text, criterion)
    score = semantics * min(len(targets) / criterion["min_evidence_files"], 1)
    return score, {**details, "evidence": targets, "jmeter_results": metrics}


def _professionalism(submission, kind):
    delivered = {code: doc for code, doc in submission.documents.items() if doc}
    if kind == "professionalism_naming":
        valid, invalid = [], []
        for code, documents in delivered.items():
            for doc in documents:
                name = folded(doc.path.stem)
                named = re.fullmatch(rf"(?!xx-)[a-z0-9]+(?:-[a-z0-9]+)*-{code.lower()}-.+", name)
                alternative = re.fullmatch(r"(?!xx-)[a-z0-9]+-软件测试(?:方案|记录)", name)
                (valid if named or alternative else invalid).append(submission.files[doc.path])
        score = len(valid) / (len(valid) + len(invalid)) if valid else 0
        return score, {"matching_files": valid, "other_files": invalid}
    if kind == "professionalism_template":
        matches = {code: template_coverage(code, documents) for code, documents in delivered.items()}
        score = sum(score for score, _, _ in matches.values()) / len(matches) if matches else 0
        return score, {
            "matched_fields": {code: fields for code, (_, fields, _) in matches.items()},
            "missing_fields": {code: fields for code, (_, _, fields) in matches.items()},
        }
    found, missing = report_references(
        (doc for documents in delivered.values() for doc in documents), submission.files, submission.root
    )
    return (len(found) / (len(found) + len(missing)) if found else 0), {"resolved": found, "unresolved": missing}


def _grade_criterion(criterion, code, submission, report_text, cases, bugs, screenshots):
    kind = criterion["kind"]
    if kind == "semantic_concepts":
        if code == "A3":
            return case_structure(cases, criterion)
        return semantic_score(report_text, criterion)
    if kind == "case_coverage":
        return case_coverage(cases, criterion)
    if kind == "bug_coverage":
        return score_bug_coverage(bugs, criterion, screenshots)
    if kind == "terminology":
        terms = criterion["terms"]
        hits = terminology(terms, submission.documents[code])
        return len(hits) / len(terms), {"matched_terms": hits}
    if kind == "script_artifact":
        return _script_artifact(submission, criterion)
    if kind == "evidence_artifact":
        return _evidence_artifact(submission, code, criterion, report_text)
    if kind in {"professionalism_naming", "professionalism_template", "professionalism_references"}:
        return _professionalism(submission, kind)
    raise ValueError(f"不支持的评分项：{kind}")


def grade_submission(submission_dir: Path, rubric: dict) -> dict:
    """Grade the saved submission using the rubric for its ERP version."""
    if not submission_dir.is_dir():
        raise NotADirectoryError(submission_dir)
    sections = rubric["sections"]
    submission = Submission(submission_dir, sections)
    cases = submission.records("A3", "case")
    bugs, screenshots, extra_defects = collect_defects(
        submission.records("A4", "bug"), rubric["expected_defects"], submission.files, submission_dir,
        submission.jtl_metrics,
    )
    expected_defects = {defect["id"]: defect for defect in rubric["expected_defects"]}
    result_sections, missing_deliverables, deductions = [], [], []
    for section in sections:
        code = section["code"]
        paths = submission.deliverables[code]
        missing = code != "PROF" and not paths
        if missing:
            missing_deliverables.append(code)
        text = report_content(code, submission.documents[code]) if code != "PROF" else ""
        criterion_scores = []
        for criterion in section["criteria"]:
            if missing:
                ratio, details = 0, {"reason": "missing_deliverable"}
            elif code != "PROF" and not submission.documents[code]:
                ratio, details = 0, {"reason": "unreadable_deliverable"}
            else:
                ratio, details = _grade_criterion(criterion, code, submission, text, cases, bugs, screenshots)
            scored = {
                "id": criterion["id"], "name": criterion["name"], "kind": criterion["kind"],
                "score": round(criterion["max_score"] * ratio, 2),
                "max_score": criterion["max_score"], "details": details,
            }
            if criterion["kind"] == "script_artifact":
                scored["language"] = criterion["language"]
            criterion_scores.append(scored)
            if scored["score"] < scored["max_score"]:
                deductions.append(deduction_annotation(section, criterion, scored, submission, expected_defects))
        result_sections.append({
            "code": code, "section_group": section["section_group"], "title": section["title"],
            "score": round(sum(item["score"] for item in criterion_scores), 2), "max_score": section["max_score"],
            "missing": missing, "deliverables": paths, "criteria": criterion_scores,
        })
    return _settle_score({
        "schema_version": rubric["schema_version"],
        "version_id": rubric["version_id"],
        "version_name": rubric["version_name"],
        "base_score": round(sum(section["score"] for section in result_sections), 2),
        "base_max_score": rubric["base_max_score"],
        "extra_bug_point": rubric["extra_bug_point"],
        "grade_tiers": deepcopy(rubric["grade_tiers"]),
        "sections": result_sections,
        "missing_deliverables": missing_deliverables,
        "deduction_annotations": deductions,
        "extra_defects": extra_defects,
        "file_errors": submission.errors,
    })
