param(
    [ValidateSet('function', 'performance', 'both')]
    [string]$Mode = 'both'
)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $previousWeb = $env:ERP_WEB_PORT
    $previousReset = $env:ERP_RESET_PORT
    $previousPerformance = $env:ERP_TRAINING_PERFORMANCE
    $previousVersion = $env:ERP_TRAINING_VERSION
    if (-not $previousVersion) { $env:ERP_TRAINING_VERSION = 'v01' }
    $config = '.训练密钥.env'
    if (-not (Test-Path -LiteralPath $config)) {
        $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        $lines = foreach ($name in 'ERP_DB_PASSWORD', 'ERP_DB_ROOT_PASSWORD', 'ERP_RESET_KEY') {
            $bytes = New-Object byte[] 24
            $generator.GetBytes($bytes)
            $key = [System.BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
            "$name=$key"
        }
        $generator.Dispose()
        $lines | Set-Content -LiteralPath $config -Encoding Ascii
    }
    $images = @{
        'erp-training-api:versions' = '构建/后端.Dockerfile'
        'erp-training-web:versions' = '构建/前端.Dockerfile'
        'erp-training-reset:versions' = '构建/重置.Dockerfile'
    }
    $installedImages = & docker image ls --format '{{.Repository}}:{{.Tag}}'
    if ($LASTEXITCODE -ne 0) { throw "读取 Docker 镜像失败。Docker 退出码 $LASTEXITCODE。" }
    foreach ($image in $images.Keys) {
        if ($installedImages -contains $image) { continue }
        & docker build -f $images[$image] -t $image .
        if ($LASTEXITCODE -ne 0) { throw "构建 $image 失败。Docker 退出码 $LASTEXITCODE。" }
    }

    function Start-Instance($name, $web, $reset, $performance) {
        $env:ERP_WEB_PORT = $web
        $env:ERP_RESET_PORT = $reset
        $env:ERP_TRAINING_PERFORMANCE = $performance
        & docker compose --env-file $config -p "erp-training-$name" up -d --no-build
        if ($LASTEXITCODE -ne 0) { throw "启动 $name 实例失败。Docker 退出码 $LASTEXITCODE。" }
        Write-Host "ERP HTTP 端口 $web，管理员本机重置 http://127.0.0.1:$reset/"
    }

    switch ($Mode) {
        'function' {
            $web = if ($previousWeb) { $previousWeb } else { '13000' }
            $reset = if ($previousReset) { $previousReset } else { '8080' }
            Start-Instance 'function' $web $reset 'false'
        }
        'performance' {
            $web = if ($previousWeb) { $previousWeb } else { '13001' }
            $reset = if ($previousReset) { $previousReset } else { '8081' }
            Start-Instance 'performance' $web $reset 'true'
        }
        'both' {
            Start-Instance 'function' '13000' '8080' 'false'
            Start-Instance 'performance' '13001' '8081' 'true'
        }
    }
    Write-Host "重置密钥位于 $config 的 ERP_RESET_KEY。"
} finally {
    $env:ERP_WEB_PORT = $previousWeb
    $env:ERP_RESET_PORT = $previousReset
    $env:ERP_TRAINING_PERFORMANCE = $previousPerformance
    $env:ERP_TRAINING_VERSION = $previousVersion
    Pop-Location
}
