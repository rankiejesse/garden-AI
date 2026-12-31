param([int]$Port=8876, [switch]$LocalOnly, [string]$LanAddress, [string]$PythonPath)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$data = Join-Path $root '.garden-preview'
if ($Port -lt 1024 -or $Port -gt 65535 -or $Port -eq 8765) { throw 'Choose a preview port other than 8765.' }
if ((Test-Path -LiteralPath $data) -and ((Get-Item -Force -LiteralPath $data).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'The preview data directory must not redirect outside the project.'
}
if (-not $PythonPath) {
    $PythonPath = @(
        (Join-Path $root '.venv\Scripts\python.exe'),
        (Join-Path (Split-Path $root -Parent) 'garden-ux-venv\Scripts\python.exe')
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $PythonPath) {
    $PythonPath = Join-Path $root '.venv\Scripts\python.exe'
    & py -3.12 -m venv (Join-Path $root '.venv')
    if ($LASTEXITCODE) { throw 'Python 3.12+ is required.' }
    & $PythonPath -m pip install -e $root
    if ($LASTEXITCODE) { throw 'Preview dependency installation failed.' }
}
$PythonPath = (Resolve-Path -LiteralPath $PythonPath).Path
$computer = "http://127.0.0.1:$Port"
$lan = $null
if (-not $LocalOnly) {
    if ($LanAddress) {
        $lan = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LanAddress | Select-Object -First 1
    } else {
        $lan = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway } |
            ForEach-Object { $_.IPv4Address } | Where-Object {
                $_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)'
            } | Select-Object -First 1
    }
}
$health = $null
if (Test-Path -LiteralPath (Join-Path $data 'running.json')) {
    $previous = (Get-Content -LiteralPath (Join-Path $data 'running.json') -Raw | ConvertFrom-Json).Port
    if ($previous -ne $Port -and (Get-NetTCPConnection -LocalPort $previous -State Listen -ErrorAction SilentlyContinue)) {
        throw 'Stop the running preview before changing ports.'
    }
}
try { $health = Invoke-RestMethod "$computer/__preview/status" -TimeoutSec 2 } catch {}
$expectedPhone = if ($lan) { "http://$($lan.IPAddress):$Port" }
if ($health.preview -and $health.phone -ne $expectedPhone) {
    & (Join-Path $PSScriptRoot 'stop-preview.ps1')
    $health = $null
}
if (-not $health.preview) {
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $Port is already in use."
    }
    New-Item -ItemType Directory -Path $data -Force | Out-Null
    $app = Join-Path $PSScriptRoot 'preview_server.py'
    $arguments = @('"' + $app + '"', '--port', "$Port")
    if ($lan) { $arguments += @('--lan', "$($lan.IPAddress)/$($lan.PrefixLength)") }
    $errorLog = Join-Path $data 'preview.stderr.log'
    $env:PYTHONUTF8 = '1'
    $processOptions = @{
        FilePath=$PythonPath; ArgumentList=$arguments; WorkingDirectory=$root; WindowStyle='Hidden'
        RedirectStandardError=$errorLog; RedirectStandardOutput=(Join-Path $data 'preview.stdout.log')
    }
    Start-Process @processOptions
    for ($attempt=0; $attempt -lt 30 -and -not $health.preview; $attempt++) {
        Start-Sleep -Milliseconds 300
        try { $health = Invoke-RestMethod "$computer/__preview/status" -TimeoutSec 2 } catch {}
    }
    if (-not $health.preview) { throw "Preview did not start. See $errorLog" }
}
$config = Get-Content -LiteralPath (Join-Path $data 'local.json') -Raw | ConvertFrom-Json
@{Port=$Port} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $data 'running.json')
Write-Host "Computer: $computer"
if ($health.phone) { Write-Host "Phone (same Wi-Fi): $($health.phone)" }
else { Write-Host 'Phone: LAN disabled or no private IPv4 adapter found.' }
Write-Host ('Accounts: ' + [string][char]0x9884 + [char]0x89C8 + [char]0x56ED + [char]0x4E01 + ' / ' +
    [char]0x9884 + [char]0x89C8 + [char]0x90BB + [char]0x5C45)
Write-Host "Preview password: $($config.password)"
