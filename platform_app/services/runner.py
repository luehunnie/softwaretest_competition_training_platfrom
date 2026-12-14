import http.client
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import closing
from ipaddress import ip_address
from pathlib import Path

from .windows_erp import WindowsERP, missing_components, reset_key

ERP_NAMES = {"function": "功能测试机", "performance": "性能测试机"}
ERP_IMAGES = (
    "mysql:8.0", "redis:6.2-alpine",
    "erp-training-api:versions", "erp-training-web:versions", "erp-training-reset:versions",
)


def check(check_id, name, ok, detail):
    return {"id": check_id, "name": name, "ok": bool(ok), "detail": str(detail)}


def _find_program(command, *paths):
    return next((str(path) for path in paths if path.is_file()), None) or shutil.which(command)


def _command_output(command):
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, errors="replace", timeout=5)
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    return result.returncode == 0, result.stdout.strip()


def junit_jars(config):
    return [config.junit_dir / name for name in ("junit-4.13.2.jar", "hamcrest-core-1.3.jar")]


def java_programs():
    java_home = os.getenv("JAVA_HOME")
    roots = [Path(java_home) / "bin"] if java_home else []
    if os.name == "nt":
        programs = Path(os.environ["ProgramFiles"])
        roots.extend(path / "bin" for path in sorted(programs.glob("Eclipse Adoptium/jdk-*"), reverse=True))
        executable = ".exe"
    else:
        executable = ""
    javac = _find_program("javac" + executable, *(root / ("javac" + executable) for root in roots))
    return javac, str(Path(javac).with_name("java" + executable)) if javac else None


def _powershell(script):
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)]


def _run_setup(command, log, env=None):
    with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as process:
        for line in process.stdout:
            if line.strip():
                log(line.rstrip())
        if process.wait():
            raise RuntimeError(f"{Path(command[0]).name} 配置失败（退出码 {process.returncode}）。")


def _request(host, port, path, data=None, timeout=2):
    with closing(http.client.HTTPConnection(host, port, timeout=timeout)) as connection:
        if data is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, json.dumps(data), {"Content-Type": "application/json"})
        response = connection.getresponse()
        body = response.read()
        if response.status != 200:
            raise ValueError(f"{path} 返回 HTTP {response.status}")
        return body


class LocalRunner:
    def __init__(self, config):
        self.config = config
        self.native = sys.platform == "win32" and (config.project_dir / "windows-erp").is_dir()
        self.services = {}

    def close(self):
        while self.services:
            self.services.popitem()[1].close()

    def _docker(self):
        if os.name == "nt":
            return _find_program("docker.exe", Path(os.environ["ProgramFiles"]) / "Docker/Docker/resources/bin/docker.exe")
        return shutil.which("docker")

    def configure_tools(self, offline, skip_tool_install, log):
        if os.name != "nt" or skip_tool_install:
            return
        script = self.config.windows_setup
        missing_tools = [
            item for item in self.check_tools() if not item["ok"] and item["id"] not in ("docker", "windows_erp", "grading")
        ]
        command = _powershell(script)
        if offline:
            command.append("-Offline")
        if not missing_tools:
            command.append("-ShortcutsOnly")
        _run_setup(command, log)
        if not all(importlib.util.find_spec(name) for name in ("olefile", "xlrd")):
            sources = ["--index-url", "https://pypi.tuna.tsinghua.edu.cn/simple"]
            if offline:
                sources = ["--no-index", "--find-links", str(script.parent / "offline/wheels")]
            _run_setup([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *sources,
                        "-r", str(self.config.project_dir / "requirements.txt")], log)

    def check_tools(self):
        config = self.config
        if os.name == "nt":
            program_files = Path(os.environ["ProgramFiles"])
            local_appdata = config.tools_dir.parent
            chrome = _find_program("chrome.exe", program_files / "Google/Chrome/Application/chrome.exe",
                                   local_appdata / "Google/Chrome/Application/chrome.exe")
            pycharm = _find_program("pycharm64.exe", *program_files.glob("JetBrains/PyCharm*/bin/pycharm64.exe"))
            eclipse = _find_program("eclipse.exe", config.tools_dir / "tools/eclipse/eclipse.exe")
            jmeter = _find_program("jmeter.bat", *config.tools_dir.glob("tools/apache-jmeter-*/bin/jmeter.bat"))
            postman = _find_program("Postman.exe", local_appdata / "Postman/Postman.exe",
                                    local_appdata / "Programs/Postman/Postman.exe")
        elif sys.platform == "darwin":
            apps = Path("/Applications")
            chrome = _find_program("google-chrome", apps / "Google Chrome.app/Contents/MacOS/Google Chrome")
            pycharm = _find_program("pycharm", apps / "PyCharm.app/Contents/MacOS/pycharm")
            eclipse = _find_program("eclipse", apps / "Eclipse.app/Contents/MacOS/eclipse")
            jmeter = shutil.which("jmeter")
            postman = _find_program("postman", apps / "Postman.app/Contents/MacOS/Postman")
        else:
            chrome = shutil.which("google-chrome") or shutil.which("chrome")
            pycharm, eclipse, jmeter, postman = map(shutil.which, ("pycharm", "eclipse", "jmeter", "postman"))

        javac, _ = java_programs()
        jdk_ok, jdk_detail = _command_output([javac, "-version"]) if javac else (False, "未找到 javac")
        if self.native:
            missing = missing_components(config)
            runtime = check("windows_erp", "随包 ERP 组件", not missing,
                            "缺少 " + "、".join(missing) if missing else "MySQL、Redis、Java、Caddy、前后端和重置服务")
        else:
            docker = self._docker()
            docker_ok, docker_detail = (
                _command_output([docker, "info", "--format", "{{.ServerVersion}}"]) if docker else (False, "未找到 Docker")
            )
            runtime = check("docker", "Docker", docker_ok, docker_detail)
        jars = junit_jars(config)
        checks = [
            check(tool, name, path, path or "未找到")
            for tool, name, path in (
                ("chrome", "Chrome", chrome), ("pycharm", "PyCharm", pycharm), ("eclipse", "Eclipse", eclipse),
                ("jmeter", "JMeter", jmeter), ("postman", "Postman", postman),
            )
        ]
        checks.extend([
            check("jdk", "JDK", jdk_ok, jdk_detail),
            check("junit", "JUnit JAR", all(path.is_file() for path in jars), config.junit_dir),
            runtime,
            check("python", "Python", True, sys.executable),
            *(
                check(module, module, importlib.util.find_spec(module), sys.executable)
                for module in ("selenium", "ddt")
            ),
            check("grading", "自动判分依赖", all(importlib.util.find_spec(name) for name in ("olefile", "xlrd")),
                  "olefile / xlrd"),
        ])
        return checks

    def _check_running(self, instance):
        service = self.services.get(instance.target)
        if not service or service.instance != instance:
            raise RuntimeError("请配置环境启动随包 ERP。")
        service.check_running()

    def check_erp(self, instance, version=None):
        name = ERP_NAMES[instance.target]
        if self.native:
            try:
                self._check_running(instance)
            except RuntimeError as error:
                return [
                    check(f"{instance.target}_{key}", f"{name} {path}", False, error)
                    for key, path in (("healthz", "/healthz"), ("status", "/api/status"))
                ]
        try:
            body = _request(instance.host, instance.port, "/healthz")
            if body.strip() != b"1":
                raise ValueError("/healthz 返回了非预期内容")
            health = check(f"{instance.target}_healthz", f"{name} /healthz", True, instance.access_url)
        except (OSError, ValueError, http.client.HTTPException) as error:
            health = check(f"{instance.target}_healthz", f"{name} /healthz", False, error)
        try:
            body = _request(instance.reset_host or instance.host, instance.reset_port, "/api/status")
            status = json.loads(body)
            active = status["erp_version"]
            if status["instance_type"] != instance.target or active not in self.config.versions:
                raise ValueError("实例用途或版本不匹配")
            if version is not None and active != version:
                raise ValueError(f"当前版本为 {active}，本轮需要 {version}")
            reset = check(f"{instance.target}_status", f"{name} /api/status", True, active)
            reset["erp_version"] = active
        except (OSError, KeyError, TypeError, ValueError, http.client.HTTPException) as error:
            reset = check(f"{instance.target}_status", f"{name} /api/status", False, error)
        return [health, reset]

    def ensure_started(self, instance, version, offline, log):
        if self.native:
            missing = missing_components(self.config)
            if missing:
                raise RuntimeError("随包 ERP 缺少 " + "、".join(missing) + "，请完整解压训练包并重新启动平台。")
            if all(item["ok"] for item in self.check_erp(instance)):
                self.services[instance.target].version = version
                return
            previous = self.services.pop(instance.target, None)
            if previous:
                previous.close()
            log(f"启动{ERP_NAMES[instance.target]} {instance.access_url}。")
            service = WindowsERP(self.config, instance, version)
            self.services[instance.target] = service
            try:
                service.start(log)
                self._wait_ready(instance, 120)
            except Exception:
                self.close()
                raise
            return
        checks = self.check_erp(instance)
        if all(item["ok"] for item in checks):
            return
        name = ERP_NAMES[instance.target]
        if not ip_address(instance.host).is_loopback:
            raise RuntimeError(f"{name}未就绪。请检查 {instance.access_url} 和 {instance.reset_url}。")

        docker = self._docker()
        if docker is None:
            raise RuntimeError("未找到 Docker。")
        if offline and not _command_output([docker, "image", "inspect", *ERP_IMAGES])[0]:
            raise RuntimeError("离线启动需要已构建的 ERP 镜像以及本机 MySQL、Redis 镜像。")
        deployment = self.config.deployment_dir
        command = (
            [*_powershell(deployment / "启动ERP.ps1"), "-Mode", instance.target]
            if os.name == "nt" else ["bash", str(deployment / "启动ERP.sh"), instance.target]
        )
        reset_host = instance.reset_host or instance.host
        env = {
            **os.environ, "ERP_WEB_PORT": str(instance.port), "ERP_RESET_PORT": str(instance.reset_port),
            "ERP_TRAINING_VERSION": version, "ERP_BIND": f"[{instance.host}]" if ":" in instance.host else instance.host,
            "ERP_RESET_BIND": f"[{reset_host}]" if ":" in reset_host else reset_host,
            "PATH": str(Path(docker).parent) + os.pathsep + os.environ["PATH"],
        }
        log(f"启动{name}。")
        _run_setup(command, log, env)
        self._wait_ready(instance, 30)

    def _wait_ready(self, instance, timeout):
        deadline = time.monotonic() + timeout
        while True:
            if self.native:
                self._check_running(instance)
            checks = self.check_erp(instance)
            if all(item["ok"] for item in checks):
                return
            if time.monotonic() >= deadline:
                issues = "，".join(item["detail"] for item in checks if not item["ok"])
                detail = f" 请查看 {self.services[instance.target].directory} 下的日志。" if self.native else ""
                raise RuntimeError(f"{ERP_NAMES[instance.target]}启动后未就绪。{issues}{detail}")
            time.sleep(1)

    def reset(self, instance, version):
        payload = {"version": version, "confirm": True}
        if self.native:
            self._check_running(instance)
            if version == self.services[instance.target].version:
                payload["set_startup_version"] = True
        payload["key"] = reset_key(instance, self.config)
        result = json.loads(_request(instance.reset_host or instance.host, instance.reset_port,
                                     "/api/reset", payload, timeout=120))
        if (result["ok"], result["instance_type"], result["erp_version"]) != (True, instance.target, version):
            raise ValueError(f"{ERP_NAMES[instance.target]}未确认恢复至 {version}。")
        return result["message"]
