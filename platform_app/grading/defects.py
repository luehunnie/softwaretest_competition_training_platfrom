import hashlib
import re

from .evidence import row_evidence
from .parsers import IMAGE_EXTENSIONS
from .records import defect_keys, record_text, reproducible
from .semantic import concept_hits, folded


def reference_defect(fields, expected_defects):
    text = record_text({name: value for name, value in fields.items() if name != "expected"})
    symptom = " ".join(fields.get(field, "") for field in ("title", "summary", "actual"))
    phase_groups = [["审核前"], ["审核后"]]
    steps = re.sub(
        r"(审核)\s+[a-z0-9_-]+\s*(前|后)", r"\1\2", folded(fields.get("steps", ""))
    )
    phase = set(concept_hits(symptom + "\n" + steps, phase_groups))
    matches = []
    for defect in expected_defects:
        reference_phase = concept_hits(defect["title"], phase_groups)
        if phase and reference_phase and phase.isdisjoint(reference_phase):
            continue
        groups = defect["semantic_concepts"]
        hits = set(concept_hits(text, groups))
        sample = defect["sample_code"] and concept_hits(text, [[defect["sample_code"]]])
        if not concept_hits(symptom, groups[-1:]):
            continue
        if len(hits) == len(groups) or (sample and set(range(1, len(groups))) <= hits):
            matches.append((bool(sample), len(hits) / len(groups), len(groups), defect["id"]))
    return max(matches)[-1] if matches else None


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


def _verified_performance(fields, paths, inspect_jtl):
    report = folded(" ".join(fields.get(name, "") for name in ("actual", "summary", "evidence")))
    scenario = re.search(r"\bfx-warn-(low|slow)\b", folded(record_text(fields)))
    if not scenario:
        return False
    actual_p95 = re.search(r"\bp95\s*(?:耗时|是|为|=|:)?\s*(\d+(?:\.\d+)?)\s*(?:ms|毫秒)", report)
    actual_error = re.search(r"(?:错误率|error rate)\s*(?:是|为|=|:)?\s*(\d+(?:\.\d+)?)\s*%", report)
    for path in paths:
        if path.suffix.lower() != ".jtl":
            continue
        stats = inspect_jtl(path)
        if not stats or stats["sample_count"] < 50:
            continue
        if stats["scenarios"] != [["findstockwarningcount", scenario[0].upper()]]:
            continue
        if actual_p95 and stats["p95_ms"] > 500 and float(actual_p95[1]) == stats["p95_ms"]:
            return True
        if actual_error and stats["error_rate"] > 1 and float(actual_error[1]) == round(stats["error_rate"], 2):
            return True
    return False


def collect_defects(records, expected_defects, files, root, inspect_jtl):
    matched, screenshot_ids, candidates = {}, set(), {}
    fingerprints = {}
    for document, fields in records:
        defect_id = reference_defect(fields, expected_defects)
        linked, inline = row_evidence(document, fields, files, root)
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
        evidence = {files[path] for path in linked} | inline
        verified = _verified_performance(fields, linked, inspect_jtl)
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
