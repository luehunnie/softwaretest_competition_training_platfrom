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
from platform_app.storage import file_entries

from . import ApiError
from .runner import java_programs, junit_jars

RERUN_SECONDS = 15
SCORE_KEYS = ("base_score", "extra_score", "total_score", "grade_tier")
ROUND_KEYS = ("round_id", "erp_version", "started_at", "submitted_at", "duration_seconds",
              "elapsed_seconds", "submit_reason")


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
    from platform_app.grading.parsers import DOCUMENT_EXTENSIONS, parse_document, read_text

    try:
        if path.suffix.lower() in DOCUMENT_EXTENSIONS:
            document = parse_document(path)
            text, tables = document.text, document.tables
        else:
            text, tables = read_text(path), ()
    except Exception as exc:
        raise ApiError(422, f"无法预览此文件：{exc}") from exc
    return {"path": relative, "mime_type": mime_type(path), "text": text, "tables": tables}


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


def _java_commands(config, script, snapshot, classes):
    javac, java = java_programs()
    jars = junit_jars(config)
    if not java or not all(jar.is_file() for jar in jars):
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

    def _submitted_round(self, round_id):
        record = self.storage.round(round_id)
        if not record or record["state"] != "submitted":
            raise ApiError(404, "找不到已交卷的训练轮次。")
        return record

    def _reference_index(self, record):
        return self.config.version_dir / self.config.versions[record["erp_version"]]["reference_answer"]

    def detail(self, round_id):
        record = self._submitted_round(round_id)
        return {
            **{key: record[key] for key in ROUND_KEYS}, "grade": record["grade"],
            "submission_files": file_entries(self.storage.archive_dir(round_id)),
            "reference_files": read_json(self._reference_index(record))["files"],
        }

    def file(self, round_id, kind, relative):
        record = self._submitted_round(round_id)
        root = (
            self.storage.archive_dir(round_id) if kind == "submission-file"
            else self._reference_index(record).parent
        )
        return safe_file(root, relative)

    def verify(self, round_id, defect_id, verified, note):
        from platform_app.grading import apply_extra_defect_verification

        with self.storage.lock:
            record = self._submitted_round(round_id)
            try:
                grade = apply_extra_defect_verification(record["grade"], defect_id, verified, note)
            except KeyError as exc:
                raise ApiError(404, "找不到该额外缺陷。") from exc
            record["grade"] = grade
            self.storage.save_round(record)
        return grade

    def rerun(self, round_id, relative, kind):
        self._submitted_round(round_id)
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
