# Stops the API and web app started by start.ps1 (whole process trees: npm starts node children).
# -Db also stops the database container; its data stays in the Docker volume.
param([switch]$Db)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$stateFile = Join-Path $projectRoot 'data\outputs\server-processes.json'
if (Test-Path -LiteralPath $stateFile) {
    $records = Get-Content -LiteralPath $stateFile -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($record in $records) {
        $serverProcess = Get-Process -Id $record.process_id -ErrorAction SilentlyContinue
        # The start time check keeps a recycled PID from killing an unrelated program.
        if ($serverProcess -and $serverProcess.StartTime.ToUniversalTime().ToString('o') -eq $record.started) {
            cmd /c "taskkill /PID $($serverProcess.Id) /T /F >nul 2>&1"
        }
    }
    Remove-Item -LiteralPath $stateFile
    Write-Output 'API와 웹 서버를 껐습니다.'
} else {
    Write-Output '이 스크립트로 켠 서버가 없습니다.'
}
if ($Db) {
    cmd /c "docker compose --project-directory `"$projectRoot`" stop 2>&1"
    Write-Output 'DB를 껐습니다. (데이터는 남아 있습니다)'
}
