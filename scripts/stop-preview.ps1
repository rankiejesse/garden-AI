$ErrorActionPreference = 'Stop'
$data = Join-Path (Split-Path $PSScriptRoot -Parent) '.garden-preview'
$state = Join-Path $data 'running.json'
if (-not (Test-Path -LiteralPath $state)) { Write-Host 'Preview is not running.'; exit }
$port = (Get-Content -LiteralPath $state -Raw | ConvertFrom-Json).Port
$key = (Get-Content -LiteralPath (Join-Path $data 'local.json') -Raw | ConvertFrom-Json).stop_key
$url = "http://127.0.0.1:$port/__preview"
try { $health = Invoke-RestMethod "$url/status" -TimeoutSec 3 } catch {
    Write-Host 'Preview is not responding. No processes were stopped.'
    exit
}
if (-not $health.preview) { throw 'Found another service on the preview port.' }
Invoke-RestMethod "$url/stop" -Method Post -Headers @{'X-Preview-Key'=$key} -TimeoutSec 5 | Out-Null
for ($attempt=0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 250
    if (-not (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) {
        Write-Host 'Preview stopped. Local saves were kept.'
        exit
    }
}
throw 'Shutdown was requested, but the preview port is still open.'
