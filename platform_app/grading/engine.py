import re
import struct
from collections import defaultdict
from copy import deepcopy
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit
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
from .evidence import evidence_artifacts, report_references, usable_evidence
from .parsers import DOCUMENT_EXTENSIONS, parse_document
from .records import extract_records
from .semantic import canonical, folded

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
        self.usable_evidence = cache(usable_evidence)
        self.by_name = defaultdict(list)
        self.by_relative = defaultdict(list)
        self.by_extension = defaultdict(list)
        for path, relative in self.files.items():
            suffix = path.suffix.lower()
            self.by_name[folded(path.name)].append(path)
            self.by_relative[folded(relative)].append(path)
            self.by_extension[suffix].append(path)
            if suffix in DOCUMENT_EXTENSIONS and (code := _deliverable_section(path, relative, sections)):
                self.deliverables[code].append(relative)
                document = self.parse(path, parse_document)
                if document is not None:
                    self.documents[code].append(document)

    def parse(self, path, parser):
        try:
            return parser(path)
        except _FORMAT_ERRORS as exc:
            self.errors[self.files[path]] = str(exc)
            return None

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
    relative = folded(relative)
    codes = set(deliverable_codes(path.name))
    matches = [
        (section["code"] in codes, len(re.sub(r"[*?\[\]]", "", pattern)), section["code"])
        for section in sections if not codes or section["code"] in codes
        for pattern in section["deliverable_patterns"]
        if fnmatchcase(name, folded(pattern)) or fnmatchcase(relative, folded(pattern))
    ]
    return max(matches)[-1] if matches else None


def calculate_grade_tier(total_score: float, grade_tiers) -> str:
    return _grade_tier(total_score, grade_tiers)["label"]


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
            return _settle_score(result)
    raise KeyError(defect_id)


def _script_artifact(submission, criterion, specs):
    language = criterion["language"]
    paths = submission.by_extension[SCRIPT_EXTENSIONS[language]]
    files = submission.files
    checks = criterion["required_checks"]
    minimum = criterion["min_tasks"]
    if language == "python_selenium":
        tasks, errors = inspect_selenium(paths, specs["A7"])
        submission.errors.update({files[path]: error for path, error in errors.items()})
        count = len(tasks)
        checked = [check["id"] for check in checks if check["id"] in tasks]
        ratio = min(count / minimum, 1)
        details = {"tasks": {task: sorted(files[path] for path in paths) for task, paths in sorted(tasks.items())}}
    elif language == "java_junit":
        spec = specs["A11"]
        details = inspect_junit(paths, spec)
        submission.errors.update({files[path]: error for path, error in details.pop("errors").items()})
        covered = set(details["boundary_cases"])
        returns = {case["id"] for case in spec["boundary_cases"] if "expected" in case}
        throws = {case["id"] for case in spec["boundary_cases"] if "throws" in case}
        scores = {
            "A11-rule": float(bool(details["implementation"])),
            "A11-boundary": len(covered & throws) / len(throws),
            "A11-rounding": len(covered & returns) / len(returns),
        }
        checked = [check["id"] for check in checks if scores[check["id"]] == 1]
        count = len(checked)
        ratio = min(sum(scores[check["id"]] for check in checks) / minimum, 1)
        details["missing_boundary_cases"] = [case["id"] for case in spec["boundary_cases"] if case["id"] not in covered]
        for key in ("implementation", "tests"):
            details[key] = [files[path] for path in details[key]]
    elif language in {"jmeter", "loadrunner"}:
        inspect = inspect_jmeter if language == "jmeter" else inspect_loadrunner
        spec = specs["A9"]
        token_header = specs["A13"]["token_header"]
        details = {
            files[path]: result for path in paths
            if (result := submission.parse(path, lambda path: inspect(path, spec, token_header))) is not None
        }
        count = int(any(result["matched"] for result in details.values()))
        checked = [check["id"] for check in checks] if count else []
        ratio = min(count / minimum, 1)
    elif language == "postman":
        spec = specs["A13"]
        details = {
            files[path]: result for path in paths
            if (result := submission.parse(path, lambda path: inspect_postman(path, spec)))
        }
        covered = {request_id for result in details.values() for request_id in result.get("covered_requests", ())}
        facts = " ".join(
            f"{request['path']} {request['sample_code']} pm.test HTTP {request['assertions']['http_status']} "
            + " ".join(request["assertions"])
            for request in spec["requests"] if request["id"] in covered
        )
        facts = canonical(facts)
        checked = [check["id"] for check in checks if semantic_score(facts, check)[0]]
        count = len(covered)
        ratio = min(count / minimum, 1)
    else:
        raise ValueError(f"不支持的脚本类型：{language}")
    return ratio, {"task_count": count, "matched_checks": checked, "artifacts": details}


def _evidence_artifact(submission, code, criterion, text, performance):
    paths, embedded = evidence_artifacts(code, criterion, submission)
    metrics = {}
    accepted = {path for path in paths if path.suffix.lower() != ".jtl"}
    performance_path = performance["request_path"].lower()
    control = performance["control_sample"]["sample_code"].upper()
    slow = performance["slow_sample"]["sample_code"].upper()
    for path in sorted(paths):
        if path.suffix.lower() == ".jtl" and (stats := submission.jtl_metrics(path)) and stats["sample_count"]:
            metrics[submission.files[path]] = stats
            counts = {"replay": performance["replay_users"] * performance["replay_iterations"],
                      "load": performance["sample_count"]}
            if (
                stats["scenarios"] == [[performance_path, control]]
                and (stats["sample_count"] == counts["replay"] or stats["sample_count"] >= counts["load"])
            ) or (stats["scenarios"] == [[performance_path, slow]] and stats["sample_count"] >= counts["load"]):
                accepted.add(path)
    targets = sorted({submission.files[path] for path in accepted} | embedded)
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
        (doc for documents in delivered.values() for doc in documents), submission
    )
    return (len(found) / (len(found) + len(missing)) if found else 0), {"resolved": found, "unresolved": missing}


def _performance_criterion(criterion, spec):
    if criterion["id"] != "A9-strategy":
        return criterion
    limit, samples = spec["p95_limit_ms"], spec["sample_count"]
    groups = [
        ["回放", f"{spec['replay_users']}虚拟用户", f"{spec['replay_iterations']}次"],
        [spec["control_sample"]["sample_code"]],
        [spec["slow_sample"]["sample_code"]],
        [f"{spec['ramp_up_seconds']}秒", "升压", "ramp-up"],
        [f"{samples}样本", f"{samples}个样本", f"{samples}条样本", f"每人{spec['iterations']}次"],
        [f"{limit}ms", f"{limit}毫秒"],
        [f"{spec['max_error_rate_pct']}%"],
        [f"{spec['users']}用户", f"{spec['users']}虚拟用户", f"{spec['users']}个用户"],
    ]
    return {**criterion, "concept_groups": groups, "min_groups": len(groups)}


def _grade_criterion(criterion, code, submission, report_text, cases, bugs, screenshots, artifact_specs):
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
        return _script_artifact(submission, criterion, artifact_specs)
    if kind == "evidence_artifact":
        return _evidence_artifact(submission, code, criterion, report_text, artifact_specs["A9"])
    if kind in {"professionalism_naming", "professionalism_template", "professionalism_references"}:
        return _professionalism(submission, kind)
    raise ValueError(f"不支持的评分项：{kind}")


def grade_submission(submission_dir: Path, rubric: dict, manifest: dict) -> dict:
    """Grade the saved submission using the rubric for its ERP version."""
    if not submission_dir.is_dir():
        raise NotADirectoryError(submission_dir)
    sections = rubric["sections"]
    artifact_specs = rubric["artifact_specs"]
    expected_defects = {defect["id"]: defect for defect in rubric["expected_defects"]}
    if (
        rubric["version_id"] != manifest["version_id"]
        or artifact_specs["business_date"] != manifest["business_date"]
        or set(expected_defects) != set(manifest["defect_ids"])
    ):
        raise ValueError("评分表与本轮 ERP 版本清单不一致。")
    performance = artifact_specs["A9"]
    endpoint = next(request for request in artifact_specs["A13"]["requests"]
                    if (request["path"], request["method"]) == (performance["path"], performance["method"]))
    performance = {
        **performance,
        "http_status": endpoint["assertions"]["http_status"],
        "code": endpoint["assertions"]["code"],
        "request_path": urlsplit(performance["base_url"]).path.rstrip("/") + performance["path"],
    }
    artifact_specs = {**artifact_specs, "A9": performance}
    submission = Submission(submission_dir, sections)
    cases = submission.records("A3", "case")
    bugs, screenshots, extra_defects = collect_defects(
        submission.records("A4", "bug"), [expected_defects[defect_id] for defect_id in manifest["defect_ids"]],
        submission, performance,
    )
    result_sections, missing_deliverables, deductions = [], [], []
    for section in sections:
        code = section["code"]
        paths = submission.deliverables[code]
        missing = code != "PROF" and not paths
        if missing:
            missing_deliverables.append(code)
        text = canonical(report_content(code, submission.documents[code])) if code not in {"A3", "PROF"} else ""
        criterion_scores = []
        for criterion in section["criteria"]:
            if code == "A9":
                criterion = _performance_criterion(criterion, performance)
            if missing:
                ratio, details = 0, {"reason": "missing_deliverable"}
            elif code != "PROF" and not submission.documents[code]:
                ratio, details = 0, {"reason": "unreadable_deliverable"}
            else:
                ratio, details = _grade_criterion(
                    criterion, code, submission, text, cases, bugs, screenshots, artifact_specs,
                )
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
        "version_id": manifest["version_id"],
        "version_name": manifest["version_name"],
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
