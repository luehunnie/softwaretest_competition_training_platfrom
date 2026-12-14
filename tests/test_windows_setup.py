import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from platform_app.config import Config
from platform_app.services import runner


def test_configure_tools_repairs_shortcuts(monkeypatch):
    local = runner.LocalRunner(Config())
    checks = [{"id": "chrome", "ok": True}]
    commands = []
    monkeypatch.setattr(runner, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(local, "check_tools", lambda: checks)
    monkeypatch.setattr(runner, "_run_setup", lambda command, log: commands.append(command))
    local.configure_tools(True, True, print)
    assert not commands
    local.configure_tools(True, False, print)
    assert commands[0][-3:] == [str(local.config.windows_setup), "-Offline", "-ShortcutsOnly"]
    checks[0]["ok"] = False
    local.configure_tools(True, False, print)
    assert commands[-1][-2:] == [str(local.config.windows_setup), "-Offline"]


@pytest.mark.skipif(not shutil.which("pwsh"), reason="需要 pwsh")
def test_desktop_shortcuts(tmp_path):
    root = tmp_path / "训练 账号"
    desktop = root / "重定向 桌面"
    common = root / "公共桌面"
    for directory in (desktop, common, root / "Programs", root / "AllUsersPrograms/性能 工具"):
        directory.mkdir(parents=True)

    def installed(path):
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
        return file

    eclipse = installed("ERP-Test-Training/tools/eclipse/eclipse.exe")
    jmeter = installed("ERP-Test-Training/tools/apache-jmeter-5.6.3/bin/jmeter.bat")
    chrome = installed("Google/Chrome/Application/chrome.exe")
    pycharm = installed("软件/JetBrains/PyCharm 2026/bin/pycharm64.exe")
    updater = installed("Postman/Update.exe")
    installed("Postman/app-10.10.9/Postman.exe")
    controller = installed("性能 测试/wlrun.exe")
    (common / "浏览器.lnk").write_text(str(chrome))
    (desktop / "Eclipse.lnk").write_text(str(installed("其他程序.exe")))
    (root / "Programs/Postman.lnk").write_text(f'{updater}\n--processStart "Postman.exe"')
    (root / "AllUsersPrograms/性能 工具/Controller.lnk").write_text(f"{controller}\n-参数")
    (root / "Programs/WPS.lnk").write_text(str(root / "未安装/wps.exe"))

    # 用文本记录快捷方式的目标、参数和工作目录，替代 Windows 的 WScript.Shell。
    command = r"""
        function New-Object($ComObject) {
            $shell = [pscustomobject]@{ SpecialFolders = @{
                Desktop = "$env:LOCALAPPDATA/重定向 桌面"
                AllUsersDesktop = "$env:LOCALAPPDATA/公共桌面"
                Programs = "$env:LOCALAPPDATA/Programs"
                AllUsersPrograms = "$env:LOCALAPPDATA/AllUsersPrograms"
            }}
            $shell | Add-Member ScriptMethod CreateShortcut {
                param($path)
                if (Test-Path -LiteralPath $path) {
                    $target, $arguments = Get-Content -LiteralPath $path
                    return [pscustomobject]@{ TargetPath = $target; Arguments = $arguments }
                }
                $link = [pscustomobject]@{ Path = $path; TargetPath = ''; WorkingDirectory = '' }
                $link | Add-Member ScriptMethod Save {
                    Set-Content -LiteralPath $this.Path -Value $this.TargetPath, $this.WorkingDirectory
                }
                return $link
            }
            return $shell
        }
        & $env:SETUP -ShortcutsOnly -Offline
    """

    def repair():
        subprocess.run(
            ["pwsh", "-NoProfile", "-Command", command], check=True,
            env={**os.environ, "OS": "Windows_NT", "PROCESSOR_ARCHITECTURE": "AMD64",
                 "LOCALAPPDATA": str(root), "ProgramFiles": str(root / "软件"),
                 "ProgramFiles(x86)": str(root / "软件 x86"), "SETUP": str(Config().windows_setup)},
        )

    repair()
    assert (desktop / "Eclipse (2).lnk").read_text().splitlines() == [str(eclipse), str(eclipse.parent)]
    assert (desktop / "Eclipse.lnk").read_text() == str(root / "其他程序.exe")
    assert (desktop / "Postman.lnk").read_text() == f'{updater}\n--processStart "Postman.exe"'
    assert (desktop / "LoadRunner Controller.lnk").read_text() == f"{controller}\n-参数"
    assert (desktop / "PyCharm.lnk").read_text().splitlines()[0] == str(pycharm)
    (desktop / "JMeter.lnk").unlink()
    assert not (desktop / "WPS Office.lnk").exists()
    installed("软件 x86/Micro Focus/LoadRunner/bin/VuGen.exe")
    installed("软件 x86/Micro Focus/LoadRunner/bin/AnalysisUI.exe")
    installed("软件 x86/Microsoft/Edge/Application/msedge.exe")
    installed("Fiddler2/Fiddler.exe")
    installed("Kingsoft/WPS Office/12.1/office6/wps.exe")
    repair()
    assert (desktop / "JMeter.lnk").read_text().splitlines() == [str(jmeter), str(jmeter.parent)]
    assert {p.stem for p in desktop.iterdir()} == {
        "Eclipse", "Eclipse (2)", "JMeter", "PyCharm", "Postman", "Fiddler", "WPS Office", "Microsoft Edge",
        "LoadRunner Controller", "LoadRunner VuGen", "LoadRunner Analysis",
    }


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
