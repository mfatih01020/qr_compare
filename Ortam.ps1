# ==============================================================================
# QR COMPARE - ORTAM YONETICISI (Ortam.ps1)
# Bu dosyanin bulundugu klasordeki sunucuyu (PROD veya DEV) yonetir.
# Ayni cihazda iki ortam yan yana calisir; bu betik YALNIZCA kendi klasorunun
# surecini baslatir/durdurur. Diger ortama, python.exe veya cloudflared.exe
# adli baska hicbir sureye dokunmaz.
#
# Kullanim:
#   .\Ortam.ps1 Durum
#   .\Ortam.ps1 Baslat
#   .\Ortam.ps1 Durdur
#   .\Ortam.ps1 Yeniden
#   .\Ortam.ps1 Ac                      (bu ortamin arayuzunu pencere olarak acar)
#   .\Ortam.ps1 Kur -Ortam DEV          (.env, klasorler, guvenlik duvari)
#   .\Ortam.ps1 Kur -Ortam PROD -OtomatikBaslat
# Not: Dosya bilerek yalnizca ASCII karakter icerir (Windows PowerShell 5.1 uyumu).
# ==============================================================================
param(
    [Parameter(Position = 0)]
    [ValidateSet('Durum', 'Baslat', 'Durdur', 'Yeniden', 'Kur', 'Ac')]
    [string]$Islem = 'Durum',
    [ValidateSet('PROD', 'DEV')]
    [string]$Ortam,
    [switch]$OtomatikBaslat
)

$ErrorActionPreference = 'Stop'
$Dizin = $PSScriptRoot
$EnvDosyasi = Join-Path $Dizin '.env'
$PidDosyasi = Join-Path $Dizin 'instance.pid'

function Read-EnvMap {
    $map = @{}
    if (Test-Path $EnvDosyasi) {
        foreach ($line in Get-Content $EnvDosyasi -Encoding UTF8) {
            $t = $line.Trim()
            if ($t -and -not $t.StartsWith('#') -and $t.Contains('=')) {
                $i = $t.IndexOf('=')
                $map[$t.Substring(0, $i).Trim()] = $t.Substring($i + 1).Trim()
            }
        }
    }
    return $map
}

function Get-OrtamPort {
    $m = Read-EnvMap
    $p = 5000
    if ($m.ContainsKey('PORT') -and ($m['PORT'] -as [int])) { $p = [int]$m['PORT'] }
    return $p
}

function Get-ListenerPid([int]$Port) {
    try {
        $c = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction Stop | Select-Object -First 1
        if ($c) { return [int]$c.OwningProcess }
    } catch { }
    return 0
}

function Get-ProcInfo([int]$ProcId) {
    return Get-CimInstance Win32_Process -Filter "ProcessId = $ProcId" -ErrorAction SilentlyContinue
}

function Test-Saglik([int]$Port) {
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/system/version" -UseBasicParsing -TimeoutSec 4
        return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500)
    } catch {
        # 401/403 de sunucunun ayakta oldugunu gosterir
        if ($_.Exception.Response) { return $true }
        return $false
    }
}

function Stop-Ortam {
    $port = Get-OrtamPort
    $hedefler = New-Object System.Collections.Generic.List[int]

    # 1) Bu portu dinleyen sunucu sureci ve ona bagli ust surecler (supervisor, bat dongusu)
    $lpid = Get-ListenerPid $port
    if ($lpid -gt 0) {
        $cur = $lpid
        $zincir = @($cur)
        for ($i = 0; $i -lt 6; $i++) {
            $pi = Get-ProcInfo $cur
            if (-not $pi) { break }
            $ppid = [int]$pi.ParentProcessId
            $pp = Get-ProcInfo $ppid
            if (-not $pp) { break }
            $ad = $pp.Name.ToLower()
            $cl = [string]$pp.CommandLine
            $bizim = ($ad -in @('python.exe', 'pythonw.exe', 'py.exe')) -and ($cl -match 'sunucu_supervisor|app\.py')
            $bat = ($ad -eq 'cmd.exe') -and ($cl -match 'Sunucu_Baslat')
            if ($bizim -or $bat) { $zincir += $ppid; $cur = $ppid } else { break }
        }
        # en ust ata once oldurulur (yeniden baslatma dongusu kalmasin)
        [array]::Reverse($zincir)
        foreach ($z in $zincir) { $hedefler.Add($z) }
    }

    # 2) Baslat ile yazilmis pid dosyasi
    if (Test-Path $PidDosyasi) {
        $v = (Get-Content $PidDosyasi -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($v -match '^\d+$') { $hedefler.Add([int]$v) }
    }

    # 3) Bu klasorun tunel sureci (cloudflared.pid)
    $cfPid = Join-Path $Dizin 'cloudflared.pid'
    if (Test-Path $cfPid) {
        $v = (Get-Content $cfPid -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($v -match '^\d+$') {
            $pi = Get-ProcInfo ([int]$v)
            if ($pi -and $pi.Name -ieq 'cloudflared.exe') { $hedefler.Add([int]$v) }
        }
    }

    $sayi = 0
    foreach ($t in ($hedefler | Select-Object -Unique)) {
        if (Get-Process -Id $t -ErrorAction SilentlyContinue) {
            & taskkill.exe /F /T /PID $t 2>&1 | Out-Null
            $sayi++
        }
    }
    Remove-Item $PidDosyasi -Force -ErrorAction SilentlyContinue

    # Port bosalana kadar bekle
    for ($i = 0; $i -lt 20; $i++) {
        if ((Get-ListenerPid $port) -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    if ((Get-ListenerPid $port) -ne 0) {
        Write-Host "[UYARI] Port $port hala dolu (PID $(Get-ListenerPid $port)). Baska bir program kullaniyor olabilir." -ForegroundColor Yellow
        return $false
    }
    Write-Host "[OK] Ortam durduruldu: $Dizin (port $port, $sayi surec sonlandirildi)" -ForegroundColor Green
    return $true
}

function Start-Ortam {
    $port = Get-OrtamPort
    if ((Get-ListenerPid $port) -ne 0) {
        Write-Host "[BILGI] Port $port zaten dinleniyor; $Dizin ortami calisiyor olabilir. Once 'Durdur' veya 'Yeniden' kullanin." -ForegroundColor Yellow
        return
    }
    if (-not (Test-Path (Join-Path $Dizin 'sunucu_supervisor.py'))) {
        throw "sunucu_supervisor.py bulunamadi: $Dizin"
    }
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        throw "python bulunamadi (PATH). Python kurulu ve PATH'te olmali."
    }
    $env:IS_SERVER = '1'
    $env:QR_ROLE = 'SERVER'
    $env:SUPERVISOR_MANAGED_TUNNEL = '1'
    $bat = Join-Path $Dizin 'Sunucu_Baslat.bat'
    if (Test-Path $bat) {
        $p = Start-Process -FilePath 'cmd.exe' -ArgumentList @('/c', '"' + $bat + '"') -WorkingDirectory $Dizin -WindowStyle Minimized -PassThru
    } else {
        $p = Start-Process -FilePath 'python' -ArgumentList 'sunucu_supervisor.py' -WorkingDirectory $Dizin -WindowStyle Minimized -PassThru
    }
    Set-Content -Path $PidDosyasi -Value $p.Id -Encoding ASCII
    Write-Host "[..] Baslatildi (PID $($p.Id)), sunucunun hazir olmasi bekleniyor..." -ForegroundColor Cyan
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Seconds 2
        if (Test-Saglik $port) {
            Write-Host "[OK] Sunucu hazir: http://localhost:$port" -ForegroundColor Green
            return
        }
    }
    Write-Host "[UYARI] 80 sn icinde yanit alinamadi. logs\ ve supervisor.log dosyalarina bakin." -ForegroundColor Yellow
}

function Show-Durum {
    $m = Read-EnvMap
    $port = Get-OrtamPort
    $lpid = Get-ListenerPid $port
    $env_ad = 'production'
    if ($m.ContainsKey('APP_ENV')) { $env_ad = $m['APP_ENV'] }
    Write-Host "Klasor      : $Dizin"
    Write-Host "Ortam (.env): APP_ENV=$env_ad  PORT=$port"
    if ($lpid -gt 0) {
        $saglik = 'YANIT VERMIYOR'
        if (Test-Saglik $port) { $saglik = 'SAGLIKLI' }
        Write-Host "Durum       : CALISIYOR (PID $lpid) - $saglik" -ForegroundColor Green
    } else {
        Write-Host "Durum       : DURDU" -ForegroundColor Yellow
    }
    $vf = Join-Path $Dizin 'version.json'
    if (Test-Path $vf) {
        try { Write-Host ("Surum       : " + (Get-Content $vf -Raw -Encoding UTF8 | ConvertFrom-Json).version) } catch { }
    }
    $tf = Join-Path $Dizin 'TUNEL_BAGLANTI_ADRESI.txt'
    if (Test-Path $tf) {
        $u = (Select-String -Path $tf -Pattern 'https://\S+' -List | Select-Object -First 1)
        if ($u) { Write-Host ("Tunel       : " + $u.Matches[0].Value) }
    }
    $dbf = Join-Path $Dizin 'data\cikis_kayitlari.db'
    if (Test-Path $dbf) { Write-Host ("Veritabani  : {0:N1} MB  ({1})" -f ((Get-Item $dbf).Length / 1MB), $dbf) }
}

function New-HexKey([int]$bytes) {
    $b = New-Object byte[] $bytes
    $rng = New-Object System.Security.Cryptography.RNGCryptoServiceProvider
    $rng.GetBytes($b)
    return (($b | ForEach-Object { $_.ToString('x2') }) -join '')
}

function Install-Ortam {
    if (-not $Ortam) { throw "Kur icin -Ortam PROD veya -Ortam DEV belirtin." }
    foreach ($d in 'data', 'logs', 'backups') { New-Item -ItemType Directory -Force -Path (Join-Path $Dizin $d) | Out-Null }

    if ($Ortam -eq 'PROD') { $port = 5000 } else { $port = 5001 }
    if (Test-Path $EnvDosyasi) {
        Write-Host "[KORUNDU] Mevcut .env degistirilmedi ($EnvDosyasi)." -ForegroundColor Yellow
        $port = Get-OrtamPort
    } else {
        if ($Ortam -eq 'PROD') {
            $icerik = @(
                '# QR COMPARE - PRODUCTION (CANLI BAYI SUNUCUSU)',
                'APP_ENV=production',
                'DEV_MODE=0',
                'PORT=5000',
                'QR_SSL_VERIFY=1'
            )
            # PROD anahtarlari mevcut kurulumla uyumlu kalsin diye .env'ye yazilmaz: data\.master_key ilk acilista uretilir/korunur.
        } else {
            $icerik = @(
                '# QR COMPARE - DEV / STAGING (IZOLE TEST SUNUCUSU)',
                'APP_ENV=staging',
                'DEV_MODE=0',
                'PORT=5001',
                'QR_SSL_VERIFY=1',
                'FIREBASE_RELAY_URL=https://qr-stok-64d79-default-rtdb.europe-west1.firebasedatabase.app/server_info_staging.json',
                ('QR_MASTER_KEY=' + (New-HexKey 32)),
                ('FLASK_SECRET_KEY=' + (New-HexKey 32)),
                ('MOBILE_QR_SALT=' + (New-HexKey 16))
            )
        }
        Set-Content -Path $EnvDosyasi -Value $icerik -Encoding UTF8
        Write-Host "[OK] .env olusturuldu ($Ortam, port $port)" -ForegroundColor Green
    }

    # Guvenlik duvari (yalnizca ozel/etki alani agi, yerel ag erisimi icin)
    try {
        $kural = "QRCompare-$Ortam-$port"
        if (-not (Get-NetFirewallRule -DisplayName $kural -ErrorAction SilentlyContinue)) {
            New-NetFirewallRule -DisplayName $kural -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow -Profile Private, Domain | Out-Null
            Write-Host "[OK] Guvenlik duvari kurali eklendi: $kural" -ForegroundColor Green
        }
    } catch {
        Write-Host "[UYARI] Guvenlik duvari kurali eklenemedi (yonetici olarak calistirin): $($_.Exception.Message)" -ForegroundColor Yellow
    }

    if ($OtomatikBaslat) {
        try {
            $ad = "QRCompare-$Ortam"
            $act = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $Dizin 'Ortam.ps1') + '" Baslat') -WorkingDirectory $Dizin
            $trg = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
            $set = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable
            Register-ScheduledTask -TaskName $ad -Action $act -Trigger $trg -Settings $set -Force | Out-Null
            Write-Host "[OK] Oturum acilisinda otomatik baslatma gorevi: $ad" -ForegroundColor Green
        } catch {
            Write-Host "[UYARI] Zamanlanmis gorev olusturulamadi: $($_.Exception.Message)" -ForegroundColor Yellow
        }
    }
}

function Open-Arayuz {
    $port = Get-OrtamPort
    $url = "http://localhost:$port/login"
    $adaylar = @(
        "$env:ProgramFiles (x86)\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe"
    )
    $tarayici = $adaylar | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $tarayici) { Start-Process $url; return }
    # Ortama ozel profil: PROD ve DEV pencereleri birbirine karismaz
    $profil = Join-Path $Dizin 'data	arayici_profili'
    Start-Process -FilePath $tarayici -ArgumentList @("--app=$url", "--user-data-dir=`"$profil`"", '--no-first-run')
}

switch ($Islem) {
    'Durum'   { Show-Durum }
    'Baslat'  { Start-Ortam }
    'Durdur'  { [void](Stop-Ortam) }
    'Yeniden' { if (Stop-Ortam) { Start-Ortam } }
    'Kur'     { Install-Ortam }
    'Ac'      { Open-Arayuz }
}
