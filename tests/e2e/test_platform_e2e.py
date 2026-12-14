import csv
import json
import shutil
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from platform_app.config import Config, ERPInstance, PROJECT_DIR, read_json
from platform_app.server import PlatformServer
from platform_app.services.runner import LocalRunner, check

from chrome_cdp import ChromeSession, find_chrome

MATERIALS = PROJECT_DIR / "赛后训练资料"
EVIDENCE_PNG = MATERIALS / "04 标准答案/工具答案/实测证据/A7-01.png"

pytestmark = pytest.mark.skipif(find_chrome() is None, reason="需要本机 Chrome / Edge 浏览器执行端到端测试")


class FakeERP(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def respond(self, body, status=200):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"))

    def do_GET(self):
        if self.path == "/healthz":
            self.respond(b"1" if self.server.ready else b"unavailable", 200 if self.server.ready else 503)
        elif self.path == "/api/status":
            self.respond({
                "instance_type": self.server.target,
                "erp_version": self.server.version,
                "available_versions": [{"version_id": f"v{n:02}"} for n in range(1, 11)],
            })
        else:
            self.respond(b"", 404)

    def do_POST(self):
        fields = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path != "/api/reset" or fields.get("key") != "test-reset-key" or fields.get("confirm") is not True:
            self.respond(b"", 400)
            return
        self.server.version = fields["version"]
        self.server.rows[:] = [f"初始单据 {self.server.version}"]
        self.respond({
            "ok": True,
            "instance_type": self.server.target,
            "erp_version": self.server.version,
            "message": "训练数据已恢复",
        })


class FakeToolRunner(LocalRunner):
    def configure_tools(self, offline, skip_tool_install, log):
        log(f"工具环境校验通过 (offline={offline}, skip={skip_tool_install})")

    def check_tools(self):
        return [
            check(tid, label, True, detail)
            for tid, label, detail in (
                ("chrome", "Chrome", "Enterprise x64 · Driver 已匹配"),
                ("jdk", "Temurin JDK 21", "21.0.5+11 · JAVA_HOME 已配置"),
                ("python", "Python 3.13", "3.13.2 (.venv)"),
                ("selenium", "Selenium", "4.27"),
                ("ddt", "ddt", "1.7.2"),
                ("pycharm", "PyCharm", "2024.3"),
                ("eclipse", "Eclipse", "2026-09-R"),
                ("jmeter", "JMeter 5.6.3", "apache-jmeter-5.6.3"),
                ("junit", "JUnit 4", "junit-4.13.2.jar · hamcrest-core-1.3.jar"),
                ("postman", "Postman", "Desktop 11.22"),
                ("docker", "Docker", "Engine 27.4"),
                ("grading", "自动判分依赖", "olefile / xlrd"),
            )
        ]


@contextmanager
def serving(server):
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def platform_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ERP_RESET_KEY", "test-reset-key")
    func_srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeERP)
    perf_srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeERP)
    with serving(func_srv), serving(perf_srv):
        instances = []
        for target, srv in (("function", func_srv), ("performance", perf_srv)):
            srv.target = target
            srv.version = "v01"
            srv.rows = ["初始单据 v01"]
            srv.ready = True
            instances.append(ERPInstance(target, "127.0.0.1", srv.server_port, srv.server_port))

        def launch(project_dir=PROJECT_DIR, clock=time.time):
            config = Config(
                data_dir=tmp_path / "runtime",
                port=0,
                project_dir=project_dir,
                instances=tuple(instances),
                open_paths=False,
            )
            return serving(PlatformServer(config, runner=FakeToolRunner(config), clock=clock))

        yield launch, func_srv, perf_srv


@pytest.fixture
def browser():
    with ChromeSession(width=1440, height=900) as session:
        yield session


def _tier_project_fixture(root: Path) -> Path:
    versions = root / "erp_versions"
    versions.mkdir(parents=True)
    catalog = read_json(PROJECT_DIR / "erp_versions/catalog.json")
    catalog["versions"] = catalog["versions"][:3]
    (versions / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    for version in catalog["versions"]:
        manifest_path = versions / version["manifest"]
        manifest_path.parent.mkdir()
        manifest = read_json(PROJECT_DIR / "erp_versions" / version["manifest"])
        manifest["defect_ids"] = []
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        shutil.copytree(PROJECT_DIR / "erp_versions" / version["materials"], versions / version["materials"])
        rubric = read_json(PROJECT_DIR / "erp_versions" / version["rubric"])
        sections = [item for item in rubric["sections"] if item["code"] in ("A2", "A3", "A4")]
        sections[0].update(
            max_score=100,
            criteria=[
                {"id": "covered", "name": "覆盖测试范围", "kind": "semantic_concepts", "max_score": 86, "concept_groups": [["覆盖测试范围"]]},
                {"id": "complete", "name": "报告已复核", "kind": "semantic_concepts", "max_score": 14, "concept_groups": [["报告已复核"]]},
            ],
        )
        for item in sections[1:]:
            item.update(max_score=0, criteria=[])
        rubric.update(sections=sections, expected_defects=[])
        rpath = versions / version["rubric"]
        rpath.parent.mkdir(parents=True, exist_ok=True)
        rpath.write_text(json.dumps(rubric, ensure_ascii=False), encoding="utf-8")
        src_ref_dir = (PROJECT_DIR / "erp_versions" / version["reference_answer"]).parent
        dst_ref_dir = (versions / version["reference_answer"]).parent
        shutil.copytree(src_ref_dir, dst_ref_dir)

    deployment = root / "赛后训练资料/03 ERP部署"
    deployment.mkdir(parents=True)
    shutil.copyfile(MATERIALS / "03 ERP部署/部署说明.txt", deployment / "部署说明.txt")
    templates = Path("赛后训练资料/01 选手材料/提交模板")
    shutil.copytree(PROJECT_DIR / templates, root / templates)
    shutil.copytree(PROJECT_DIR / "platform_app/web", root / "platform_app/web")
    brand = root / "assets/brand"
    brand.mkdir(parents=True)
    for theme in ("light", "dark"):
        filename = f"platform-logo-{theme}.svg"
        shutil.copyfile(PROJECT_DIR / "assets/brand" / filename, brand / filename)
    return root


def _write_extra_bugs_csv(path: Path, submission_dir: Path, count: int = 4):
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["缺陷编号", "模块名称", "缺陷标题", "复现步骤", "预期结果", "实际结果", "严重程度", "截图或证据"])
        modules = ("采购", "销售", "库存", "财务")
        for idx in range(1, count + 1):
            mod = modules[(idx - 1) % len(modules)]
            ev_rel = f"evidence/extra-{idx}.png"
            ev_abs = submission_dir / ev_rel
            ev_abs.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(EVIDENCE_PNG, ev_abs)
            writer.writerow([
                f"EX-{idx}",
                mod,
                f"{mod}跨仓单据异常-{idx}",
                f"登录后打开{mod}页面，输入单号 SO-{800 + idx}，点击提交并刷新列表",
                "列表与详情数据一致且拦截非法操作",
                f"{mod}模块单号 SO-{800 + idx} 提交后出现异常偏差",
                "高",
                ev_rel,
            ])


def _assert_brand_theme(browser, theme):
    other_theme = "dark" if theme == "light" else "light"
    brand = browser.eval(f"""(() => {{
        const logo = document.getElementById("brand-logo-{theme}");
        const otherLogo = document.getElementById("brand-logo-{other_theme}");
        const rect = logo.getBoundingClientRect();
        return {{
            theme: document.documentElement.dataset.theme,
            visible: getComputedStyle(logo).visibility === "visible",
            width: rect.width,
            height: rect.height,
            loaded: logo.complete && logo.naturalWidth > 0,
            otherDisplay: getComputedStyle(otherLogo).display,
            favicon: document.getElementById("app-favicon").getAttribute("href"),
        }};
    }})()""")
    assert brand["theme"] == theme
    assert brand["visible"] and 38 <= brand["width"] <= 42 and 38 <= brand["height"] <= 42
    assert brand["loaded"] is True
    assert brand["otherDisplay"] == "none"
    assert brand["favicon"] == f"/assets/brand/platform-logo-{theme}.svg"


def test_load_theme_and_responsive_layout_zero_external_or_404(platform_env, browser):
    launch, _, _ = platform_env
    with launch() as server:
        browser.reset_logs()
        browser.goto(server.url + "/")
        browser.wait_for("document.querySelectorAll('#env-checks-tbody tr').length >= 12")
        browser.assert_clean(server.url)

        assert browser.eval("document.getElementById('brand-logo-placeholder') === null") is True
        assert browser.eval("document.querySelector('.back-index') === null") is True
        assert browser.eval("document.querySelector('.mast-title').textContent.trim()") == "软件测试竞赛训练平台"

        # Light -> Dark -> Persist after reload -> Light
        _assert_brand_theme(browser, "light")
        browser.click("#btn-theme-toggle")
        _assert_brand_theme(browser, "dark")
        assert browser.eval("getComputedStyle(document.body).backgroundColor") == "rgb(17, 18, 20)"
        browser.reload()
        browser.wait_for("document.querySelectorAll('#env-checks-tbody tr').length >= 12")
        _assert_brand_theme(browser, "dark")
        browser.click("#btn-theme-toggle")
        _assert_brand_theme(browser, "light")

        # Responsive single-row topbar & 4-col single-row stepper across 1024 / 1280 / 1440
        for width in (1024, 1280, 1440):
            browser.set_viewport(width, 900)
            metrics = browser.eval("""(() => {
                const brandR = document.querySelector(".mast-brand").getBoundingClientRect();
                const rightR = document.querySelector(".mast-right").getBoundingClientRect();
                const titleR = document.querySelector(".mast-title").getBoundingClientRect();
                const steps = Array.from(document.querySelectorAll(".stepper .step-btn")).map(el => el.getBoundingClientRect());
                return {
                    overflowX: document.documentElement.scrollWidth - window.innerWidth,
                    topbarSameRow: Math.abs(brandR.top - rightR.top) < 16 && rightR.left >= brandR.right - 2,
                    titleSingleLine: titleR.height < 42,
                    stepCount: steps.length,
                    stepsSameRow: steps.every(s => Math.abs(s.top - steps[0].top) <= 2),
                };
            })()""")
            assert metrics["overflowX"] <= 1, (width, metrics)
            assert metrics["topbarSameRow"], (width, metrics)
            assert metrics["titleSingleLine"], (width, metrics)
            assert metrics["stepCount"] == 4 and metrics["stepsSameRow"], (width, metrics)

        browser.assert_clean(server.url)


def test_full_training_workflow_setup_exam_score_review_and_rerun(platform_env, browser):
    launch, func_srv, _ = platform_env
    now = [1_800_000_000.0]

    with launch(clock=lambda: now[0]) as server:
        browser.reset_logs()
        browser.set_viewport(1440, 900)
        browser.goto(server.url + "/")
        browser.wait_for("document.querySelectorAll('#env-checks-tbody tr').length >= 12")

        # View 1: Start disabled before setup
        assert browser.eval("document.getElementById('btn-start-exam').disabled") is True
        browser.click("#setup-options > summary")
        assert browser.eval("document.getElementById('input-func-host').value") == "127.0.0.1"
        browser.eval("document.getElementById('input-offline').checked = true;")

        # Click Configure Environment & wait for ready
        browser.click("#btn-config-env")
        browser.wait_for("document.getElementById('btn-start-exam').disabled === false", timeout=10.0)
        drawn_ver = browser.eval("document.getElementById('setup-version-code').textContent.trim()")
        assert drawn_ver.startswith("v") and len(drawn_ver) == 3
        setup_logs = browser.eval("document.getElementById('env-setup-logs').textContent")
        assert "环境已就绪" in setup_logs

        # Start Exam -> switches to View 2
        browser.click("#btn-start-exam")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'exam'")
        assert browser.eval("document.getElementById('exam-countdown').textContent.trim()") == "04:00:00"
        assert browser.eval("document.querySelectorAll('#exam-accounts-tbody tr').length") == 11
        assert "性能测试机仅用于性能测试" in browser.eval("document.getElementById('exam-nodes-grid').textContent")
        materials = Path(browser.eval("document.getElementById('exam-materials-path').textContent.trim()"))
        papers = PROJECT_DIR / "erp_versions" / drawn_ver / "materials"
        assert {path.name: path.read_bytes() for path in materials.glob("*.docx")} == {
            path.name: path.read_bytes() for path in papers.glob("*.docx")
        }
        assert (materials / "提交模板/XX-A4-Bug清单.xls").is_file()

        # Reset only after confirming which machine will lose its changes
        func_srv.rows.append("压测脏数据")
        browser.click("#exam-recovery > summary")
        browser.click("#btn-reset-func")
        assert browser.eval("document.querySelector('#reset-modal').open && document.activeElement.id === 'btn-cancel-reset'")
        assert "压测脏数据" in func_srv.rows
        browser.click("#btn-confirm-reset")
        browser.wait_for("document.getElementById('exam-reset-result').textContent.includes('恢复后访问地址')")
        assert func_srv.rows == [f"初始单据 {drawn_ver}"]

        # Pause -> advance mock clock -> reload -> still paused at same remaining -> Resume
        now[0] += 65
        browser.click("#btn-toggle-timer")
        browser.wait_for("document.getElementById('timer-state-pill').textContent.includes('暂停')")
        paused_clock = browser.eval("document.getElementById('exam-countdown').textContent.trim()")
        assert paused_clock == "03:58:55"
        now[0] += 300
        browser.reload()
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'exam'")
        assert browser.eval("document.getElementById('exam-countdown').textContent.trim()") == "03:58:55"
        assert "暂停" in browser.eval("document.getElementById('timer-state-pill').textContent")
        browser.click("#btn-toggle-timer")
        browser.wait_for("document.getElementById('timer-state-pill').textContent.includes('运行中')")

        # Prepare real submission files (nested dirs, doc, csv with extra defect, runnable py, image; omit A13)
        sub_dir = Path(browser.eval("document.getElementById('exam-submission-path').textContent.trim()"))
        assert sub_dir.is_dir()
        (sub_dir / "08-A2-测试计划.md").write_text(
            "# 测试计划\n\n## 测试范围\n覆盖 R01 功能测试机和性能测试机。\n\n## 人员分工\n选手甲与选手乙并行协作。\n",
            encoding="utf-8",
        )
        _write_extra_bugs_csv(sub_dir / "08-A4-Bug清单.csv", sub_dir, count=1)
        scripts_dir = sub_dir / "scripts"
        scripts_dir.mkdir(parents=True, exist_ok=True)
        (scripts_dir / "A7_页面查询.py").write_text(
            "import unittest\n\n"
            "class DemoGuiTest(unittest.TestCase):\n"
            "    def test_refund(self):\n"
            "        self.assertEqual('105.00', '105.00')  # FX-RETURN-FEE\n\n"
            "if __name__ == '__main__':\n"
            "    print('E2E_RERUN_OK')\n",
            encoding="utf-8",
        )

        # Refresh live file list in View 2
        browser.click("#btn-refresh-submission-files")
        browser.wait_for("document.getElementById('exam-submission-count-badge').textContent.includes('4 个文件')")

        # Submit modal: cancel first -> continues training; confirm second -> View 3
        browser.click("#btn-open-submit")
        browser.wait_for("document.getElementById('submit-modal').classList.contains('is-open')")
        checklist = browser.eval("document.getElementById('modal-checklist').textContent")
        assert "A13" in checklist and "A7" in checklist  # Python 源码不算 A7 报告
        browser.click("#btn-cancel-submit")
        browser.wait_for("!document.getElementById('submit-modal').classList.contains('is-open')")
        assert browser.eval("document.querySelector('.view-panel.is-active').dataset.view") == "exam"

        browser.click("#btn-open-submit")
        browser.wait_for("document.getElementById('submit-modal').classList.contains('is-open')")
        browser.click("#btn-confirm-submit")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'score'", timeout=10.0)

        # View 3: 9 rows, A13 marked missing, 7-tier ladder active, extra defect pending
        score_info = browser.eval("""(() => {
            const rows = document.querySelectorAll("#score-sections-tbody tr");
            const a13 = document.querySelector("#score-sections-tbody tr[data-section-code='A13']");
            const activeTiers = document.querySelectorAll("#score-tier-ladder .tier-cell.is-current");
            return {
                rowCount: rows.length,
                a13Missing: a13 ? a13.classList.contains("row-missing") : false,
                a13Text: a13 ? a13.textContent : "",
                totalScore: document.getElementById("score-total-num").textContent.trim(),
                gradeTier: document.getElementById("score-grade-stamp").textContent.trim(),
                tagline: document.getElementById("score-grade-tagline").textContent.trim(),
                tierCells: document.querySelectorAll("#score-tier-ladder .tier-cell").length,
                activeTierCount: activeTiers.length,
                activeTierName: activeTiers[0] ? activeTiers[0].dataset.tier : "",
                extraText: document.getElementById("score-extra-list").textContent,
            };
        })()""")
        assert score_info["rowCount"] == 9
        assert score_info["a13Missing"] is True and "缺交 · 0 分" in score_info["a13Text"]
        assert score_info["tierCells"] == 7 and score_info["activeTierCount"] == 1
        assert score_info["activeTierName"] == score_info["gradeTier"]
        assert score_info["tagline"] != ""
        assert "待核验" in score_info["extraText"]

        browser.click("[data-section-code='A4'] [data-compare]")
        browser.wait_for("document.querySelector('#pane-student-title').textContent.includes('08-A4-Bug清单.csv')")
        assert browser.eval("document.querySelector('.view-panel.is-active').dataset.view") == "review"
        browser.click("[data-nav-view='score']")

        # Switch to View 4: history list, nested tree, strictly 1:1 parallel dual panes
        browser.click("[data-nav-view='review']")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'review'")
        browser.wait_for("document.querySelectorAll('#history-list .history-row').length === 1")

        layout4 = browser.eval("""(() => {
            const hist = getComputedStyle(document.getElementById("history-list"));
            const panes = document.querySelectorAll(".dual-compare .pane-frame");
            const r0 = panes[0].getBoundingClientRect();
            const r1 = panes[1].getBoundingClientRect();
            const s0 = document.getElementById("pane-student-scroll").getBoundingClientRect();
            const s1 = document.getElementById("pane-ref-scroll").getBoundingClientRect();
            return {
                histMaxH: hist.maxHeight,
                histOverflowY: hist.overflowY,
                sameTop: Math.abs(r0.top - r1.top) <= 2,
                equalWidth: Math.abs(r0.width - r1.width) <= 2,
                sideBySide: r1.left >= r0.right - 2,
                sameScrollH: Math.abs(s0.height - s1.height) <= 2 && Math.round(s0.height) === 540,
                treeText: document.getElementById("review-file-tree").textContent,
            };
        })()""")
        assert layout4["histMaxH"] == "210px" and layout4["histOverflowY"] in ("auto", "scroll")
        assert layout4["sameTop"] and layout4["equalWidth"] and layout4["sideBySide"] and layout4["sameScrollH"]
        assert "scripts/" in layout4["treeText"] and "A7_页面查询.py" in layout4["treeText"] and "缺交" in layout4["treeText"]

        # Document comparison (Word-like sheet + deduction annotation)
        browser.click("#review-file-tree [data-sub-path='08-A2-测试计划.md']")
        browser.wait_for("document.querySelector('#pane-student-scroll .doc-deduct-block') !== null")
        assert browser.eval("document.querySelector('#pane-ref-scroll .doc-sheet') !== null") is True

        # Code comparison (line numbers + code deduction annotation) + manual ref switcher
        browser.click("#review-file-tree [data-sub-path='scripts/A7_页面查询.py']")
        browser.wait_for("document.querySelectorAll('#pane-student-scroll .code-line').length >= 6")
        assert browser.eval("document.querySelector('#pane-student-scroll .code-annot.is-deduct') !== null") is True
        assert "A7_页面查询.py" in browser.eval("document.getElementById('pane-ref-title').textContent")

        browser.eval("""(() => {
            const sel = document.getElementById("ref-file-select");
            sel.value = "reference_summary.md";
            sel.dispatchEvent(new Event("change", { bubbles: true }));
        })()""")
        browser.wait_for("document.getElementById('pane-ref-title').textContent.includes('reference_summary.md')")
        assert browser.eval("document.querySelector('#pane-ref-scroll .doc-sheet') !== null") is True

        # Image comparison (raw=1)
        browser.click("#review-file-tree [data-sub-path='evidence/extra-1.png']")
        browser.wait_for("""(() => {
            const img = document.querySelector('#pane-student-scroll .image-preview-wrap img');
            return Boolean(img && img.complete && img.naturalWidth > 0);
        })()""")

        # Program rerun on archived scripts/A7_页面查询.py
        browser.eval("""(() => {
            const sel = document.getElementById("rerun-file-select");
            sel.value = "scripts/A7_页面查询.py";
        })()""")
        browser.click("#btn-rerun-tests")
        browser.wait_for("document.getElementById('rerun-console').textContent.includes('E2E_RERUN_OK')", timeout=10.0)
        assert "退出码 0" in browser.eval("document.getElementById('rerun-meta').textContent")

        # Verify extra defect in View 4 -> live update in View 4 and View 3
        before_total = float(browser.eval("document.getElementById('review-sync-score').textContent.trim()"))
        browser.click("#review-extra-list [data-verify-val='true']")
        browser.wait_for(f"parseFloat(document.getElementById('review-sync-score').textContent.trim()) === {before_total + 1}")
        browser.click("[data-nav-view='score']")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'score'")
        assert float(browser.eval("document.getElementById('score-total-num').textContent.trim()")) == before_total + 1
        assert "复盘核验 · +1 分" in browser.eval("document.getElementById('score-extra-list').textContent")

        browser.assert_clean(server.url)


def test_extra_defect_tier_transition_89_to_90_and_100_to_101(platform_env, browser, tmp_path):
    launch, _, _ = platform_env
    root = _tier_project_fixture(tmp_path / "tier-project")

    with launch(project_dir=root) as server:
        browser.reset_logs()
        browser.set_viewport(1440, 900)
        browser.goto(server.url + "/")
        browser.wait_for("document.querySelectorAll('#env-checks-tbody tr').length >= 12")

        # Round 1: base 86 + 4 pending extra defects -> verify 3 (89 考场乱杀选手) -> verify 4th (90 测试界扫地僧)
        browser.click("#btn-config-env")
        browser.wait_for("document.getElementById('btn-start-exam').disabled === false")
        browser.click("#btn-start-exam")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'exam'")
        sub_dir = Path(browser.eval("document.getElementById('exam-submission-path').textContent.trim()"))
        (sub_dir / "08-A2-测试计划.md").write_text("覆盖测试范围", encoding="utf-8")
        _write_extra_bugs_csv(sub_dir / "08-A4-Bug清单.csv", sub_dir, count=4)

        browser.click("#btn-open-submit")
        browser.wait_for("document.getElementById('submit-modal').classList.contains('is-open')")
        browser.click("#btn-confirm-submit")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'score'")
        assert browser.eval("document.getElementById('score-total-num').textContent.trim()") == "86"

        browser.click("[data-nav-view='review']")
        browser.wait_for("document.querySelectorAll('#review-extra-list [data-verify-val=\"true\"]').length === 4")
        for expected in (87, 88, 89):
            browser.click("#review-extra-list [data-verify-val='true']")
            browser.wait_for(f"document.getElementById('review-sync-score').textContent.trim() === '{expected}'")
        assert browser.eval("document.getElementById('review-sync-tier').textContent.trim()") == "考场乱杀选手"

        # 4th confirmation: 89 -> 90 测试界扫地僧
        browser.click("#review-extra-list [data-verify-val='true']")
        browser.wait_for("document.getElementById('review-sync-score').textContent.trim() === '90'")
        assert browser.eval("document.getElementById('review-sync-tier').textContent.trim()") == "测试界扫地僧"

        browser.click("[data-nav-view='score']")
        assert browser.eval("document.getElementById('score-total-num').textContent.trim()") == "90"
        assert browser.eval("document.getElementById('score-grade-stamp').textContent.trim()") == "测试界扫地僧"
        assert browser.eval("document.querySelector('#score-tier-ladder .tier-cell.is-current').dataset.tier") == "测试界扫地僧"

        # Round 2: base 100 (测试界扫地僧) -> verify 1st extra defect -> 101 (超满分大魔王)
        browser.click("[data-nav-view='setup']")
        browser.click("#btn-config-env")
        browser.wait_for("document.getElementById('btn-start-exam').disabled === false")
        browser.click("#btn-start-exam")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'exam'")
        sub_dir = Path(browser.eval("document.getElementById('exam-submission-path').textContent.trim()"))
        (sub_dir / "08-A2-测试计划.md").write_text("覆盖测试范围。报告已复核。", encoding="utf-8")
        _write_extra_bugs_csv(sub_dir / "08-A4-Bug清单.csv", sub_dir, count=1)

        browser.click("#btn-open-submit")
        browser.wait_for("document.getElementById('submit-modal').classList.contains('is-open')")
        browser.click("#btn-confirm-submit")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'score'")
        assert browser.eval("document.getElementById('score-total-num').textContent.trim()") == "100"
        browser.click("#only-deductions")
        assert browser.eval("document.querySelector('#no-deductions').offsetHeight > 0")
        assert browser.eval("document.querySelector('#score-sections-tbody').offsetHeight") == 0
        assert browser.eval("document.getElementById('score-grade-stamp').textContent.trim()") == "测试界扫地僧"

        browser.click("[data-nav-view='review']")
        browser.wait_for("document.querySelectorAll('#history-list .history-row').length === 2")
        browser.click("#review-extra-list [data-verify-val='true']")
        browser.wait_for("document.getElementById('review-sync-score').textContent.trim() === '101'")
        assert browser.eval("document.getElementById('review-sync-tier').textContent.trim()") == "超满分大魔王"

        # Click older round in history list -> loads round 1 (90 分)
        browser.click("#history-list .history-row:nth-child(2)")
        browser.wait_for("document.getElementById('review-sync-score').textContent.trim() === '90'")
        assert browser.eval("document.getElementById('review-sync-tier').textContent.trim()") == "测试界扫地僧"

        browser.assert_clean(server.url)


def test_hash_dark_theme_sets_initial_logo_and_favicon(platform_env, browser, tmp_path):
    launch, _, _ = platform_env
    root = _tier_project_fixture(tmp_path / "brand-project")

    with launch(project_dir=root) as server:
        browser.reset_logs()
        # Register before app.js so the snapshot precedes its DOMContentLoaded handler.
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": """
            document.addEventListener("DOMContentLoaded", () => {
                window.initialBrand = {
                    theme: document.documentElement.dataset.theme,
                    lightDisplay: getComputedStyle(document.getElementById("brand-logo-light")).display,
                    darkDisplay: getComputedStyle(document.getElementById("brand-logo-dark")).display,
                    favicon: document.getElementById("app-favicon").getAttribute("href"),
                };
            }, { once: true });
        """})
        browser.goto(server.url + "/#setup&theme=dark")
        assert browser.eval("window.initialBrand") == {
            "theme": "dark",
            "lightDisplay": "none",
            "darkDisplay": "block",
            "favicon": "/assets/brand/platform-logo-dark.svg",
        }
        _assert_brand_theme(browser, "dark")
        browser.assert_clean(server.url)


def test_timeout_auto_submit_redirects_to_score_view(platform_env, browser):
    launch, _, _ = platform_env
    with launch() as server:
        browser.reset_logs()
        browser.goto(server.url + "/")
        browser.wait_for("document.querySelectorAll('#env-checks-tbody tr').length >= 12")
        browser.click("#btn-config-env")
        browser.wait_for("document.getElementById('btn-start-exam').disabled === false")

        # Start a 2-second exam directly through the real backend API and switch to exam view
        browser.eval("""fetch('/api/session/start', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({duration_seconds: 2})
        }).then(r => r.json())""")
        browser.click("[data-nav-view='exam']")
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'exam'")
        browser.wait_for("document.getElementById('timer-state-pill').textContent.includes('运行中')")

        # Countdown hits 0 -> browser auto-detects timeout submit -> redirects to score view with missing A13
        browser.wait_for("document.querySelector('.view-panel.is-active').dataset.view === 'score'", timeout=10.0)
        assert "到期自动交卷" in browser.eval("document.getElementById('score-cert-meta').textContent")
        assert "缺交 · 0 分" in browser.eval("document.querySelector(\"tr[data-section-code='A13']\").textContent")
        browser.assert_clean(server.url)

