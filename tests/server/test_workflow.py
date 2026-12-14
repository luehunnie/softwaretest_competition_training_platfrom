import csv
import json
import shutil
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

from platform_app.config import Config, ERPInstance, PROJECT_DIR, read_json
from platform_app.grading.parsers import parse_document
from platform_app.server import PlatformServer
from platform_app.services.runner import LocalRunner, check, java_programs, junit_jars
from platform_app.storage import Storage, file_entries

MATERIALS = PROJECT_DIR / "赛后训练资料"
ORIGINAL = MATERIALS / "01 选手材料"
VERSIONS = PROJECT_DIR / "erp_versions"


class FakeERP(BaseHTTPRequestHandler):
    def respond(self, body, status=200):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

    def do_GET(self):
        if self.path == "/healthz":
            self.respond(b"1" if self.server.ready else b"unavailable", 200 if self.server.ready else 503)
        elif self.path == "/api/status":
            self.respond({
                "instance_type": self.server.target, "erp_version": self.server.version,
                "available_versions": [{"version_id": f"v{number:02}"} for number in range(1, 11)],
            })
        else:
            self.respond(b"", 404)

    def do_POST(self):
        fields = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/api/reset" or fields["key"] != "test-reset-key" or fields["confirm"] is not True:
            self.respond(b"", 400)
            return
        self.server.version = fields["version"]
        self.server.rows[:] = [f"初始单据 {self.server.version}"]
        self.respond({"ok": True, "instance_type": self.server.target,
                      "erp_version": self.server.version, "message": "训练数据已恢复"})


class TestToolRunner(LocalRunner):
    __test__ = False

    def configure_tools(self, offline, skip_tool_install, log):
        log(f"测试工具配置 offline={offline} skip_tool_install={skip_tool_install}")

    def check_tools(self):
        return [check(tool, tool, True, "测试工具环境") for tool in (
            "chrome", "jdk", "python", "selenium", "ddt", "pycharm", "eclipse", "jmeter", "junit", "postman", "docker",
        )]


@contextmanager
def serving(server):
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def training(tmp_path, monkeypatch):
    monkeypatch.setenv("ERP_RESET_KEY", "test-reset-key")
    function = ThreadingHTTPServer(("127.0.0.1", 0), FakeERP)
    performance = ThreadingHTTPServer(("127.0.0.1", 0), FakeERP)
    with serving(function), serving(performance):
        instances = []
        for target, instance in (("function", function), ("performance", performance)):
            instance.target = target
            instance.version = "v01"
            instance.rows = ["初始单据 v01"]
            instance.ready = True
            instances.append(ERPInstance(target, "127.0.0.1", instance.server_port, instance.server_port))

        def launch(project_dir=PROJECT_DIR, clock=time.time):
            config = Config(data_dir=tmp_path / "runtime", port=0, project_dir=project_dir,
                            instances=tuple(instances), open_paths=False)
            return serving(PlatformServer(config, runner=TestToolRunner(config), clock=clock))

        yield launch, function, performance


def request(server, path, body=None, status=200, headers=None):
    fields = {"Content-Type": "application/json", **(headers or {})}
    payload = json.dumps(body).encode() if body is not None else None
    try:
        response = urlopen(Request(server.url + path, data=payload, headers=fields), timeout=5)
    except HTTPError as error:
        response = error
    with response:
        data = response.read()
        result = json.loads(data) if response.headers.get_content_type() == "application/json" else data
        assert response.status == status, (path, result)
        return result


def eventually(fetch, condition):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = fetch()
        if condition(result):
            return result
        time.sleep(0.02)
    pytest.fail(f"等待状态超时：{result}")


def prepare(server, **options):
    assert request(server, "/api/environment/setup", {"offline": True, "skip_tool_install": True, **options},
                   status=202)["setup_running"]
    status = eventually(lambda: request(server, "/api/environment/status"), lambda value: not value["setup_running"])
    assert status["ready_to_start"], status
    assert status["last_error"] is None
    return status


def section(grade, code):
    return next(item for item in grade["sections"] if item["code"] == code)


def test_environment_manifest_uses_distinct_default_hosts(tmp_path, monkeypatch):
    for role in ("FUNCTION", "PERFORMANCE"):
        for setting in ("HOST", "BIND", "WEB_PORT", "RESET_HOST", "RESET_PORT"):
            monkeypatch.delenv(f"ERP_{role}_{setting}", raising=False)

    with serving(PlatformServer(Config(data_dir=tmp_path, port=0))) as server:
        manifest = request(server, "/api/session/current")["environment_manifest"]
        for role, ip, purpose in (
            ("function", "127.0.10.1", "功能测试、自动化测试和接口测试"),
            ("performance", "127.0.20.1", "性能测试"),
        ):
            instance = manifest["instances"][role]
            assert (instance["ip"], instance["port"], instance["purpose"]) == (ip, 13000, purpose)
            assert instance["access_url"] == instance["recovery_url"] == f"http://{ip}:13000/"
            assert (instance["reset_ip"], instance["reset_port"], instance["reset_url"]) == (ip, 8080, f"http://{ip}:8080/")
        assert any("ERP_RESET_KEY" in step for step in manifest["reset_instructions"])

    monkeypatch.setenv("ERP_PERFORMANCE_BIND", "192.168.1.20")
    assert Config(data_dir=tmp_path).instances[1].access_url == "http://192.168.1.20:13000/"


def test_reconfigure_restores_both_erp_instances_and_workspace(training, monkeypatch):
    launch, function, performance = training
    versions = iter(("v02", "v10"))
    monkeypatch.setattr("platform_app.services.environment.random.choice", lambda candidates: next(versions))

    def assert_materials(materials, version_id):
        source = VERSIONS / version_id
        expected = {path.name: path.read_bytes() for path in (source / "materials").glob("*.docx")}
        assert {path.name: path.read_bytes() for path in materials.glob("*.docx")} == expected
        assert {path.name for path in materials.iterdir()} == expected.keys() | {"提交模板"}
        assert {path.name: path.read_bytes() for path in (materials / "提交模板").iterdir()} == {
            path.name: path.read_bytes() for path in (ORIGINAL / "提交模板").iterdir()
        }
        manifest = read_json(source / "manifest.json")
        unit_spec = read_json(source / "rubric.json")["artifact_specs"]["A11"]
        a1 = parse_document(materials / "A1-项目需求书.docx").text
        a10 = parse_document(materials / "A10-单元测试要求.docx").text
        assert manifest["business_date"] in a1 and "127.0.10.1:13000" in a1
        assert unit_spec["class_name"] in a10
        return a10

    with launch() as server:
        assert request(server, "/api/health") == {"ok": True}
        assert b"/api/health" in request(server, "/")
        assert b"<svg" in request(server, "/assets/brand/platform-logo-light.svg")
        assert b"<svg" in request(server, "/assets/brand/platform-logo-dark.svg")
        request(server, "/api/session/start", {}, status=409)
        first = prepare(server, function_host="localhost", performance_host="127.0.0.1")
        version = first["prepared_version"]["version_id"]
        assert {item["id"] for item in first["checks"]} >= {
            "chrome", "jdk", "python", "selenium", "ddt", "pycharm", "eclipse", "jmeter", "junit", "postman", "docker",
            "function_healthz", "function_status", "performance_healthz", "performance_status",
        }
        for instance in (function, performance):
            assert instance.rows == [f"初始单据 {version}"]
            instance.rows.append("选手新增单据")
        materials, submission = Path(first["materials_dir"]), Path(first["submission_dir"])
        assert "FreightRule" in assert_materials(materials, version)
        changed = materials / "A1-项目需求书.docx"
        changed.write_bytes(b"modified")
        (materials / "额外文件.txt").touch()
        (submission / "旧项目").mkdir()
        (submission / "旧项目/答卷.txt").touch()

        second = prepare(server)
        new_version = second["prepared_version"]["version_id"]
        assert new_version != version
        for instance in (function, performance):
            assert instance.version == new_version
            assert instance.rows == [f"初始单据 {new_version}"]
        a10 = assert_materials(materials, new_version)
        assert "MovingCostRule" in a10 and "FreightRule" not in a10
        assert list(submission.iterdir()) == []
        assert request(server, "/api/system/open-path", {"target": "materials"})["path"] == str(materials)

        function.rows.append("新单据")
        performance.rows.append("保留的性能数据")
        restored = request(server, "/api/environment/reset-erp", {"target": "function"})
        assert restored["ok"] and restored["erp_version"] == new_version
        assert restored["instances"]["function"]["access_url"] == f"http://127.0.0.1:{function.server_port}/"
        assert len(restored["manual_reset_instructions"]) == 3
        assert function.rows == [f"初始单据 {new_version}"]
        assert performance.rows[-1] == "保留的性能数据"

        performance.ready = False
        assert not request(server, "/api/environment/status")["ready_to_start"]
        request(server, "/api/session/start", {}, status=409)


def test_four_hour_countdown_pause_resume_and_restart(training):
    launch, function, performance = training
    now = [1_800_000_000.0]

    def clock():
        return now[0]

    with launch(clock=clock) as server:
        prepare(server)
        started = request(server, "/api/session/start", {})
        assert (started["state"], started["remaining_seconds"], started["duration_seconds"]) == (
            "running", 14400, 14400,
        )
        manifest = started["environment_manifest"]
        assert manifest["performance_only_notice"] == "性能测试机仅用于性能测试，请勿在性能测试机开展功能/接口修改操作。"
        assert set(item["username"] for item in manifest["accounts"]) == {
            "trainingadmin", "purchaselead", "purchase01", "purchase02", "saleslead", "sales01", "sales02",
            "stocklead", "stock01", "finlead", "fin01",
        }
        assert all(item["password"] and item["role"] and item["department"] for item in manifest["accounts"])
        assert all(item["password"] == server.config.training_password for item in manifest["accounts"])
        assert manifest["instances"]["function"]["port"] == function.server_port
        assert manifest["instances"]["performance"]["reset_url"] == f"http://127.0.0.1:{performance.server_port}/"
        request(server, "/api/session/start", {}, status=409)
        request(server, "/api/environment/setup", {}, status=409)
        now[0] += 123.25
        paused = request(server, "/api/session/pause", {})
        assert (paused["state"], paused["remaining_seconds"]) == ("paused", 14277)
        now[0] += 900
        assert request(server, "/api/session/current")["remaining_seconds"] == paused["remaining_seconds"]
    now[0] += 600
    with launch(clock=clock) as server:
        current = request(server, "/api/session/current")
        assert (current["state"], current["remaining_seconds"], current["round_id"]) == (
            "paused", paused["remaining_seconds"], started["round_id"],
        )
        resumed = request(server, "/api/session/resume", {})
        assert resumed["remaining_seconds"] == paused["remaining_seconds"]
        now[0] += 0.8
        assert request(server, "/api/session/current")["remaining_seconds"] == 14276
    now[0] += 40
    with launch(clock=clock) as server:
        current = request(server, "/api/session/current")
        assert (current["state"], current["remaining_seconds"]) == ("running", 14236)


def test_session_sync_and_archive_skip_links_and_see_current_files(training, tmp_path):
    launch, _, _ = training
    with launch() as server:
        work = Path(prepare(server)["submission_dir"])
        started = request(server, "/api/session/start", {})
        folder = work / "项目"
        folder.mkdir()
        answer = folder / "答卷.txt"
        answer.write_bytes(b"one")
        (work / "文件链接").symlink_to(answer)
        (tmp_path / "外部").mkdir()
        (work / "目录链接").symlink_to(tmp_path / "外部", target_is_directory=True)
        with patch("platform_app.services.session.file_entries", wraps=file_entries) as scan:
            current = request(server, "/api/session/current?files=0")
            assert current["state"] == "running" and current["submission_files"] == []
            scan.assert_not_called()
            files = request(server, "/api/session/current")["submission_files"]
            assert [(item["path"], item["size"]) for item in files] == [("项目/答卷.txt", 3)]
            answer.write_bytes(b"latest")
            assert request(server, "/api/session/current")["submission_files"][0]["size"] == 6
            submitted = request(server, "/api/session/submit", {"confirmed": True, "include_files": False})
            assert scan.call_count == 2
        archive = Path(submitted["submission_dir"])
        assert [item.name for item in archive.iterdir()] == ["项目"]
        assert (archive / "项目/答卷.txt").read_bytes() == b"latest"
        shutil.rmtree(archive)
        assert request(server, f"/api/rounds/{started['round_id']}")["submission_files"] == []


def test_existing_rounds_get_summaries_once(tmp_path):
    storage = Storage(tmp_path)
    score = {"base_score": 90, "extra_score": 1, "total_score": 91, "grade_tier": "测试界扫地僧"}
    record = {"round_id": "first", "state": "submitted", "grade": {**score, "sections": [{"code": "A2"}]}}
    with storage.connect() as database:
        database.execute("DROP TABLE round_summaries")
        database.execute("INSERT INTO rounds VALUES ('first', 'submitted', ?)", (json.dumps(record),))
    assert Storage(tmp_path).round("first") == record
    with patch("platform_app.storage.json.loads", wraps=json.loads) as decode:
        storage = Storage(tmp_path)
        decode.assert_not_called()
        assert list(storage.submitted_rounds()) == [{**record, "grade": score}]
        assert "sections" not in decode.call_args.args[0]


def test_timeout_submits_without_browser_and_marks_missing_a13(training):
    launch, _, _ = training
    with launch() as server:
        prepared = prepare(server)
        submission = Path(prepared["submission_dir"])
        (submission / "07-A2-测试计划.md").write_text("功能环境与性能环境均参与测试。", encoding="utf-8")
        corrupt = "07-A9-性能测试报告.doc"
        (submission / corrupt).write_bytes(b"incomplete Office document")
        started = request(server, "/api/session/start", {"duration_seconds": 1})
        history = eventually(lambda: request(server, "/api/rounds"), lambda data: bool(data["rounds"]))
        assert history["rounds"][0]["submit_reason"] == "timeout"
        assert history["rounds"][0]["elapsed_seconds"] == 1
        current = request(server, "/api/session/current")
        assert (current["state"], current["remaining_seconds"]) == ("submitted", 0)
        detail = request(server, f"/api/rounds/{started['round_id']}")
        grade = detail["grade"]
        a13 = section(grade, "A13")
        assert a13["missing"] and "A13" in grade["missing_deliverables"]
        assert a13["score"] == 0
        assert all(item["score"] == 0 and item["details"]["reason"] == "missing_deliverable" for item in a13["criteria"])
        assert section(grade, "A2")["score"] > 0
        assert corrupt in grade["file_errors"]


def test_confirmation_archive_reference_and_rerun(training, monkeypatch):
    launch, _, _ = training
    with launch() as server:
        first = prepare(server)
        work = Path(first["submission_dir"])
        project = work / "测试项目/源文件"
        project.mkdir(parents=True)
        (project / "空目录").mkdir()
        exercise = "测试项目/源文件/查询 测试.py"
        source = "from pathlib import Path\nPath('运行记录.txt').write_text('done')\nprint('verified')\n"
        (work / exercise).write_text(source, encoding="utf-8")
        (project / "等待.py").write_text("import time\ntime.sleep(20)\n", encoding="utf-8")
        report, cases = "07-A7-自动化测试报告.docx", "07-A3-测试用例.xls"
        materials = Path(first["materials_dir"])
        shutil.copyfile(materials / "A1-项目需求书.docx", project / report)
        shutil.copyfile(materials / "提交模板/XX-A3-测试用例.xls", project / cases)
        image = MATERIALS / "04 标准答案/工具答案/实测证据/A7-01.png"
        shutil.copyfile(image, project / "运行截图.png")
        started = request(server, "/api/session/start", {})
        request(server, "/api/session/submit", {"confirmed": False}, status=400)
        assert request(server, "/api/session/current")["state"] == "running"
        assert request(server, "/api/rounds") == {"rounds": []}
        submitted = request(server, "/api/session/submit", {"confirmed": True})
        assert (submitted["state"], submitted["submit_reason"]) == ("submitted", "manual")
        (work / exercise).write_text("edited after submission", encoding="utf-8")
        second = prepare(server)
        assert second["prepared_version"] != first["prepared_version"]
        assert request(server, "/api/session/current")["state"] == "idle"
        request(server, "/api/session/start", {})

        round_url = f"/api/rounds/{started['round_id']}"
        detail = request(server, round_url)
        version = first["prepared_version"]["version_id"]
        assert detail["erp_version"] == version
        assert {item["path"] for item in detail["submission_files"]} >= {exercise, "测试项目/源文件/空目录"}
        answers = PROJECT_DIR / "erp_versions" / version / "reference_answer"
        assert detail["reference_files"] == read_json(answers / "index.json")["files"]
        ref_query = urlencode({"path": "reference_summary.md"})
        reference = request(server, f"{round_url}/reference-file?{ref_query}")
        assert reference["text"] == (answers / "reference_summary.md").read_text(encoding="utf-8")
        assert reference["view_kind"] == "document"
        assert reference["blocks"][0] == {"type": "heading", "index": 1, "text": f"{version.upper()} {first['prepared_version']['version_name']}参考答案"}
        assert "annotations" not in reference
        original = request(server, f"{round_url}/submission-file?" + urlencode({"path": exercise}))
        assert original["path"] == exercise and original["text"] == source
        assert original["view_kind"] == "code"
        assert original["lines"][2] == {"line": 3, "text": "print('verified')"}
        assert [item["criterion_id"] for item in original["annotations"]] == ["A7-script"]
        assert "断言" in original["annotations"][0]["location_hint"]
        report_path = f"测试项目/源文件/{report}"
        document = request(server, f"{round_url}/submission-file?" + urlencode({"path": report_path}))
        assert "需求" in document["text"]
        assert document["view_kind"] == "document"
        assert {item["type"] for item in document["blocks"]} == {"heading", "paragraph", "table"}
        terms = next(item for item in document["annotations"] if item["criterion_id"] == "A7-terms")
        assert "A7-01" in terms["reason"] and "显式等待" in terms["reference_hint"]
        cases_path = f"测试项目/源文件/{cases}"
        spreadsheet = request(server, f"{round_url}/submission-file?" + urlencode({"path": cases_path}))
        assert spreadsheet["view_kind"] == "spreadsheet"
        assert spreadsheet["blocks"][0]["type"] == "table" and spreadsheet["blocks"][0]["rows"]
        assert any(item["criterion_id"] == "A3-coverage" for item in spreadsheet["annotations"])

        comparison = request(server, f"{round_url}/compare?" + urlencode({"submission_path": exercise}))
        code_reference = request(server, f"{round_url}/reference-file?" + urlencode({"path": "A7_页面查询.py"}))
        assert comparison == {
            "submission": original, "reference": code_reference, "section_summary": section(detail["grade"], "A7"),
        }
        assert code_reference["view_kind"] == "code" and code_reference["lines"][0]["line"] == 1
        cases_comparison = request(server, f"{round_url}/compare?" + urlencode({"submission_path": cases_path}))
        assert cases_comparison["reference"]["path"] == "reference_cases.json"
        assert cases_comparison["section_summary"]["code"] == "A3"
        report_comparison = request(server, f"{round_url}/compare?" + urlencode({
            "submission_path": report_path, "reference_path": "reference_summary.md",
        }))
        assert report_comparison["submission"] == document
        assert report_comparison["reference"] == reference
        assert report_comparison["section_summary"]["title"] == "A7 自动化测试报告"
        image_path = "测试项目/源文件/运行截图.png"
        assert request(server, f"{round_url}/submission-file?" + urlencode({"path": image_path}))["view_kind"] == "image"
        assert request(server, f"{round_url}/submission-file?" + urlencode({
            "path": image_path, "raw": "1",
        })) == image.read_bytes()
        request(server, f"{round_url}/reference-file?path=%2e%2e%2frubric.json", status=400)
        request(server, f"{round_url}/submission-file?path=..%5C..%5Cplatform.sqlite3", status=400)
        request(server, "/api/health", headers={"Host": "elsewhere.invalid"}, status=403)
        result = request(server, f"{round_url}/rerun", {"path": exercise, "kind": "python"})
        assert result["exit_code"] == 0 and result["stdout"].strip() == "verified"
        assert request(server, round_url)["submission_files"] == detail["submission_files"]
        monkeypatch.setattr("platform_app.services.review.RERUN_SECONDS", 0.2)
        timeout = request(server, f"{round_url}/rerun", {"path": "测试项目/源文件/等待.py", "kind": "auto"})
        assert timeout["exit_code"] == 124 and "超时" in timeout["stderr"]


def test_equivalent_report_wording_scores_the_same(training):
    launch, _, _ = training
    texts = (
        "R01 涵盖功能测试机和性能测试机。选手甲和选手乙。等价类与 Selenium。四小时准备、执行和交卷。"
        "风险处置为重置后恢复，达到通过准则。",
        "需求书覆盖功能环境与性能环境。成员依职责并行互检。使用边界值与 Postman。240 分钟汇总后交卷。"
        "遇到阻塞暂停，重新登录后按验收标准继续。",
    )
    with launch() as server:
        sections = []
        for text in texts:
            prepared = prepare(server)
            (Path(prepared["submission_dir"]) / "07-A2-测试计划.md").write_text(text, encoding="utf-8")
            request(server, "/api/session/start", {})
            grade = request(server, "/api/session/submit", {"confirmed": True})["grade"]
            sections.append(section(grade, "A2"))
        assert [item["score"] for item in sections] == [5, 5]
        assert [[point["score"] for point in item["criteria"]] for item in sections] == [[1] * 5, [1] * 5]


def score_fixture(root):
    versions = root / "erp_versions"
    versions.mkdir(parents=True)
    catalog = read_json(PROJECT_DIR / "erp_versions/catalog.json")
    catalog["versions"] = catalog["versions"][:2]
    (versions / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
    for version in catalog["versions"]:
        rubric = read_json(VERSIONS / version["rubric"])
        sections = [item for item in rubric["sections"] if item["code"] in ("A2", "A3", "A4")]
        sections[0].update(max_score=100, criteria=[
            {"id": identifier, "name": concept, "kind": "semantic_concepts",
             "max_score": points, "concept_groups": [[concept]]}
            for identifier, concept, points in (("covered", "覆盖测试范围", 86), ("complete", "报告已复核", 14))
        ])
        for item in sections[1:]:
            item.update(max_score=0, criteria=[])
        rubric.update(sections=sections, expected_defects=[])
        path = versions / version["rubric"]
        path.parent.mkdir()
        path.write_text(json.dumps(rubric), encoding="utf-8")
        manifest = read_json(VERSIONS / version["manifest"])
        manifest["defect_ids"] = []
        (versions / version["manifest"]).write_text(json.dumps(manifest), encoding="utf-8")
        shutil.copytree(VERSIONS / version["materials"], versions / version["materials"])
        answers = versions / version["reference_answer"]
        answers.parent.mkdir()
        shutil.copyfile(PROJECT_DIR / "erp_versions" / version["reference_answer"], answers)
    deployment = root / "赛后训练资料/03 ERP部署"
    deployment.mkdir(parents=True)
    shutil.copyfile(MATERIALS / "03 ERP部署/部署说明.txt", deployment / "部署说明.txt")
    shutil.copytree(ORIGINAL / "提交模板", root / "赛后训练资料/01 选手材料/提交模板")
    web = root / "platform_app/web"
    web.mkdir(parents=True)
    (web / "index.html").write_text("<h1>Local configuration</h1>", encoding="utf-8")
    return root


def submit_score(server, plan):
    prepared = prepare(server)
    submission = Path(prepared["submission_dir"])
    (submission / "07-A2-测试计划.md").write_text(plan, encoding="utf-8")
    with (submission / "07-A4-Bug清单.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["缺陷编号", "模块名称", "缺陷标题", "复现步骤", "预期结果", "实际结果", "严重程度", "截图或证据"])
        for index, module in enumerate(("采购", "销售", "库存", "财务"), 1):
            evidence = f"复现证据-{index}.png"
            shutil.copyfile(MATERIALS / "04 标准答案/工具答案/实测证据/A7-01.png", submission / evidence)
            writer.writerow([
                f"EX-{index}", module, f"{module}查询失败", f"登录后打开{module}页面，输入 SO-{700 + index}，点击查询",
                "显示单据", f"{module}列表不可用", "中", evidence,
            ])
    request(server, "/api/session/start", {})
    return request(server, "/api/session/submit", {"confirmed": True})


def test_extra_defect_review_updates_89_90_100_and_101_tiers(training, tmp_path):
    launch, _, _ = training
    root = score_fixture(tmp_path / "score-project")
    with launch(project_dir=root) as server:
        assert request(server, "/") == b"<h1>Local configuration</h1>"
        first = submit_score(server, "覆盖测试范围")
        assert first["grade"]["base_score"] == 86
        assert len(first["grade"]["extra_defects"]) == 4
        url = f"/api/rounds/{first['round_id']}"
        for defect in first["grade"]["extra_defects"][:3]:
            grade = request(server, f"{url}/extra-defects/{defect['id']}/verify", {"verified": True})
        assert (grade["base_score"], grade["extra_score"], grade["total_score"], grade["grade_tier"]) == (
            86, 3, 89, "考场乱杀选手",
        )
        fourth = first["grade"]["extra_defects"][3]["id"]
        updated = request(server, f"{url}/extra-defects/{fourth}/verify", {"verified": True, "note": "独立复现"})
        assert (updated["extra_score"], updated["total_score"], updated["grade_tier"]) == (4, 90, "测试界扫地僧")
        assert updated["extra_defects"][3]["verification_source"] == "review"
        assert updated["extra_defects"][3]["verification_note"] == "独立复现"
        second = submit_score(server, "覆盖测试范围。报告已复核。")
        assert (second["grade"]["total_score"], second["grade"]["grade_tier"]) == (100, "测试界扫地僧")
        defect_id = second["grade"]["extra_defects"][0]["id"]
        grade = request(server, f"/api/rounds/{second['round_id']}/extra-defects/{defect_id}/verify", {"verified": True})
        assert (grade["total_score"], grade["grade_tier"]) == (101, "超满分大魔王")
    with launch(project_dir=root) as server:
        assert request(server, url)["grade"] == updated
        history = request(server, "/api/rounds")["rounds"]
        assert [(item["total_score"], item["grade_tier"]) for item in history] == [(101, "超满分大魔王"), (90, "测试界扫地僧")]


@pytest.mark.parametrize("version", [item["version_id"] for item in read_json(VERSIONS / "catalog.json")["versions"]])
def test_junit_replays_saved_sources(training, monkeypatch, version):
    monkeypatch.setattr("platform_app.services.environment.random.choice", lambda candidates: version)
    launch, _, _ = training
    with launch() as server:
        prepared = prepare(server)
        assert prepared["prepared_version"]["version_id"] == version
        project = Path(prepared["submission_dir"]) / "Java 项目"
        project.mkdir()
        reference = VERSIONS / version / "reference_answer"
        spec = read_json(VERSIONS / version / "rubric.json")["artifact_specs"]["A11"]
        implementation, test = (f"{spec['class_name']}{suffix}.java" for suffix in ("", "Test"))
        for name in (implementation, test):
            shutil.copyfile(reference / name, project / name)
        (project / "07-A11-单元测试报告.md").write_text("程序源代码\n单元测试代码\n执行结果", encoding="utf-8")
        started = request(server, "/api/session/start", {})
        request(server, "/api/session/submit", {"confirmed": True})
        url = f"/api/rounds/{started['round_id']}"
        compare = request(server, url + "/compare?" + urlencode({"submission_path": f"Java 项目/{test}"}))
        assert compare["reference"]["path"] == test
        assert compare["section_summary"]["code"] == "A11"
        rerun = {"path": f"Java 项目/{implementation if version == 'v09' else test}", "kind": "junit"}
        if not java_programs()[0] or not all(path.is_file() for path in junit_jars(server.config)):
            request(server, url + "/rerun", rerun, status=409)
            pytest.skip("本机未配置 JDK 和 JUnit 4")
        result = request(server, url + "/rerun", rerun)
        assert result["exit_code"] == 0, result
        assert f"OK ({len(spec['boundary_cases'])} tests)" in result["stdout"]
