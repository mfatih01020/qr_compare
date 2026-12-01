# ==============================================================================
# QR COMPARE - SUNUCUDA CALISIR (SSH ile gelistirici bilgisayar tarafindan tetiklenir):
# Verilen paketi DEV (veya onayli PROD) klasorune kurar. Veritabani, .env, anahtarlar ve
# tunel adresi dosyalari ASLA ezilmez/silinmez. Yalnizca ASCII karakter icerir.
# ==============================================================================
param(
    [Parameter(Mandatory = $true)][string]$Zip,
    [Parameter(Mandatory = $true)][string]$Sha,
    [ValidateSet('DEV', 'PROD')][string]$Hedef = 'DEV',
    [switch]$ProdOnay,
    [switch]$Baslatma,
    [string]$DevKlasor = 'F:\BkstSunucu_DEV',
    [string]$ProdKlasor = 'F:\BkstSunucu'
)
$ErrorActionPreference = 'Stop'
if ($Hedef -eq 'PROD' -and -not $ProdOnay) { throw "PROD icin -ProdOnay gerekir." }
if ($Hedef -eq 'DEV') { $dest = $DevKlasor } else { $dest = $ProdKlasor }
if (($Hedef -eq 'DEV') -and ((Split-Path $dest -Leaf) -ieq 'BkstSunucu')) { throw "DEV hedefi canli klasor olamaz: $dest" }

$gercek = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
if ($gercek -ne $Sha.ToLower()) { throw "SHA-256 uyusmuyor! Beklenen $Sha, gelen $gercek" }
Write-Host "[1/5] Paket dogrulandi." -ForegroundColor Green

$tmp = Join-Path (Split-Path $Zip -Parent) ('ac_' + [guid]::NewGuid().ToString('N'))
$ortam = Join-Path $dest 'Ortam.ps1'
try {
    Expand-Archive -Path $Zip -DestinationPath $tmp -Force
    New-Item -ItemType Directory -Force -Path $dest | Out-Null

    if ($Hedef -eq 'PROD') {
        Write-Host "[2/5] PROD durduruluyor ve yedekleniyor..." -ForegroundColor Yellow
        if (Test-Path $ortam) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ortam Durdur }
        $yedek = Join-Path $dest ('backups\aktarim_oncesi_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
        New-Item -ItemType Directory -Force -Path $yedek | Out-Null
        Get-ChildItem $dest -Force -File | Where-Object { $_.Name -like '*.db*' -or $_.Name -like '.env*' } | Copy-Item -Destination $yedek -Force
        if (Test-Path (Join-Path $dest 'data')) {
            # Tarayici profilleri (kilitli Cookies vb.) yedeklenmez; anahtar/veritabani dosyalari yedeklenir
            & robocopy.exe (Join-Path $dest 'data') (Join-Path $yedek 'data') /E /R:1 /W:1 /NFL /NDL /NJH /NP /XD browser_profile server_browser_profile | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "data yedegi alinamadi (robocopy $LASTEXITCODE)" }
        }
        Write-Host "      Yedek: $yedek" -ForegroundColor Gray
    } else {
        Write-Host "[2/5] DEV durduruluyor (calisiyorsa)..." -ForegroundColor Cyan
        if (Test-Path $ortam) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ortam Durdur }
    }

    Write-Host "[3/5] Dosyalar kopyalaniyor: $dest" -ForegroundColor Cyan
    $korunan = @('*.db', '*.db-wal', '*.db-shm', '*.sqlite', '*.sqlite3', '*.log', '.env', '.env.*',
        '.master_key', '.flask_secret', '.session_token', '.mobile_qr_salt',
        'sunucu_adresi.txt', 'TUNEL_BAGLANTI_ADRESI.txt', 'SUNUCU_CIHAZ.txt', 'SERVER_MODE',
        'cloudflared.exe', 'cloudflared.pid', 'instance.pid')
    & robocopy.exe $tmp $dest /E /R:2 /W:2 /NFL /NDL /NJH /NP /XF @korunan /XD logs backups __pycache__ | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy hata kodu $LASTEXITCODE" }
    $cfSrc = Join-Path $tmp 'cloudflared.exe'
    $cfDst = Join-Path $dest 'cloudflared.exe'
    if ((Test-Path $cfSrc) -and -not (Test-Path $cfDst)) { Copy-Item $cfSrc $cfDst }
}
finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

# Istemci dosyalari (acilista tum python surecini ve 5000. portu oldurur) test klasorunde bulunmamali
if ($Hedef -eq 'DEV') {
    foreach ($f in 'QR_Compare.exe', 'Calistir.exe', 'Calistir.bat', 'Kapat.bat', 'Guncelle.bat', 'kur.ps1', 'kur.py', 'build_exe.ps1') {
        $yol = Join-Path $dest $f
        if (Test-Path $yol) { Remove-Item $yol -Force; Write-Host "      Kaldirildi (istemci/yikici dosya): $f" -ForegroundColor Yellow }
    }
}

# Mevcut canli kurulumun .env dosyasi varsa (guvenlik duvari, anahtar vb.) yapilandirmaya dokunulmaz
if (($Hedef -eq 'DEV') -or -not (Test-Path (Join-Path $dest '.env'))) {
    Write-Host "[4/5] Ortam yapilandiriliyor..." -ForegroundColor Cyan
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ortam Kur -Ortam $Hedef
} else {
    Write-Host "[4/5] Mevcut .env korundu, yapilandirma atlandi." -ForegroundColor Cyan
}
if ($Baslatma) {
    Write-Host "[5/5] Baslatma istenmedi; ortam KAPALI birakildi." -ForegroundColor Yellow
} else {
    Write-Host "[5/5] Baslatiliyor..." -ForegroundColor Cyan
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ortam Baslat
}
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File $ortam Durum
