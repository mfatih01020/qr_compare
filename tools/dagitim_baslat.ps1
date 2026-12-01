# ==============================================================================
# QR COMPARE - GELISTIRICI BILGISAYARDA CALISTIRILIR: sunucuya ssh_kur.ps1 satirini sunar.
# Yalnizca releases\_dagitim klasorundeki ssh_kur.ps1 8888 portunda sunulur (proje klasoru sunulmaz).
# Kullanim:  powershell -ExecutionPolicy Bypass -File .\tools\dagitim_baslat.ps1
# Not: Yalnizca ASCII karakter icerir (Windows PowerShell 5.1 uyumu).
# ==============================================================================
param([string]$IP, [switch]$SadeceHazirla)
$ErrorActionPreference = 'Stop'
$Kok = Split-Path -Parent $PSScriptRoot
$pub = Join-Path $env:USERPROFILE '.ssh\qr_sunucu.pub'
if (-not (Test-Path $pub)) { & ssh-keygen -t ed25519 -f ($pub -replace '\.pub$', '') -N '""' -C 'qr-compare-dev-pc' -q }
$anahtar = (Get-Content $pub -Raw).Trim()
if (-not $IP) {
    $IP = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -match '^(192\.168\.|10\.)' -and $_.PrefixOrigin -ne 'WellKnown' } | Select-Object -First 1).IPAddress
}
if (-not $IP) { throw "Yerel ag IP'si bulunamadi. -IP ile verin." }
$dag = Join-Path $Kok 'releases\_dagitim'
New-Item -ItemType Directory -Force -Path $dag | Out-Null
Get-ChildItem $dag -File | Remove-Item -Force
(Get-Content (Join-Path $Kok 'tools\ssh_kur.ps1') -Raw).Replace('__KAYNAK__', "${IP}:8888").Replace('__ANAHTAR__', $anahtar) |
    Set-Content -Path (Join-Path $dag 'ssh_kur.ps1') -Encoding ASCII
Write-Host "SUNUCUDA (yonetici PowerShell) bir kez calistirin:" -ForegroundColor Yellow
Write-Host "  irm http://${IP}:8888/ssh_kur.ps1 | iex" -ForegroundColor White
if ($SadeceHazirla) { return }
Push-Location $dag
try { & python (Join-Path $Kok 'tools\delivery_server.py') } finally { Pop-Location }
