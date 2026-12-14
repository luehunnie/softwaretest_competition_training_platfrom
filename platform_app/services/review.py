import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from platform_app.config import read_json
from platform_app.storage import SCORE_KEYS, file_entries

from . import ApiError
from .runner import java_programs, junit_jars

RERUN_SECONDS = 15
ROUND_KEYS = ("round_id", "erp_version", "started_at", "submitted_at", "duration_seconds",
              "elapsed_seconds", "submit_reason")
CODE_SECTIONS = {".py": "A7", ".java": "A11", ".c": "A9", ".jmx": "A9", ".jtl": "A9", ".json": "A13"}
REFERENCE_DOCUMENTS = {"A3": "reference_cases.json", "A4": "reference_defects.json"}
JUNIT_TEST = re.compile(r"@(?:org\.junit\.)?(?:Test|RunWith|ParameterizedTest)\b")


def safe_file(root, relative):
    if not relative or "\x00" in relative or "\\" in relative or PurePosixPath(relative).is_absolute():
        raise ApiError(400, "请提供相对文件路径。")
    if ".." in PurePosixPath(relative).parts or (os.name == "nt" and ":" in relative):
        raise ApiError(400, "文件路径超出可用目录。")
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ApiError(400, "文件路径超出可用目录。")
    if not path.is_file():
        raise ApiError(404, "找不到文件。")
    return path


def mime_type(path):
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def preview(path, relative):
    from platform_app.grading.parsers import DOCUMENT_VIEW_EXTENSIONS, SPREADSHEET_EXTENSIONS, parse_document, read_text

    suffix, content_type = path.suffix.lower(), mime_type(path)
    text, tables, blocks, lines = "", (), [], []
    try:
        if suffix in DOCUMENT_VIEW_EXTENSIONS | SPREADSHEET_EXTENSIONS:
            document = parse_document(path)
            text, tables = document.text, document.tables
            if suffix in DOCUMENT_VIEW_EXTENSIONS:
                kind = "document"
                blocks = document.blocks
            else:
                kind = "spreadsheet"
                blocks = [{"type": "table", "rows": table} for table in tables]
        elif content_type.startswith("image/"):
            kind = "image"
        else:
            kind = "code" if suffix in CODE_SECTIONS else "text"
            text = read_text(path)
            lines = [{"line": number, "text": line} for number, line in enumerate(text.splitlines(), 1)]
    except Exception as exc:
        raise ApiError(422, f"无法预览此文件：{exc}") from exc
    return {
        "path": relative, "mime_type": content_type, "view_kind": kind, "text": text, "tables": tables,
        "blocks": [{**block, "index": index} for index, block in enumerate(blocks, 1)], "lines": lines,
    }


def _postman_kind(submission):
    name, text = submission["path"].lower(), submission["text"]
    if "postman_environment" in name or re.search(r'"_postman_variable_scope"\s*:\s*"environment"', text):
        return "environment"
    if "postman" in name or "postman.com/json/collection" in text:
        return "collection"
    return None


def _submission_section(grade, submission):
    from platform_app.grading.engine import deliverable_codes

    relative = submission["path"]
    sections = {section["code"]: section for section in grade["sections"]}
    for section in sections.values():
        if relative in section["deliverables"]:
            return section

    for annotation in grade.get("deduction_annotations", ()):
        code = annotation["section_code"]
        if code != "PROF" and relative in annotation["deliverable_paths"]:
            return sections[code]

    path = PurePosixPath(relative)
    suffix = path.suffix.lower()
    codes = deliverable_codes(path.name) or deliverable_codes(relative)
    if suffix in CODE_SECTIONS and (suffix != ".json" or _postman_kind(submission)):
        codes.append(CODE_SECTIONS[suffix])
    return next((sections[code] for code in codes if code in sections), None)


def _submission_annotations(grade, submission, section):
    from platform_app.grading.artifacts import SCRIPT_EXTENSIONS

    related = set()
    relative, kind = submission["path"], submission["view_kind"]
    if section:
        if kind in ("document", "spreadsheet", "text"):
            related = {criterion["id"] for criterion in section["criteria"]}
        elif kind == "code":
            suffix = PurePosixPath(relative).suffix.lower()
            related = {
                criterion["id"] for criterion in section["criteria"]
                if suffix == SCRIPT_EXTENSIONS.get(criterion.get("language"))
                or (suffix == ".jtl" and criterion["kind"] == "evidence_artifact" and "jmeter" in criterion["id"])
            }
    return [
        annotation for annotation in grade.get("deduction_annotations", ())
        if relative in annotation["deliverable_paths"]
        or (section and annotation["section_code"] == section["code"] and annotation["criterion_id"] in related)
    ]


def _reference_match(files, submission, section):
    source = PurePosixPath(submission["path"])
    paths = [PurePosixPath(entry["path"]) for entry in files]
    exact = next((path for path in paths if path.name.casefold() == source.name.casefold()), None)
    if exact:
        return exact.as_posix()
    code = section["code"] if section else None
    if code in REFERENCE_DOCUMENTS:
        return REFERENCE_DOCUMENTS[code]
    if submission["view_kind"] == "code":
        suffix = source.suffix.lower()
        candidates = [path for path in paths if path.suffix.lower() == (".jmx" if suffix == ".jtl" else suffix)]
        if suffix == ".json":
            postman = _postman_kind(submission) or ("collection" if code == "A13" else None)
            candidates = [path for path in candidates if postman and f"postman_{postman}" in path.name]
        if suffix == ".java":
            is_test = source.stem.endswith("Test") or bool(JUNIT_TEST.search(submission["text"]))
            candidates.sort(key=lambda path: path.stem.endswith("Test") != is_test)
        if candidates:
            return candidates[0].as_posix()
    return "reference_summary.md"


def _run(command, directory, deadline):
    process_options = {
        "cwd": directory, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE,
        "encoding": "utf-8", "errors": "replace", "start_new_session": os.name != "nt",
    }
    with subprocess.Popen(command, **process_options) as process:
        try:
            stdout, stderr = process.communicate(timeout=max(0, deadline - time.monotonic()))
            return process.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                subprocess.run(["taskkill.exe", "/F", "/T", "/PID", str(process.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if process.poll() is None:
                    process.kill()
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    process.wait()
            stdout, stderr = process.communicate()
            return 124, stdout, stderr + f"\n重跑超时（{RERUN_SECONDS} 秒）。"


def _java_test_source(script, snapshot, class_name):
    if script.stem.endswith("Test") or JUNIT_TEST.search(script.read_text(encoding="utf-8-sig")):
        return script
    test_name = script.stem + "Test.java"
    sibling = script.with_name(test_name)
    if sibling.is_file():
        return sibling
    for name in dict.fromkeys((test_name, class_name + "Test.java")):
        candidates = list(snapshot.rglob(name))
        if len(candidates) == 1:
            return candidates[0]
    raise ApiError(400, "请选择归档中的 JUnit 测试源文件。")


def _java_commands(config, script, snapshot, classes):
    javac, java = java_programs()
    jars = junit_jars(config)
    if not javac or not java or not all(jar.is_file() for jar in jars):
        raise ApiError(409, "重跑 JUnit 需要 JDK、JUnit 4.13.2 和 Hamcrest。")
    package = re.search(r"(?m)^\s*package\s+([\w.]+)\s*;", script.read_text(encoding="utf-8-sig"))
    source_root = script.parent
    qualified_name = script.stem
    if package:
        qualified_name = f"{package[1]}.{script.stem}"
        for part in reversed(package[1].split(".")):
            if source_root == snapshot or source_root.name != part:
                break
            source_root = source_root.parent
    source_roots = [source_root]
    for parent in source_root.parents:
        if not parent.is_relative_to(snapshot):
            break
        main_sources = parent / "src/main/java"
        if main_sources.is_dir():
            source_roots.append(main_sources)
            break
    classpath = os.pathsep.join(map(str, jars))
    compile_command = [
        javac, "-encoding", "UTF-8", "-cp", classpath, "-sourcepath", os.pathsep.join(map(str, source_roots)),
        "-d", str(classes), str(script),
    ]
    test_command = [
        java, "-cp", str(classes) + os.pathsep + classpath, "org.junit.runner.JUnitCore", qualified_name,
    ]
    return compile_command, test_command


class Review:
    def __init__(self, config, storage):
        self.config = config
        self.storage = storage

    def history(self):
        return {"rounds": [
            {
                **{key: record[key] for key in ROUND_KEYS},
                **{key: record["grade"][key] for key in SCORE_KEYS},
            }
            for record in self.storage.submitted_rounds()
        ]}

    def _submitted_round(self, round_id, *, with_grade=False):
        record = self.storage.round(round_id, with_grade=with_grade)
        if not record or record["state"] != "submitted":
            raise ApiError(404, "找不到已交卷的训练轮次。")
        return record

    def _reference_index(self, record):
        return self.config.version_dir / self.config.versions[record["erp_version"]]["reference_answer"]

    def detail(self, round_id):
        record = self._submitted_round(round_id, with_grade=True)
        return {
            **{key: record[key] for key in ROUND_KEYS}, "grade": record["grade"],
            "submission_files": file_entries(self.storage.archive_dir(round_id)),
            "reference_files": read_json(self._reference_index(record))["files"],
        }

    def file(self, round_id, kind, relative):
        return safe_file(self._file_root(self._submitted_round(round_id), kind), relative)

    def _file_root(self, record, kind):
        return (
            self.storage.archive_dir(record["round_id"]) if kind == "submission-file"
            else self._reference_index(record).parent
        )

    def _preview(self, record, kind, relative):
        root = self._file_root(record, kind)
        path = safe_file(root, relative)
        return preview(path, path.relative_to(root).as_posix())

    def _submission_preview(self, record, relative):
        data = self._preview(record, "submission-file", relative)
        grade = record["grade"]
        section = _submission_section(grade, data)
        data["annotations"] = _submission_annotations(grade, data, section)
        return data, section

    def file_preview(self, round_id, kind, relative):
        record = self._submitted_round(round_id, with_grade=kind == "submission-file")
        if kind == "submission-file":
            return self._submission_preview(record, relative)[0]
        return self._preview(record, "reference-file", relative)

    def compare(self, round_id, submission_path, reference_path):
        record = self._submitted_round(round_id, with_grade=True)
        submission, section = self._submission_preview(record, submission_path)
        if reference_path is None:
            files = read_json(self._reference_index(record))["files"]
            reference_path = _reference_match(files, submission, section)
        reference = self._preview(record, "reference-file", reference_path)
        return {"submission": submission, "reference": reference, "section_summary": section}

    def verify(self, round_id, defect_id, verified, note):
        from platform_app.grading import apply_extra_defect_verification

        with self.storage.lock:
            record = self._submitted_round(round_id, with_grade=True)
            try:
                grade = apply_extra_defect_verification(record["grade"], defect_id, verified, note)
            except KeyError as exc:
                raise ApiError(404, "找不到该额外缺陷。") from exc
            record["grade"] = grade
            self.storage.save_round(record)
        return grade

    def rerun(self, round_id, relative, kind):
        record = self._submitted_round(round_id)
        archive = self.storage.archive_dir(round_id)
        script = safe_file(archive, relative)
        language = {".py": "python", ".java": "junit"}.get(script.suffix.lower())
        if language is None or kind not in ("auto", language):
            raise ApiError(400, "请选择归档中的 Python 脚本或 Java/JUnit 测试源文件。")
        with TemporaryDirectory(prefix="erp-training-") as directory:
            snapshot = Path(directory) / "submission"
            shutil.copytree(archive, snapshot)
            script = snapshot / script.relative_to(archive)
            started = time.monotonic()
            deadline = started + RERUN_SECONDS
            if language == "python":
                command = [sys.executable, "-B", str(script)]
                code, stdout, stderr = _run(command, script.parent, deadline)
            else:
                version = self.config.versions[record["erp_version"]]
                rubric = read_json(self.config.version_dir / version["rubric"])
                script = _java_test_source(script, snapshot, rubric["artifact_specs"]["A11"]["class_name"])
                command, test_command = _java_commands(self.config, script, snapshot, Path(directory) / "classes")
                code, stdout, stderr = _run(command, script.parent, deadline)
                if code == 0:
                    command = test_command
                    code, output, errors = _run(command, script.parent, deadline)
                    stdout += output
                    stderr += errors
            return {
                "exit_code": code, "stdout": stdout, "stderr": stderr, "command": command,
                "duration_ms": round((time.monotonic() - started) * 1000),
            }
