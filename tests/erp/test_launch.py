import json
import os
import shutil
import subprocess
import sys
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest

from platform_app.config import PROJECT_DIR, Config
from platform_app.services import windows_erp
from platform_app.services.runner import LocalRunner
from platform_app.services.windows_erp import PORTS


DEPLOYMENT = Path(__file__).resolve().parents[2] / "赛后训练资料" / "03 ERP部署"


@pytest.mark.skipif(shutil.which("bash") is None, reason="需要 Bash")
def test_launcher_uses_distinct_hosts_and_honors_single_instance_bind(tmp_path):
    script = shutil.copyfile(DEPLOYMENT / "启动ERP.sh", tmp_path / "启动ERP.sh")
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/usr/bin/env bash\n'
        'if [[ $1 == compose ]]; then\n'
        '    printf "%s %s %s %s %s\\n" "$5" "$ERP_BIND" "$ERP_WEB_PORT" "$ERP_RESET_PORT" '
        '"$ERP_TRAINING_PERFORMANCE"\n'
        'fi\n',
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {key: value for key, value in os.environ.items() if not key.startswith("ERP_")}
    env["PATH"] = str(tmp_path) + os.pathsep + env["PATH"]

    def launch(mode, **overrides):
        return subprocess.run(
            ["bash", script, mode], env={**env, **overrides}, capture_output=True, text=True, check=True,
        ).stdout

    both = launch("双实例")
    assert "erp-training-function 127.0.10.1 13000 8080 false" in both
    assert "erp-training-performance 127.0.20.1 13000 8080 true" in both
    assert "http://127.0.10.1:8080/" in both
    assert "http://127.0.20.1:8080/" in both
    assert "erp-training-function 192.168.1.10 13000 8080 false" in launch("function", ERP_BIND="192.168.1.10")
    assert "erp-training-performance 192.168.1.20 13000 8080 true" in launch(
        "performance", ERP_PERFORMANCE_BIND="192.168.1.20",
    )


@pytest.mark.skipif(shutil.which('docker') is None, reason='需要 Docker Compose')
def test_compose_configuration():
    env = {**os.environ, 'ERP_DB_PASSWORD': 'compose-test', 'ERP_DB_ROOT_PASSWORD': 'compose-test',
           'ERP_RESET_KEY': 'compose-test'}
    subprocess.run(['docker', 'compose', 'config', '--quiet'], cwd=DEPLOYMENT, env=env, check=True)


def test_incomplete_windows_package_reports_missing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    config = Config(project_dir=tmp_path)
    assert not LocalRunner(config).native
    (tmp_path / "windows-erp").mkdir()
    runner = LocalRunner(config)
    checks = {item["id"]: item for item in runner.check_tools()}
    assert "docker" not in checks
    assert not checks["windows_erp"]["ok"] and "mysqld.exe" in checks["windows_erp"]["detail"]
    with pytest.raises(RuntimeError, match="jshERP.jar"):
        runner.ensure_started(config.instances[0], "v03", True, print)


def test_windows_erp_launch_keeps_performance_capacity(tmp_path, monkeypatch):
    config = Config(data_dir=tmp_path)
    monkeypatch.setattr(windows_erp, "WindowsJob", object)
    monkeypatch.setattr(windows_erp, "socket", MagicMock())
    monkeypatch.setattr(windows_erp, "credentials", Mock(return_value={
        "ERP_DB_PASSWORD": "db", "ERP_DB_ROOT_PASSWORD": "root", "ERP_RESET_KEY": "reset",
    }))
    monkeypatch.setattr("pymysql.connect", MagicMock())
    service = windows_erp.WindowsERP(config, config.instances[1], "v03")
    commands = {}

    def launch(name, command, **kwargs):
        commands[name] = command
        if name == "mysql-init":
            (service.directory / "mysql").mkdir()

    monkeypatch.setattr(service, "_launch", launch)
    monkeypatch.setattr(service, "_wait_port", Mock())
    service.start(print)
    mysql = commands["mysql"]
    assert commands["mysql-init"] == [*mysql, "--initialize-insecure"]
    assert {"--innodb-buffer-pool-size=32M", "--innodb-redo-log-capacity=32M"} <= set(mysql)
    java = commands["java"]
    jar = java.index("-jar")
    assert {"-Xms64m", "-Xmx768m"} <= set(java[:jar])
    assert {"--server.tomcat.min-spare-threads=2", "--spring.datasource.hikari.minimum-idle=1",
            "--spring.datasource.hikari.maximum-pool-size=10"} <= set(java[jar + 2:])


@pytest.mark.skipif(sys.platform != "win32" or not (PROJECT_DIR / "windows-erp").is_dir(), reason="需要 Windows ERP 运行包")
def test_windows_erp_instances(tmp_path):
    import redis

    config = Config(data_dir=tmp_path / "训练 数据")
    runner = LocalRunner(config)
    function, performance = config.instances
    assert runner.native
    try:
        for instance in config.instances:
            runner.ensure_started(instance, "v03", True, print)
            assert all(item["ok"] for item in runner.check_erp(instance, "v03"))
        runner.reset(function, "v05")
        for instance, version in ((function, "v05"), (performance, "v03")):
            assert all(item["ok"] for item in runner.check_erp(instance, version))
            with redis.Redis(host="127.0.0.1", port=PORTS[instance.target][1]) as cache:
                cache.hset("test-session", "userId", "63")
            connection = HTTPConnection(instance.host, instance.port, timeout=5)
            connection.request("GET", "/")
            assert b"<html" in connection.getresponse().read()
            connection.request("GET", "/jshERP-boot/platformConfig/trainingVersion",
                               headers={"X-Access-Token": "test-session"})
            assert json.loads(connection.getresponse().read())["version_id"] == version
            connection.close()
        processes = [proc for service in runner.services.values() for proc in service.processes.values()]
    finally:
        runner.close()
    assert all(process.poll() is not None for process in processes)
