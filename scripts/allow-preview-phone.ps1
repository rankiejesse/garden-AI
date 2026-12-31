param([int]$Port=8876)
$ErrorActionPreference = 'Stop'
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this optional script in an Administrator PowerShell window.'
}
$preview = Invoke-RestMethod "http://127.0.0.1:$Port/__preview/status" -TimeoutSec 3
if (-not $preview.preview -or -not $preview.phone) { throw 'Start the preview with LAN enabled first.' }
$ip = ([uri]$preview.phone).Host
$adapter = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $ip | Select-Object -First 1
$listener = Get-NetTCPConnection -LocalPort $Port -State Listen | Select-Object -First 1
$program = (Get-Process -Id $listener.OwningProcess).Path
$name = "GardenPreview-$Port-$($adapter.InterfaceIndex)-$ip"
if (-not (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -Name $name -DisplayName "Garden Preview $ip TCP $Port" -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -LocalAddress $ip -RemoteAddress LocalSubnet -InterfaceAlias $adapter.InterfaceAlias -Program $program | Out-Null
}
Write-Host "Allowed only the preview listener on $ip for local subnet devices."
