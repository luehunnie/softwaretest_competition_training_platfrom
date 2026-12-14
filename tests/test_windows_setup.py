import os
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("pwsh") or not shutil.which("true"), reason="需要 pwsh 和 true")
def test_chrome_installer(tmp_path):
    setup = Path(__file__).resolve().parents[1] / "赛后训练资料" / "02 Windows环境" / "setup.ps1"
    root = tmp_path / "训练 环境"
    runtime = root / "ERP-Test-Training"
    python = runtime / ".venv/Scripts/python.exe"
    python.parent.mkdir(parents=True)
    python.symlink_to(shutil.which("true"))
    shutil.copyfile(setup, root / "setup.ps1")

    def run(options="", publisher="Google LLC", status="Valid"):
        command = r"""
            function Invoke-WebRequest($Uri, $OutFile) { Set-Content -LiteralPath $OutFile -Value $Uri }
            function Get-AuthenticodeSignature($LiteralPath) {
                Write-Host "check $LiteralPath"
                $cert = [pscustomobject]@{}
                $cert | Add-Member ScriptMethod GetNameInfo { $env:PUBLISHER }
                @{ Status = $env:SIGNATURE_STATUS; SignerCertificate = $cert }
            }
            function Start-Process($FilePath, $ArgumentList) {
                Write-Host "run $FilePath $ArgumentList"
                @{ ExitCode = 1603 }
            }
            & ./setup.ps1 """
        return subprocess.run(
            ["pwsh", "-NoProfile", "-Command", command + options], cwd=root,
            env={**os.environ, "OS": "Windows_NT", "PROCESSOR_ARCHITECTURE": "AMD64",
                 "LOCALAPPDATA": str(root), "SystemRoot": str(root), "PUBLISHER": publisher, "SIGNATURE_STATUS": status},
            capture_output=True, text=True,
        )

    assert run("-PlatformOnly").returncode == 0
    assert "Chrome.msi" in run("-Offline").stderr
    downloaded = runtime / "downloads/Chrome.msi"
    assert not downloaded.exists()
    online = run()
    assert downloaded.read_text().strip() == "https://dl.google.com/dl/chrome/install/googlechromestandaloneenterprise64.msi"
    assert f"check {downloaded}" in online.stdout
    assert f'msiexec.exe /i "{downloaded}" /passive /norestart' in online.stdout
    assert online.returncode != 0 and "1603" in online.stderr

    local = root / "offline/Chrome.msi"
    local.parent.mkdir()
    local.touch()
    wrong = run(publisher="Google LLC Example")
    assert f"check {local}" in wrong.stdout and "run " not in wrong.stdout
    assert wrong.returncode != 0 and "Google LLC Example" in wrong.stderr
    invalid = run("-Offline", status="HashMismatch")
    assert invalid.returncode != 0 and "HashMismatch" in invalid.stderr and "run " not in invalid.stdout

    chrome = root / "Google/Chrome/Application/chrome.exe"
    chrome.parent.mkdir(parents=True)
    chrome.touch()
    assert "Temurin21.msi" in run("-Offline").stderr
