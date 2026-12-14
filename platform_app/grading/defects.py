import hashlib
import re

from .evidence import row_evidence
from .parsers import IMAGE_EXTENSIONS
from .records import defect_keys, record_text, reproducible
from .semantic import canonical, canonical_hits, concept_hits, folded


def reference_defect(fields, expected_defects):
    text = record_text(fields, include_expected=False)
    symptom = " ".join(fields.get(field, "") for field in ("title", "summary", "actual"))
    phase_groups = [["审核前"], ["审核后"]]
    steps = re.sub(
        r"(审核)\s+[a-z0-9_-]+\s*(前|后)", r"\1\2", folded(fields.get("steps", ""))
    )
    phase = set(concept_hits(symptom + "\n" + steps, phase_groups))
    canonical_text = canonical(text)
    canonical_symptom = canonical(symptom)
    matches = []
    for defect in expected_defects:
        groups = defect["semantic_concepts"]
        if not canonical_hits(canonical_symptom, groups[-1:]):
            continue
        if phase:
            reference_phase = concept_hits(defect["title"], phase_groups)
            if reference_phase and phase.isdisjoint(reference_phase):
                continue
        sample_code = defect["sample_code"]
        sample = canonical_hits(canonical_text, [[sample_code]])
        if not sample and previous_version_sample(text, sample_code):
            continue
        hits = set(canonical_hits(canonical_text, groups))
        if len(hits) == len(groups) or (sample and set(range(1, len(groups))) <= hits):
            matches.append((bool(sample), len(hits) / len(groups), len(groups), defect["id"]))
    return max(matches)[-1] if matches else None


def previous_version_sample(text, sample):
    _, dash, suffix = folded(sample).partition("-")
    return bool(dash and re.search(rf"(?<![a-z0-9-])[a-z][a-z0-9]*-{re.escape(suffix)}(?![a-z0-9-])", folded(text)))


def score_bug_coverage(matched, criterion, screenshot_ids):
    expected = set(criterion["defect_ids"])
    key = set(criterion["key_defect_ids"])
    required_fields = criterion["required_fields"]
    ids = expected.intersection(matched)
    key_hits = ids & key
    complete = {
        defect_id for defect_id in ids
        if any(all(row.get(field) for field in required_fields) for row in matched[defect_id])
    }
    scores = [len(ids) / len(expected), len(complete) / len(expected)] if expected else [0]
    if key:
        scores.append(len(key_hits) / len(key))
    return sum(scores) / len(scores), {
        "matched_defect_ids": sorted(ids),
        "matched_key_defect_ids": sorted(key_hits),
        "complete_defect_ids": sorted(complete),
        "defects_with_screenshots": sorted(ids & screenshot_ids),
    }


def _verified_performance(fields, paths, inspect_jtl, spec):
    report = folded(" ".join(fields.get(name, "") for name in ("actual", "summary", "evidence")))
    observations = " ".join(fields.get(name, "") for name in ("title", "summary", "steps", "actual"))
    samples = [
        spec[key]["sample_code"] for key in ("control_sample", "slow_sample")
        if concept_hits(observations, [[spec[key]["sample_code"]]])
    ]
    if len(samples) != 1:
        return False
    actual_p95 = re.search(r"\bp95\s*(?:耗时|是|为|=|:)?\s*(\d+(?:\.\d+)?)\s*(?:ms|毫秒)", report)
    actual_error = re.search(r"(?:错误率|error rate)\s*(?:是|为|=|:)?\s*(\d+(?:\.\d+)?)\s*%", report)
    for path in paths:
        if path.suffix.lower() != ".jtl":
            continue
        stats = inspect_jtl(path)
        if not stats or stats["sample_count"] < spec["sample_count"]:
            continue
        if stats["scenarios"] != [[spec["request_path"].lower(), samples[0].upper()]]:
            continue
        if actual_p95 and stats["p95_ms"] > spec["p95_limit_ms"] and float(actual_p95[1]) == stats["p95_ms"]:
            return True
        if (actual_error and stats["error_rate"] > spec["max_error_rate_pct"]
                and float(actual_error[1]) == round(stats["error_rate"], 2)):
            return True
    return False


def collect_defects(records, expected_defects, submission, performance_spec):
    matched, screenshot_ids, candidates = {}, set(), {}
    fingerprints = {}
    for document, fields in records:
        defect_id = reference_defect(fields, expected_defects)
        linked, inline = row_evidence(document, fields, submission)
        if defect_id:
            matched.setdefault(defect_id, []).append(fields)
            if any(path.suffix.lower() in IMAGE_EXTENSIONS for path in linked) or any(
                "#" in reference for reference in inline
            ):
                screenshot_ids.add(defect_id)
            continue
        steps = fields.get("steps", "")
        if not steps or not reproducible(steps) or not (linked or inline):
            continue
        keys = defect_keys(fields)
        defect_id = next(
            (fingerprints[key] for key in keys if key in fingerprints),
            "extra-" + hashlib.sha256(repr(keys[0]).encode()).hexdigest()[:16],
        )
        for key in keys:
            fingerprints[key] = defect_id
        evidence = {submission.files[path] for path in linked} | inline
        verified = _verified_performance(fields, linked, submission.jtl_metrics, performance_spec)
        if defect_id in candidates:
            candidate = candidates[defect_id]
            candidate["evidence"] = sorted(evidence | set(candidate["evidence"]))
            if verified:
                candidate.update(status="verified", verification_source="auto")
            continue
        candidates[defect_id] = {
            "id": defect_id,
            "title": fields.get("title") or fields.get("summary") or steps.splitlines()[0],
            "module": fields.get("module", ""),
            "steps": steps,
            "expected": fields.get("expected", ""),
            "actual": fields.get("actual", ""),
            "evidence": sorted(evidence),
            "status": "verified" if verified else "pending_review",
            "verification_source": "auto" if verified else "pending",
        }
    return matched, screenshot_ids, list(candidates.values())
