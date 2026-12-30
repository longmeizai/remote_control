$ErrorActionPreference = "Continue"
Write-Host "=== 配置开机自动上线（锁屏免登录可直连） ===" -ForegroundColor Cyan

# 1. Tailscale 服务开机自启 + 异常自动重启 + 锁屏无人值守模式(--unattended)
if (Get-Service Tailscale -ErrorAction SilentlyContinue) {
    Set-Service -Name "Tailscale" -StartupType Automatic
    sc.exe failure Tailscale reset= 86400 actions= restart/5000/restart/5000/restart/5000 | Out-Null
    Start-Service Tailscale -ErrorAction SilentlyContinue
    & "C:\Program Files\Tailscale\tailscale.exe" up --accept-dns=false --accept-routes=false --unattended | Out-Host
    Write-Host "[1/4] Tailscale 已设为开机自启 + 锁屏无人值守上线" -ForegroundColor Green
} else {
    Write-Host "[WARN] 未检测到 Tailscale 服务" -ForegroundColor Yellow
}

# 2. RustDesk 服务开机自启 + 异常自动重启 + 允许锁屏密码直连
$rdExe = "C:\Program Files\RustDesk\rustdesk.exe"
if (Get-Service RustDesk -ErrorAction SilentlyContinue) {
    Set-Service -Name "RustDesk" -StartupType Automatic
    sc.exe failure RustDesk reset= 86400 actions= restart/5000/restart/5000/restart/5000 | Out-Null
    & $rdExe --option direct-server Y | Out-Host
    & $rdExe --option verification-method use-both-passwords | Out-Host
    & $rdExe --option approve-mode both | Out-Host
    & $rdExe --option allow-logon-screen-password Y | Out-Host
    Restart-Service RustDesk -Force
    Start-Sleep -Seconds 2
    Write-Host "[2/4] RustDesk 已设为开机自启 + 异常自动拉起 + 锁屏密码直连" -ForegroundColor Green
} else {
    Write-Host "[WARN] 未检测到 RustDesk 服务，请先运行 setup_admin_all.ps1" -ForegroundColor Yellow
}

# 3. 禁止插电自动睡眠（防止闲置睡死断网，屏幕仍可正常熄屏省电）
powercfg -change -standby-timeout-ac 0
Write-Host "[3/4] 已关闭插电自动睡眠" -ForegroundColor Green

# 4. 核验结果
Write-Host "[4/4] 开机自启状态核验：" -ForegroundColor Cyan
Get-Service Tailscale, RustDesk -ErrorAction SilentlyContinue | Select-Object Name, Status, StartType | Format-Table -AutoSize
Get-NetTCPConnection -LocalPort 21118 -State Listen -ErrorAction SilentlyContinue | Format-Table LocalAddress,LocalPort,OwningProcess -AutoSize
