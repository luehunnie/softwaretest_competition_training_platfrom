import posixpath
import re
from pathlib import Path
from urllib.parse import unquote

from .parsers import IMAGE_EXTENSIONS
from .semantic import folded

LOG_EXTENSIONS = {".log", ".txt", ".jtl", ".json", ".csv"}
REFERENCE_EXTENSIONS = IMAGE_EXTENSIONS | LOG_EXTENSIONS | {".py", ".java", ".jmx", ".c"}
_EXTENSIONS = "|".join(sorted(extension[1:] for extension in REFERENCE_EXTENSIONS))
_REFERENCE = re.compile(rf"""(?<![\w.])(?:[\w.@+-]+[/\\])*[\w.@+-]+\.(?:{_EXTENSIONS})(?![\w.])""", re.I)
_QUOTED = re.compile(rf"""[`"“]([^`"”\r\n<>|]+\.(?:{_EXTENSIONS}))[`"”]""", re.I)
_FIGURE = re.compile(r"(?:见|参见|如|附|fig(?:ure)?\.?\s*)图?\s*(\d{1,2})(?!\d)", re.I)
_SECTION_MARK = re.compile(r"(?<![a-z0-9])a(?:11|13|[234579])(?![a-z0-9])")


def reference_names(text, extensions=REFERENCE_EXTENSIONS):
    text = unquote(text)
    references = []
    for match in _QUOTED.finditer(text):
        references.append(match[1])
    text = _QUOTED.sub(" ", text)
    references.extend(match[0].lstrip("./") for match in _REFERENCE.finditer(text))
    return {
        name.replace("\\", "/") for name in references if Path(name).suffix.lower() in extensions
    }


def _candidate_names(reference):
    # 中文正文与文件名之间可能没有空格，例如“见截图.png”。
    yield reference
    for index, char in enumerate(reference):
        if not "\u3400" <= char <= "\u9fff":
            break
        yield reference[index + 1:]


def resolve_reference(reference, document, submission):
    reference = folded(reference)
    if "/" not in reference:
        return {path for name in _candidate_names(reference) for path in submission.by_name.get(name, ())}
    parent = folded(document.path.relative_to(submission.root).parent.as_posix())
    paths = set(submission.by_relative.get(posixpath.normpath(f"{parent}/{reference}"), ()))
    for name in _candidate_names(posixpath.normpath(reference)):
        paths.update(submission.by_relative.get(name, ()))
    return paths


def embedded_reference(reference, document):
    names = {folded(name) for name in (*document.images, *document.image_labels)}
    return any(name in names for name in _candidate_names(folded(reference)))


def _section_text(text, tool):
    if tool is None:
        return text
    blocks = []
    selected = False
    for line in text.splitlines():
        name = folded(line)
        if len(line.strip()) <= 36 and ("jmeter" in name or "loadrunner" in name):
            selected = tool in name
        if selected:
            blocks.append(line)
    return "\n".join(blocks)


def evidence_artifacts(code, criterion, submission):
    documents = submission.documents[code]
    extensions = {extension.lower() for extension in criterion["file_extensions"]}
    criterion_id = criterion["id"]
    tool = next((tool for tool in ("jmeter", "loadrunner") if tool in criterion_id), None)
    paths, embedded = set(), set()
    for document in documents:
        text = _section_text(document.text, tool)
        for reference in reference_names(text, extensions):
            paths.update(resolve_reference(reference, document, submission))
        if extensions & IMAGE_EXTENSIONS and (not tool or text):
            embedded.update(
                f"{submission.files[document.path]}#{name}" for name in document.images
                if Path(name).suffix.lower() in extensions
            )
    for suffix in extensions:
        for path in submission.by_extension[suffix]:
            name = folded(submission.files[path])
            if tool:
                if tool in name or (tool == "jmeter" and suffix == ".jtl"):
                    paths.add(path)
            elif code.lower() in _SECTION_MARK.findall(name):
                paths.add(path)
    paths.difference_update(document.path for document in documents)
    return {path for path in paths if submission.usable_evidence(path)}, embedded


def usable_evidence(path):
    with path.open("rb") as stream:
        header = stream.read(16)
    signatures = {
        ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff",
        ".bmp": b"BM",
    }
    suffix = path.suffix.lower()
    if suffix in signatures:
        return header.startswith(signatures[suffix])
    if suffix == ".webp":
        return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    return bool(header.strip())


def report_references(documents, submission):
    found, missing = set(), set()
    for document in documents:
        for reference in reference_names(document.text, REFERENCE_EXTENSIONS - {".csv", ".txt", ".log", ".jtl"}):
            label = f"{submission.files[document.path]} → {reference}"
            if resolve_reference(reference, document, submission) or embedded_reference(reference, document):
                found.add(label)
            else:
                missing.add(label)
        for number in _FIGURE.findall(document.text):
            label = f"{submission.files[document.path]} → 图 {number}"
            (found if 0 < int(number) <= len(document.images) else missing).add(label)
    return sorted(found), sorted(missing)


def row_evidence(document, fields, submission):
    text = fields.get("evidence", "") + "\n" + fields.get("actual", "")
    references = reference_names(text, IMAGE_EXTENSIONS | LOG_EXTENSIONS)
    linked = {
        path for reference in references
        for path in resolve_reference(reference, document, submission) if submission.usable_evidence(path)
    }
    inline_images = {
        f"{submission.files[document.path]}#{reference}"
        for reference in references if embedded_reference(reference, document)
    }
    inline_images.update(
        f"{submission.files[document.path]}#{document.images[int(number) - 1]}"
        for number in _FIGURE.findall(text) if 0 < int(number) <= len(document.images)
    )
    identifiers = re.findall(
        r"(?<![a-z0-9])(?:TR|FX|SO|PO|RK|CK|SK|FK|SALE|PUR)[-_][a-z0-9][a-z0-9_-]+(?![a-z0-9])"
        r"|(?:单据号|订单号|单号)\s*[:：]?\s*[a-z]*\d{3,}\b"
        r"|HTTP(?:/\d(?:\.\d)?)?\s+[1-5]\d\d\b|[\"']?code[\"']?\s*[:=：]\s*\d{3,}",
        text + "\n" + fields.get("steps", ""), re.I,
    )
    return linked, inline_images | set(identifiers)
