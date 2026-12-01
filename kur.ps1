# PowerShell Mutlak Sunucu Temizleyicisi ve Kurucusu (Whitelist Zero-Garbage Cleanup)
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$serverDir = "F:\BkstSunucu"
if (-not (Test-Path $serverDir)) { $serverDir = Get-Location }

Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host "   * * *   QR COMPARE MERKEZ SUNUCU TAM TEMIZLIK VE SIFIRLAMA   * * *    " -ForegroundColor Cyan
Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host "[*] Calisma Dizini: $serverDir" -ForegroundColor Yellow

# 1. Calisan eski tum surecleri durdur
Write-Host "[1/4] Calisan eski sunucu ve tunel surecleri sonlandiriliyor..." -ForegroundColor Gray
# Baska uygulamalarin (eski surum vb.) sureclerine dokunulmaz; calisan bu klasorun sunucusu varsa Kapat.bat ile kapatilir.
if (Test-Path (Join-Path (Get-Location).Path "Kapat.bat")) { cmd /c "Kapat.bat" | Out-Null }
Start-Sleep -Seconds 1

# 2. WHITELIST HARICINDEKI TUM DOSYA VE KLASORLERI SIL (MUTLAK TEMIZLIK)
Write-Host "[2/4] Tum eski, gereksiz ve artik dosyalar taranip siliniyor..." -ForegroundColor Yellow

$whitelist = @(
    "cikis_kayitlari.db",
    "cikis_kayitlari.db-wal",
    "cikis_kayitlari.db-shm",
    "cloudflared.exe",
    ".master_key",
    "server_master.key",
    ".flask_secret",
    ".session_token",
    "update_temp.zip"
)

$deletedCount = 0
Get-ChildItem -Path $serverDir -Force -ErrorAction SilentlyContinue | ForEach-Object {
    $itemName = $_.Name
    if ($whitelist -notcontains $itemName) {
        try {
            Remove-Item -Path $_.FullName -Recurse -Force -ErrorAction Stop
            Write-Host "  [-] Temizlendi: $itemName" -ForegroundColor DarkGray
            $deletedCount++
        } catch {
            Write-Host "  [!] Atlandi (kilitli olabilir): $itemName" -ForegroundColor Red
        }
    } else {
        Write-Host "  [+] Korundu (Kritik Sistem Verisi): $itemName" -ForegroundColor Green
    }
}
Write-Host "  => Toplam $deletedCount adet eski dosya ve klasor tamamen silindi." -ForegroundColor Cyan

# 3. Temiz guncel paketi indir
$dagitim = $env:QR_DAGITIM_ADRESI
if (-not $dagitim) { throw "QR_DAGITIM_ADRESI (ornek 192.168.1.X:9999) ayarlanmali." }
$zipUrl = "http://$dagitim/SUNUCU_GUNCELLEME_PAKETI_v3.9.1.zip"
$zipFile = Join-Path $serverDir "update_temp.zip"
Write-Host "[3/4] Tertemiz paket indiriliyor: $zipUrl ..." -ForegroundColor Gray
Invoke-WebRequest -Uri $zipUrl -OutFile $zipFile -UseBasicParsing

# 4. Dosyalari ac ve baslat
Write-Host "[4/4] Kodlar cikariliyor ve sunucu baslatiliyor..." -ForegroundColor Gray
Expand-Archive -Path $zipFile -DestinationPath $serverDir -Force
Remove-Item $zipFile -Force -ErrorAction SilentlyContinue

Set-Location $serverDir
Start-Process cmd.exe -ArgumentList "/k Sunucu_Baslat.bat" -WorkingDirectory $serverDir

Write-Host "========================================================================" -ForegroundColor Green
Write-Host "   +++ SUNUCU TERTEMIZ SIFIRLANDI VE MERKEZ GOZETMEN DEVREYE ALINDI +++   " -ForegroundColor Green
Write-Host "========================================================================" -ForegroundColor Green
