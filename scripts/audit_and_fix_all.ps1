$ErrorActionPreference = "Continue"
Write-Host "=== MyRemoteHub 全机体检与 Clash Verge 自动适配 ===" -ForegroundColor Cyan

# 1. 生成标准 Clash Verge 覆写配置并复制到剪贴板
$mergeYaml = @"
prepend-rules:
  - PROCESS-NAME,tailscaled.exe,DIRECT
  - PROCESS-NAME,tailscale.exe,DIRECT
  - PROCESS-NAME,easytier-core.exe,DIRECT
  - PROCESS-NAME,rustdesk.exe,DIRECT
  - IP-CIDR,100.64.0.0/10,DIRECT,no-resolve
  - IP-CIDR,10.144.144.0/24,DIRECT,no-resolve
tun:
  route-exclude-address:
    - 100.64.0.0/10
    - fd7a:115c:a1e0::/48
    - 10.144.144.0/24
"@
$outYaml = "E:\codex\远程控制\scripts\clash_verge_merge.yaml"
Set-Content -Path $outYaml -Value $mergeYaml -Encoding UTF8
Set-Clipboard -Value $mergeYaml
Write-Host "[1/5] 已生成并复制 Clash Verge 覆写规则 -> $outYaml" -ForegroundColor Green

# 2. 自动检测 Clash Verge 全局 Merge.yaml（仅在默认空模板时自动写入，避免覆盖已有自定义规则）
$cvCandidates = @(
  "$env:APPDATA\io.github.clash-verge-rev.clash-verge-rev\profiles\Merge.yaml",
  "$env:APPDATA\clash-verge\profiles\Merge.yaml"
)
$cvUpdated = $false
foreach ($p in $cvCandidates) {
  if (Test-Path $p) {
    $raw = Get-Content $p -Raw -Encoding UTF8
    if ($raw -match "tailscaled\.exe") {
      Write-Host "[2/5] Clash Verge Merge.yaml 已包含 Tailscale 直连规则: $p" -ForegroundColor Green
      $cvUpdated = $true
    } elseif (($raw -notmatch "prepend-rules:\s*\n\s*-") -and ($raw -notmatch "(?m)^tun:")) {
      Copy-Item $p "$p.bak" -Force
      Set-Content -Path $p -Value $mergeYaml -Encoding UTF8
      Write-Host "[2/5] 已备份原文件(.bak)并自动写入 Clash Verge Merge.yaml: $p" -ForegroundColor Green
      $cvUpdated = $true
    } else {
      Write-Host "[2/5] 检测到你的 Merge.yaml 已有自定义规则 ($p)，为防冲突未强行覆盖，规则已复制到剪贴板，请手动合并。" -ForegroundColor Yellow
      $cvUpdated = $true
    }
    break
  }
}
if (-not $cvUpdated) {
  Write-Host "[2/5] 未在默认目录找到 Merge.yaml，规则已复制到剪贴板，请在 Clash Verge -> 订阅 -> 全局扩展覆写配置 中粘贴保存。" -ForegroundColor Yellow
}

# 3. 检查渲染环境变量 & ToDesk 冲突进程
$angle = [Environment]::GetEnvironmentVariable("ANGLE_DEFAULT_PLATFORM", "User")
Write-Host "[3/5] ANGLE_DEFAULT_PLATFORM = $angle (期望: swiftshader)" -ForegroundColor Cyan
$td = Get-Process -Name "ToDesk*" -ErrorAction SilentlyContinue
if ($td) {
  Write-Host "      [注意] 检测到 ToDesk 仍在后台运行，建议验收时彻底退出 ToDesk，避免抢占显卡抓屏与引发白屏。" -ForegroundColor Yellow
} else {
  Write-Host "      [OK] 未检测到 ToDesk 冲突进程。" -ForegroundColor Green
}

# 4. 检查 RustDesk 服务、21118 端口与 UDP 41641 防火墙
$svc = Get-Service RustDesk -ErrorAction SilentlyContinue
$p21118 = Test-NetConnection -ComputerName 127.0.0.1 -Port 21118 -WarningAction SilentlyContinue
$fw41641 = Get-NetFirewallRule -DisplayName "Tailscale-UDP-41641" -ErrorAction SilentlyContinue
Write-Host "[4/5] RustDesk 服务: $($svc.Status) | 21118端口监听: $($p21118.TcpTestSucceeded) | UDP 41641放行: $([bool]$fw41641)" -ForegroundColor Cyan

# 5. 检查 Tailscale 状态与打洞网络体检
Write-Host "[5/5] Tailscale 状态与打洞体检:" -ForegroundColor Cyan
& "C:\Program Files\Tailscale\tailscale.exe" status
& "C:\Program Files\Tailscale\tailscale.exe" netcheck
