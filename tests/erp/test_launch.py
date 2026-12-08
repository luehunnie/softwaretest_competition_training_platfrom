import os
import shutil
import subprocess
from pathlib import Path

import pytest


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
