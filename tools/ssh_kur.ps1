# ==============================================================================
# QR COMPARE - SUNUCUDA BIR KEZ CALISTIRILIR (YONETICI PowerShell):
#   irm http://<GELISTIRICI_IP>:8888/ssh_kur.ps1 | iex
# OpenSSH Server'i kurar, otomatik baslatir, yalnizca YEREL AGA aciar ve gelistirici
# bilgisayarin ANAHTARINI yetkilendirir (parola yok). Sonra gelistirici bilgisayar
# dosya aktarimi ve Ortam.ps1 komutlarini kalici olarak buradan yonetebilir.
# Geri almak icin: .\Ortam_SSH_Kaldir.ps1 degil, su komutlar yeterli:
#   Stop-Service sshd; Set-Service sshd -StartupType Disabled
#   Remove-NetFirewallRule -DisplayName 'QRCompare-SSH'
# Not: Yalnizca ASCII karakter icerir (Windows PowerShell 5.1 uyumu).
# ==============================================================================
$ErrorActionPreference = 'Stop'
$Kaynak = 'http://__KAYNAK__'
$Anahtar = '__ANAHTAR__'

$id = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Bu betik YONETICI PowerShell'de calistirilmali (Baslat > PowerShell > Yonetici olarak calistir)."
}

Write-Host "[1/5] OpenSSH Server kontrol ediliyor..." -ForegroundColor Cyan
$cap = Get-WindowsCapability -Online -Name 'OpenSSH.Server*' | Select-Object -First 1
if ($cap.State -ne 'Installed') {
    Write-Host "      Kuruluyor (internet gerekir, 1-3 dk)..." -ForegroundColor Gray
    Add-WindowsCapability -Online -Name $cap.Name | Out-Null
}

Write-Host "[2/5] Servis otomatik baslatmaya ayarlaniyor..." -ForegroundColor Cyan
Set-Service -Name sshd -StartupType Automatic
Start-Service sshd
New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell -Value 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -PropertyType String -Force | Out-Null

Write-Host "[3/5] Guvenlik duvari: yalnizca yerel ag (22)..." -ForegroundColor Cyan
Get-NetFirewallRule -DisplayName 'QRCompare-SSH' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName 'QRCompare-SSH' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow -RemoteAddress LocalSubnet -Profile Any | Out-Null

Write-Host "[4/5] Gelistirici anahtari yetkilendiriliyor..." -ForegroundColor Cyan
$utf8 = New-Object System.Text.UTF8Encoding($false)
# Yonetici hesaplar icin
$adm = Join-Path $env:ProgramData 'ssh\administrators_authorized_keys'
$mevcut = ''
if (Test-Path $adm) { $mevcut = [IO.File]::ReadAllText($adm) }
if ($mevcut -notmatch [regex]::Escape($Anahtar)) { [IO.File]::WriteAllText($adm, ($mevcut.TrimEnd() + "`r`n" + $Anahtar + "`r`n").TrimStart(), $utf8) }
& icacls.exe $adm /inheritance:r /grant 'Administrators:F' /grant 'SYSTEM:F' | Out-Null
# Standart kullanici profili icin
$sshDir = Join-Path $env:USERPROFILE '.ssh'
New-Item -ItemType Directory -Force -Path $sshDir | Out-Null
$uak = Join-Path $sshDir 'authorized_keys'
$m2 = ''
if (Test-Path $uak) { $m2 = [IO.File]::ReadAllText($uak) }
if ($m2 -notmatch [regex]::Escape($Anahtar)) { [IO.File]::WriteAllText($uak, ($m2.TrimEnd() + "`r`n" + $Anahtar + "`r`n").TrimStart(), $utf8) }
Restart-Service sshd

Write-Host "[5/5] Gelistirici bilgisayara haber veriliyor..." -ForegroundColor Cyan
$ip = ''
try {
    $u = New-Object System.Net.Sockets.UdpClient
    $u.Connect(([uri]$Kaynak).Host, 8888)
    $ip = $u.Client.LocalEndPoint.Address.ToString()
    $u.Close()
} catch { }
$kul = "$env:USERDOMAIN\$env:USERNAME"
try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri ("$Kaynak/kayit?ip=" + $ip + "&user=" + [uri]::EscapeDataString($kul) + "&host=" + $env:COMPUTERNAME) | Out-Null
} catch { }
Write-Host ""
Write-Host "TAMAM. Sunucu IP: $ip   Kullanici: $kul" -ForegroundColor Green
Write-Host "Artik bu cihaza gelistirici bilgisayardan SSH ile baglanilabilir; baska bir sey yapmaniz gerekmez." -ForegroundColor Green
