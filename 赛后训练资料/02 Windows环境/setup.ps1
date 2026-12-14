#Requires -Version 5.1
param([switch]$Offline, [switch]$PlatformOnly, [switch]$ShortcutsOnly)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

if ($env:OS -ne 'Windows_NT' -or
    ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64')) {
    throw '此脚本使用 Windows x64 安装包，请在 x64 Windows 10/11 上运行。'
}

$runtime = Join-Path $env:LOCALAPPDATA 'ERP-Test-Training'

function Find-ToolTarget([string[]]$Paths) {
    foreach ($path in $Paths) {
        foreach ($root in $env:LOCALAPPDATA, "$env:LOCALAPPDATA\Programs", $env:ProgramFiles, ${env:ProgramFiles(x86)}) {
            $file = Get-Item -Path "$root\$path" -ErrorAction SilentlyContinue |
                Where-Object { -not $_.PSIsContainer } | Select-Object -First 1
            if ($file) {
                return $file.FullName
            }
        }
        $command = Get-Command (Split-Path -Leaf $path) -CommandType Application -ErrorAction SilentlyContinue
        if ($command) {
            return $command.Source
        }
    }
}

function Get-ToolLinks($Shell, $Folders, [switch]$Recurse) {
    $links = @{}
    foreach ($folder in $Folders) {
        $directory = $Shell.SpecialFolders.Item($folder)
        if (-not $directory -or -not (Test-Path -LiteralPath $directory -PathType Container)) {
            continue
        }
        foreach ($file in Get-ChildItem -LiteralPath $directory -File -Filter '*.lnk' -Recurse:$Recurse) {
            $shortcut = $Shell.CreateShortcut($file.FullName)
            if (-not [IO.File]::Exists($shortcut.TargetPath)) {
                continue
            }
            $exe = [IO.Path]::GetFileName($shortcut.TargetPath)
            if ($exe -eq 'Update.exe' -and $shortcut.Arguments -match '--processStart\s+"?(Postman|Fiddler Everywhere)\.exe') {
                $exe = "$($Matches[1]).exe"
            }
            if ($exe -in 'chrome.exe', 'msedge.exe' -and $shortcut.Arguments -match '--app|https?://') {
                continue
            }
            $links[$exe] = $file.FullName
        }
    }
    return $links
}

function Add-DesktopShortcuts {
    $programs = [ordered]@{
        'Eclipse' = 'ERP-Test-Training\tools\eclipse\eclipse.exe'
        'JMeter' = 'ERP-Test-Training\tools\apache-jmeter-*\bin\jmeter.bat'
        'Google Chrome' = 'Google\Chrome\Application\chrome.exe'
        'PyCharm' = 'JetBrains\PyCharm*\bin\pycharm64.exe', 'PyCharm*\bin\pycharm64.exe'
        'Postman' = 'Postman\Postman.exe', 'Postman\app-*\Postman.exe'
        'LoadRunner VuGen' = '*\LoadRunner*\bin\VuGen.exe'
        'LoadRunner Controller' = '*\LoadRunner*\bin\wlrun.exe'
        'LoadRunner Analysis' = '*\LoadRunner*\bin\AnalysisUI.exe'
        'Fiddler' = 'Fiddler*\Fiddler.exe', 'Fiddler Everywhere\Fiddler Everywhere.exe'
        'WPS Office' = 'Kingsoft\WPS Office\*\office6\wps.exe', 'Kingsoft\WPS Office\*\office6\wpscenter.exe'
        'Microsoft Edge' = 'Microsoft\Edge\Application\msedge.exe'
    }
    $shell = New-Object -ComObject WScript.Shell
    $desktop = $shell.SpecialFolders.Item('Desktop')
    $common = $shell.SpecialFolders.Item('AllUsersDesktop')
    $visible = Get-ToolLinks $shell @('Desktop', 'AllUsersDesktop')
    $menu = Get-ToolLinks $shell @('AllUsersPrograms', 'Programs') -Recurse
    foreach ($name in $programs.Keys) {
        $files = $programs[$name] | ForEach-Object { Split-Path -Leaf $_ }
        if ($files | Where-Object { $visible[$_] }) {
            continue
        }
        $source = $files | ForEach-Object { $menu[$_] } | Where-Object { $_ } | Select-Object -First 1
        if (-not $source) {
            $target = Find-ToolTarget $programs[$name]
            if (-not $target) {
                continue
            }
        }
        $filename = "$name.lnk"
        for ($i = 2; (Test-Path -LiteralPath "$desktop\$filename", "$common\$filename") -contains $true; $i++) {
            $filename = "$name ($i).lnk"
        }
        $destination = Join-Path $desktop $filename
        if ($source) {
            Copy-Item -LiteralPath $source -Destination $destination
        } else {
            $shortcut = $shell.CreateShortcut($destination)
            $shortcut.TargetPath = $target
            $shortcut.WorkingDirectory = Split-Path -Parent $target
            $shortcut.Save()
        }
        Write-Host "创建桌面快捷方式 $destination"
    }
}

if ($ShortcutsOnly -and -not $PlatformOnly) {
    Add-DesktopShortcuts
    return
}

$localPackages = Join-Path $PSScriptRoot 'offline'
$windowsErp = Test-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\windows-erp') -PathType Container
$cache = Join-Path $runtime 'downloads'
New-Item -ItemType Directory -Force -Path $cache | Out-Null

function Test-Python([string]$File) {
    if (-not $File -or $File -like '*\WindowsApps\*' -or -not (Test-Path -LiteralPath $File -PathType Leaf)) {
        return $false
    }
    $version = if ($windowsErp) { 'sys.version_info[:2] == (3, 13)' } else { 'sys.version_info >= (3, 10)' }
    & $File -I -c "import sys; sys.exit(sys.maxsize < 2**32 or not ($version))"
    return $LASTEXITCODE -eq 0
}

function Get-Python {
    foreach ($hive in 'HKCU', 'HKLM') {
        $registryPath = "${hive}:\Software\Python\PythonCore\3.13\InstallPath"
        $python = Get-ItemPropertyValue -Path $registryPath -Name ExecutablePath -ErrorAction SilentlyContinue
        if (Test-Python $python) {
            return $python
        }
    }
}

function Start-Installer([string]$File, [string]$InstallerArguments) {
    Write-Host "打开安装程序 $File"
    $options = @{
        FilePath = $File
        WorkingDirectory = Split-Path -Parent $File
        Wait = $true
        PassThru = $true
    }
    if ([IO.Path]::GetExtension($File) -eq '.msi') {
        $options.FilePath = Join-Path $env:SystemRoot 'System32\msiexec.exe'
        $options.ArgumentList = "/i `"$File`" /passive /norestart"
    } elseif ($InstallerArguments) {
        $options.ArgumentList = $InstallerArguments
    }
    $installer = Start-Process @options
    if ($installer.ExitCode -eq 3010) {
        throw "$File 安装完成后要求重启。重启后再次运行配置脚本。"
    }
    if ($installer.ExitCode -ne 0) {
        throw "$File 的安装程序退出码 $($installer.ExitCode)。"
    }
}

function Get-LocalInstaller([string]$File) {
    $installerPath = Join-Path $localPackages $File
    if (Test-Path -LiteralPath $installerPath -PathType Leaf) {
        return $installerPath
    }
    if ($Offline) {
        throw "离线安装缺少 $installerPath。"
    }
}

function Install-Chrome {
    if (Get-Command chrome.exe -CommandType Application -ErrorAction SilentlyContinue) {
        return
    }
    foreach ($root in $env:ProgramFiles, $env:LOCALAPPDATA) {
        if (Test-Path -LiteralPath "$root\Google\Chrome\Application\chrome.exe" -PathType Leaf) {
            return
        }
    }

    $installerPath = Get-LocalInstaller 'Chrome.msi'
    if (-not $installerPath) {
        $installerPath = Join-Path $cache 'Chrome.msi'
        Write-Host '下载 Chrome.msi'
        Invoke-WebRequest -Uri 'https://dl.google.com/dl/chrome/install/googlechromestandaloneenterprise64.msi' `
            -UseBasicParsing -OutFile $installerPath
    }

    $signature = Get-AuthenticodeSignature -LiteralPath $installerPath
    if ($signature.Status -ne 'Valid') {
        throw "$installerPath 的 Authenticode 签名无效（$($signature.Status)）。"
    }
    $publisher = $signature.SignerCertificate.GetNameInfo('SimpleName', $false)
    if ($publisher -cne 'Google LLC') {
        throw "$installerPath 的发布者应为 Google LLC，实际为 $publisher。"
    }
    Start-Installer $installerPath
}

function Install-Tool([string]$Id, [string]$File) {
    $installerPath = Get-LocalInstaller $File
    if ($installerPath) {
        Start-Installer $installerPath
        return
    }
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw '找不到 WinGet。请安装或更新 Windows 的「应用安装程序」，或按使用说明准备离线包。'
    }
    $options = @('install', '--id', $Id, '--exact', '--source', 'winget', '--architecture', 'x64', '--no-upgrade', '--silent')
    Write-Host "配置 $Id"
    & $winget.Source @options
    if ($LASTEXITCODE -notin 0, -1978335189) {
        throw "$Id 的 WinGet 退出码 $LASTEXITCODE。可在 offline 中放入 $File 后重跑。"
    }
}

function Assert-FileHash([string]$File, [string]$Algorithm, [string]$ExpectedHash) {
    if ((Get-FileHash -LiteralPath $File -Algorithm $Algorithm).Hash -ne $ExpectedHash) {
        throw "$File 校验失败。请更换正确版本的安装文件后重试。"
    }
}

function Get-Asset([string]$Name, [string]$Url, [string]$Algorithm, [string]$Hash) {
    $localPath = Join-Path $localPackages $Name
    if (Test-Path -LiteralPath $localPath -PathType Leaf) {
        Assert-FileHash $localPath $Algorithm $Hash
        return $localPath
    }
    $cachedPath = Join-Path $cache $Name
    if (Test-Path -LiteralPath $cachedPath -PathType Leaf) {
        Assert-FileHash $cachedPath $Algorithm $Hash
        return $cachedPath
    }
    if ($Offline) {
        throw "离线安装缺少 $localPath。"
    }

    $partial = "$cachedPath.partial"
    Write-Host "下载 $Name"
    try {
        Invoke-WebRequest -Uri $Url -UseBasicParsing -OutFile $partial
        Assert-FileHash $partial $Algorithm $Hash
        Move-Item -LiteralPath $partial -Destination $cachedPath
    } finally {
        if (Test-Path -LiteralPath $partial) {
            Remove-Item -LiteralPath $partial
        }
    }
    return $cachedPath
}

function Install-Archive([string]$Archive, [string]$Directory) {
    $staging = Join-Path $cache "$Directory.extracting"
    try {
        Write-Host "解压 $Directory"
        Expand-Archive -LiteralPath $Archive -DestinationPath $staging -Force
        Move-Item -LiteralPath (Join-Path $staging $Directory) -Destination (Join-Path $tools $Directory)
    } finally {
        if (Test-Path -LiteralPath $staging) {
            Remove-Item -LiteralPath $staging -Recurse -Force
        }
    }
}

function Install-Python {
    $name = 'python-3.13.17-amd64.exe'
    $installerPath = Join-Path $localPackages 'Python313.exe'
    if ((Test-Path -LiteralPath (Join-Path $localPackages $name)) -or -not (Test-Path -LiteralPath $installerPath)) {
        $installerPath = Get-Asset $name `
            'https://mirrors.tuna.tsinghua.edu.cn/python/3.13.17/python-3.13.17-amd64.exe' `
            'SHA256' '5da012101ba2e17113a9a1cd901e9ce1441086f2b7ecb5de06ec94163899a190'
    }
    Start-Installer $installerPath '/passive InstallAllUsers=0 Include_launcher=0 InstallLauncherAllUsers=0 PrependPath=0 Include_pip=1 Include_test=0'
    $python = Get-Python
    if (-not $python) {
        throw '找不到已注册的 Python 3.13。请检查 Python 3.13 x64 安装是否完成。'
    }
    return $python
}

Write-Host "ERP 软件测试训练环境 $runtime"
$venv = Join-Path $runtime '.venv'
$venvPython = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Python $venvPython)) {
    $python = Get-Python
    if (-not $python) {
        $python = Install-Python
    }
    & $python -I -m venv $venv
    if ($LASTEXITCODE -ne 0) {
        throw "Python 虚拟环境创建失败，退出码 $LASTEXITCODE。"
    }
}

$wheels = Join-Path $localPackages 'wheels'
if ($Offline -or (Test-Path -LiteralPath $wheels -PathType Container)) {
    $pipSources = @('--no-index', '--find-links', $wheels)
} else {
    $pipSources = @('--index-url', 'https://pypi.tuna.tsinghua.edu.cn/simple')
}
$erpPackages = @()
$imports = 'import selenium.webdriver, ddt, olefile, xlrd'
if ($windowsErp) {
    $erpPackages = @('PyMySQL[rsa]==1.1.2', 'redis==5.2.1')
    $imports += ', pymysql, redis, cryptography.hazmat.primitives.asymmetric.rsa'
}
Write-Host '安装训练和自动判分依赖'
& $venvPython -I -m pip install --disable-pip-version-check @pipSources `
    -r (Join-Path $PSScriptRoot 'requirements.txt') -r (Join-Path $PSScriptRoot '..\..\requirements.txt') @erpPackages
if ($LASTEXITCODE -ne 0) {
    throw "Python 依赖安装失败，退出码 $LASTEXITCODE。"
}
& $venvPython -I -c $imports
if ($LASTEXITCODE -ne 0) {
    throw "Python 依赖加载失败，退出码 $LASTEXITCODE。"
}
if ($PlatformOnly) {
    return
}

$tools = Join-Path $runtime 'tools'
$libraries = Join-Path $runtime 'junit'
New-Item -ItemType Directory -Force -Path $tools, $libraries | Out-Null
Install-Chrome
Install-Tool 'EclipseAdoptium.Temurin.21.JDK' 'Temurin21.msi'
Install-Tool 'JetBrains.PyCharm' 'PyCharm.exe'
Install-Tool 'Postman.Postman' 'Postman.exe'

$eclipse = Join-Path $tools 'eclipse\eclipse.exe'
if (-not (Test-Path -LiteralPath $eclipse -PathType Leaf)) {
    $archive = Get-Asset 'eclipse-java-2026-09-R-win32-x86_64.zip' `
        'https://mirrors.tuna.tsinghua.edu.cn/eclipse/technology/epp/downloads/release/2026-09/R/eclipse-java-2026-09-R-win32-x86_64.zip' `
        'SHA512' '38c83cc590fb444f86a01924ac323eb312c01aca8a7f58051ae11ce8e1f78e317b69b0e60d815b5eb1c8b4eba6dca0498051225e06136243c17e59b1e0cfea9c'
    Install-Archive $archive 'eclipse'
}

$jmeter = Join-Path $tools 'apache-jmeter-5.6.3\bin\jmeter.bat'
if (-not (Test-Path -LiteralPath $jmeter -PathType Leaf)) {
    $archive = Get-Asset 'apache-jmeter-5.6.3.zip' `
        'https://mirrors.tuna.tsinghua.edu.cn/apache/jmeter/binaries/apache-jmeter-5.6.3.zip' `
        'SHA512' '387fadca903ee0aa30e3f2115fdfedb3898b102e6b9fe7cc3942703094bd2e65b235df2b0c6d0d3248e74c9a7950a36e42625fd74425368342c12e40b0163076'
    Install-Archive $archive 'apache-jmeter-5.6.3'
}

$jars = @(
    @{
        Path = 'junit/junit/4.13.2/junit-4.13.2.jar'
        Sha256 = '8e495b634469d64fb8acfa3495a065cbacc8a0fff55ce1e31007be4c16dc57d3'
    },
    @{
        Path = 'org/hamcrest/hamcrest-core/1.3/hamcrest-core-1.3.jar'
        Sha256 = '66fdef91e9739348df7a096aa384a5685f4e875584cce89386a7a47251c4d8e9'
    },
    @{
        Path = 'org/hamcrest/hamcrest-library/1.3/hamcrest-library-1.3.jar'
        Sha256 = '711d64522f9ec410983bd310934296da134be4254a125080a0416ec178dfad1c'
    }
)
foreach ($jar in $jars) {
    $name = [IO.Path]::GetFileName($jar.Path)
    $destination = Join-Path $libraries $name
    if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
        $source = Get-Asset $name "https://maven.aliyun.com/repository/central/$($jar.Path)" 'SHA256' $jar.Sha256
        Copy-Item -LiteralPath $source -Destination $destination
    }
}

foreach ($file in 'WPS.exe', 'LoadRunner\setup.exe') {
    $installerPath = Join-Path $localPackages $file
    if (Test-Path -LiteralPath $installerPath -PathType Leaf) {
        Start-Installer $installerPath
    }
}

Add-DesktopShortcuts
Write-Host ''
Write-Host '基础训练工具安装步骤已完成。请在平台点击「配置环境」检查考场。'
Write-Host "PyCharm 解释器 $venvPython"
Write-Host "Eclipse $eclipse"
Write-Host "JUnit 依赖 $libraries"
Write-Host "JMeter $jmeter"
Write-Host 'WPS 和 LoadRunner 的安装入口见「使用说明」。'
