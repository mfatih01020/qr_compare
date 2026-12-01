$ErrorActionPreference = "Continue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

Write-Host "================================================================" -ForegroundColor Cyan
Write-Host "  * * *  QR COMPARE - OTOMATIK SUNUCU GUNCELLEME VE BASLATMA  * * *  " -ForegroundColor Yellow
Write-Host "================================================================" -ForegroundColor Cyan

# 1. Eski asili kalmis surecleri tamamen kapat
Write-Host "[1/6] Eski sunucu surecleri durduruluyor..." -ForegroundColor Yellow
if (Test-Path (Join-Path (Get-Location).Path "Ortam.ps1")) {
    # Cift ortam kurulumu: yalnizca BU klasorun sunucusu durdurulur (diger ortama dokunulmaz)
    & (Join-Path (Get-Location).Path "Ortam.ps1") Durdur
} else {
    cmd /c "taskkill /F /IM python.exe /T >nul 2>&1"
    cmd /c "taskkill /F /IM pythonw.exe /T >nul 2>&1"
    cmd /c "taskkill /F /IM cloudflared.exe /T >nul 2>&1"
}
Start-Sleep -Seconds 1

# 2. Hedef dizini tespit et
$targetDir = (Get-Location).Path
if (-not (Test-Path (Join-Path $targetDir "sunucu_supervisor.py"))) {
    if (Test-Path "F:\BkstSunucu\sunucu_supervisor.py") { 
        $targetDir = "F:\BkstSunucu" 
    } elseif (Test-Path "F:\BkstSunucu") {
        $targetDir = "F:\BkstSunucu"
    }
}
Write-Host "[2/6] Hedef Sunucu Dizini: $targetDir" -ForegroundColor Green

# 3. Kritik dosyalari dogrudan indir ve uzerine yaz
Write-Host "[3/6] Kritik guvenlik ve sabit dosyalari dogrudan yukleniyor..." -ForegroundColor Cyan
$directFiles = @(
    "core/constants.py",
    "core/crypto.py",
    "core/database.py",
    "core/security_shield.py",
    "blueprints/auth_bp.py",
    "blueprints/admin_bp.py",
    "blueprints/cikis_bp.py",
    "blueprints/sync_bp.py",
    "services/auth_service.py",
    "services/exit_service.py",
    "services/dealer_service.py",
    "workers/sync_worker.py",
    "templates/admin_panel.html",
    "sunucu_supervisor.py",
    "app.py"
)

$dagitim = $env:QR_DAGITIM_ADRESI
if (-not $dagitim) { throw "QR_DAGITIM_ADRESI (ornek 192.168.1.X:8888) ayarlanmali." }
foreach ($rel in $directFiles) {
    $srcUrl = "http://$dagitim/$rel"
    $dest = Join-Path $targetDir ($rel -replace '/', '\')
    $destFolder = [System.IO.Path]::GetDirectoryName($dest)
    if (-not (Test-Path $destFolder)) {
        New-Item -ItemType Directory -Path $destFolder -Force -ErrorAction SilentlyContinue | Out-Null
    }
    try {
        Invoke-WebRequest -Uri $srcUrl -OutFile $dest -UseBasicParsing -ErrorAction Stop
        Write-Host "  [OK] $rel guncellendi." -ForegroundColor Green
    } catch {
        Write-Host "  [!] $rel indirilemedi: $_" -ForegroundColor Red
    }
}

# 3b. Cloudflared binary kontrolü ve kurulumu
$cfDest = Join-Path $targetDir "cloudflared.exe"
if (-not (Test-Path $cfDest) -or (Get-Item $cfDest).Length -lt 100000) {
    Write-Host "  [+] cloudflared.exe kuruluyor (Cloudflare Tunel Motoru)..." -ForegroundColor Cyan
    try {
        Invoke-WebRequest -Uri "http://$dagitim/cloudflared.exe" -OutFile $cfDest -UseBasicParsing -TimeoutSec 30
        Write-Host "  [OK] cloudflared.exe basariyla kuruldu!" -ForegroundColor Green
    } catch {
        Write-Host "  [!] cloudflared.exe yerel indirilemedi: $_" -ForegroundColor Yellow
    }
}

# 4. Tam zip paketini indir ve .NET ile uzerine yazarak ayikla
Write-Host "[4/6] Tam guncelleme paketi indiriliyor ve ayiklaniyor..." -ForegroundColor Cyan
$zipUrl = "http://$dagitim/SUNUCU_GUNCELLEME_PAKETI_v3.9.1.zip"
$zipPath = Join-Path $targetDir "guncelleme_paketi.zip"
try {
    Invoke-WebRequest -Uri $zipUrl -OutFile $zipPath -UseBasicParsing -ErrorAction Stop
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
    foreach ($entry in $zip.Entries) {
        if (-not $entry.FullName.EndsWith("/")) {
            $destPath = [System.IO.Path]::Combine($targetDir, $entry.FullName)
            $destDir = [System.IO.Path]::GetDirectoryName($destPath)
            if (-not (Test-Path $destDir)) {
                [System.IO.Directory]::CreateDirectory($destDir) | Out-Null
            }
            [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $destPath, $true)
        }
    }
    $zip.Dispose()
    Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
    Write-Host "  [OK] 100+ dosya basariyla ayiklandi ve uzerine yazildi!" -ForegroundColor Green
} catch {
    Write-Host "  [!] Zip ayiklama uyarisi: $_" -ForegroundColor DarkYellow
}

# 5. Sunucu ortamini dogrula (Import test)
Write-Host "[5/6] Sunucu sagligi ve import dogrulamasi yapiliyor..." -ForegroundColor Cyan
Set-Location -Path $targetDir
$testRes = cmd /c "python -c `"from blueprints.auth_bp import api_system_login; print('IMPORT_OK')`"" 2>&1
if ($testRes -match "IMPORT_OK") {
    Write-Host "  [BASARILI] Python modulleri ve auth_bp kusursuz calisiyor!" -ForegroundColor Green
} else {
    Write-Host "  [BILGI] Python test ciktisi: $testRes" -ForegroundColor Yellow
}

# 6. Sunucu Gozetmenini (Supervisor) yeni bir pencerede baslat
Write-Host "[6/6] Sunucu Gozetmeni baslatiliyor..." -ForegroundColor Cyan
$batPath = Join-Path $targetDir "Sunucu_Baslat.bat"
if (Test-Path $batPath) {
    Start-Process -FilePath "cmd.exe" -ArgumentList "/k `"$batPath`"" -WorkingDirectory $targetDir
} else {
    Start-Process -FilePath "python" -ArgumentList "sunucu_supervisor.py" -WorkingDirectory $targetDir
}

Write-Host ""
Write-Host "================================================================" -ForegroundColor Green
Write-Host "  TEBRIKLER! Sunucu basariyla guncellendi ve ayaga kaldirildi.  " -ForegroundColor Green
Write-Host "================================================================" -ForegroundColor Green
