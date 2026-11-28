# Starts everything PinPoint needs on this PC: the case database (Docker), the API (8000) and the web app (3000).
# All bound to localhost. Logs go to data\outputs\. Stop with .\scripts\stop.ps1
# Native commands run through cmd /c: under Windows PowerShell 5.1 with ErrorActionPreference=Stop, any stderr line would abort.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$webRoot = Join-Path $projectRoot 'web'
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$outputDir = Join-Path $projectRoot 'data\outputs'

if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Python 환경이 없습니다. 먼저 uv sync --python 3.11 을 실행하세요.' }
if (-not (Test-Path -LiteralPath (Join-Path $webRoot 'node_modules'))) { throw '웹 패키지가 없습니다. 먼저 cd web; npm install 을 실행하세요.' }
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker가 없습니다. Docker Desktop을 설치하세요.' }
foreach ($port in @(8000, 3000)) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
        throw "포트 $port 를 이미 쓰고 있습니다. 이미 켜져 있으면 .\scripts\stop.ps1 로 끈 뒤 다시 실행하세요."
    }
}
New-Item -ItemType Directory -Force -Path $outputDir | Out-Null

# 1. Database: start Docker Desktop if needed, then wait for the healthcheck in docker-compose.yml.
cmd /c "docker info >nul 2>&1"
if ($LASTEXITCODE -ne 0) {
    $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (-not (Test-Path -LiteralPath $desktop)) { throw 'Docker Desktop을 켜 주세요.' }
    Write-Output 'Docker Desktop을 켜는 중…'
    Start-Process -FilePath $desktop
    $deadline = (Get-Date).AddMinutes(3)
    do { Start-Sleep -Seconds 3; cmd /c "docker info >nul 2>&1" } until ($LASTEXITCODE -eq 0 -or (Get-Date) -gt $deadline)
    if ($LASTEXITCODE -ne 0) { throw 'Docker가 3분 안에 준비되지 않았습니다.' }
}
cmd /c "docker compose --project-directory `"$projectRoot`" up -d --wait 2>&1"
if ($LASTEXITCODE -ne 0) { throw 'DB 컨테이너를 시작하지 못했습니다.' }

# 2. API and web app, hidden, with their PIDs saved so stop.ps1 ends exactly these process trees.
$env:PYTHONUTF8 = '1'
$processes = @()
try {
    $processes += Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000') `
        -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $outputDir 'api.log') -RedirectStandardError (Join-Path $outputDir 'api-error.log')
    $processes += Start-Process -FilePath 'npm.cmd' -ArgumentList @('run', 'dev', '--', '--port', '3000') `
        -WorkingDirectory $webRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $outputDir 'web.log') -RedirectStandardError (Join-Path $outputDir 'web-error.log')
    $records = @($processes | ForEach-Object { @{ process_id = $_.Id; started = $_.StartTime.ToUniversalTime().ToString('o') } })
    ConvertTo-Json -InputObject $records | Set-Content -LiteralPath (Join-Path $outputDir 'server-processes.json') -Encoding UTF8

    # 3. Wait until both answer, so the printed links work right away.
    $deadline = (Get-Date).AddMinutes(2)
    foreach ($url in @('http://127.0.0.1:8000/health', 'http://127.0.0.1:3000')) {
        do {
            Start-Sleep -Seconds 2
            try { Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 5 -MaximumRedirection 0 -ErrorAction Stop | Out-Null; $ok = $true }
            catch { $ok = $null -ne $_.Exception.Response }  # a redirect still means the server is up
        } until ($ok -or (Get-Date) -gt $deadline)
        if (-not $ok) { throw "$url 이 응답하지 않습니다. data\outputs\ 의 로그를 확인하세요." }
    }
    Write-Output '웹 화면: http://localhost:3000'
    Write-Output 'API 문서: http://127.0.0.1:8000/docs'
    Write-Output '종료: .\scripts\stop.ps1   (DB까지 끄려면 .\scripts\stop.ps1 -Db)'
} catch {
    $processes | ForEach-Object { cmd /c "taskkill /PID $($_.Id) /T /F >nul 2>&1" }
    throw
}
