# ==============================================================================
# QR COMPARE - GELISTIRICI BILGISAYARDAN SUNUCUYA SSH ILE AKTARIM
# On kosul: sunucuda ssh_kur.ps1 bir kez calistirilmis ve ~/.ssh/config icinde 'qr-sunucu' tanimli olmali.
#   .\tools\ssh_aktar.ps1                        -> DEV'e aktar ve yeniden baslat
#   .\tools\ssh_aktar.ps1 -Hedef PROD -ProdOnay  -> CANLI'ya aktar (kisa kesinti; yedek alinir)
# Not: Yalnizca ASCII karakter icerir (Windows PowerShell 5.1 uyumu).
# ==============================================================================
param(
    [ValidateSet('DEV', 'PROD')][string]$Hedef = 'DEV',
    [switch]$ProdOnay,
    [switch]$Baslatma,
    [string]$SshHost = 'qr-sunucu',
    [switch]$PaketiYenidenOlusturma
)
$ErrorActionPreference = 'Stop'
$Kok = Split-Path -Parent $PSScriptRoot
Set-Location $Kok
if ($Hedef -eq 'PROD' -and -not $ProdOnay) { throw "PROD icin -ProdOnay gerekir." }

$ver = (Get-Content (Join-Path $Kok 'version.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
if (-not $ver.StartsWith('v')) { $ver = "v$ver" }
if (-not $PaketiYenidenOlusturma) {
    Write-Host "[1/3] Paket olusturuluyor ($ver)..." -ForegroundColor Cyan
    & python (Join-Path $Kok 'tools\build_release.py') $ver server
    if ($LASTEXITCODE -ne 0) { throw "Paket olusturulamadi." }
}
$zip = Join-Path $Kok "releases\qrcompare-server-$ver.zip"
$sha = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()

Write-Host "[2/3] Sunucuya gonderiliyor (F:\_aktarim)..." -ForegroundColor Cyan
& ssh $SshHost 'New-Item -ItemType Directory -Force -Path F:\_aktarim | Out-Null'
if ($LASTEXITCODE -ne 0) { throw "SSH baglantisi kurulamadi ($SshHost)." }
& scp -q $zip "${SshHost}:F:/_aktarim/paket.zip"
if ($LASTEXITCODE -ne 0) { throw "Paket kopyalanamadi." }
& scp -q (Join-Path $Kok 'tools\sunucu_kur.ps1') "${SshHost}:F:/_aktarim/sunucu_kur.ps1"
if ($LASTEXITCODE -ne 0) { throw "Kurulum betigi kopyalanamadi." }

Write-Host "[3/3] Sunucuda kuruluyor ($Hedef)..." -ForegroundColor Cyan
$komut = "powershell -NoProfile -ExecutionPolicy Bypass -File F:\_aktarim\sunucu_kur.ps1 -Zip F:\_aktarim\paket.zip -Sha $sha -Hedef $Hedef"
if ($ProdOnay) { $komut += ' -ProdOnay' }
if ($Baslatma) { $komut += ' -Baslatma' }
& ssh $SshHost $komut
if ($LASTEXITCODE -ne 0) { throw "Sunucuda kurulum hata verdi." }
Write-Host "Bitti." -ForegroundColor Green
