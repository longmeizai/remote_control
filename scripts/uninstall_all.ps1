$ErrorActionPreference = "Continue"
$ProjectDir = Split-Path -Parent $PSScriptRoot
Write-Host "==========================================================" -ForegroundColor Red
Write-Host "   MyRemoteHub v2.2 Complete Clean Uninstaller" -ForegroundColor Red
Write-Host "==========================================================" -ForegroundColor Red
Write-Host "Install Dir: $ProjectDir"
$confirm = Read-Host "Proceed with uninstalling MyRemoteHub services & settings? (y/N)"
if ($confirm -notin @("y","Y")) {
    Write-Host "Cancelled." -ForegroundColor Yellow
    exit 0
}

# [1/7] Turn off Virtual Display & remove optional scheduled task
Write-Host "[1/7] Turning off Virtual Display & removing scheduled tasks..." -ForegroundColor Yellow
$vInst = Get-ChildItem (Join-Path $ProjectDir "bin\usbmmidd_v2") -Recurse -Filter "deviceinstaller64.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($vInst) {
    Push-Location $vInst.DirectoryName
    & $vInst.FullName enableidd 0 | Out-Null
    Pop-Location
}
Unregister-ScheduledTask -TaskName "MyRemoteHub-AutoVirtualDisplay" -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -Confirm:$false -ErrorAction SilentlyContinue

# [2/7] Stop processes & delete RustDesk Windows Service
Write-Host "[2/7] Stopping processes and removing RustDesk service..." -ForegroundColor Yellow
Stop-Process -Name "rustdesk","easytier-core" -Force -ErrorAction SilentlyContinue
if (Get-Service RustDesk -ErrorAction SilentlyContinue) {
    Stop-Service RustDesk -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
    sc.exe delete RustDesk | Out-Null
    Write-Host "[OK] RustDesk service removed." -ForegroundColor Green
} else {
    Write-Host "[SKIP] RustDesk service not found." -ForegroundColor DarkGray
}

# [3/7] Safely remove 0-byte C: Junction (ONLY if ReparsePoint)
Write-Host "[3/7] Removing C:\Program Files\RustDesk 0-byte junction..." -ForegroundColor Yellow
$link = "C:\Program Files\RustDesk"
if (Test-Path $link) {
    $item = Get-Item $link -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        [System.IO.Directory]::Delete($link, $false)
        Write-Host "[OK] Junction removed safely." -ForegroundColor Green
    } else {
        Write-Host "[SKIP] $link is a real directory, left untouched." -ForegroundColor Yellow
    }
}

# [4/7] Remove Firewall Rules
Write-Host "[4/7] Removing Firewall rules..." -ForegroundColor Yellow
Remove-NetFirewallRule -DisplayName "MyRemoteHub-RustDesk-PrivateMesh-Only" -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName "Tailscale-UDP-41641" -ErrorAction SilentlyContinue
Write-Host "[OK] Firewall rules cleaned." -ForegroundColor Green

# [5/7] Clear Env Var & Desktop Shortcut
Write-Host "[5/7] Clearing env var and Desktop shortcut..." -ForegroundColor Yellow
[Environment]::SetEnvironmentVariable("ANGLE_DEFAULT_PLATFORM", $null, "User")
$desktop = [Environment]::GetFolderPath("Desktop")
Get-ChildItem $desktop -Filter "*.lnk" -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "MyRemoteHub" -or $_.BaseName -eq "专属远控中心" } | Remove-Item -Force -ErrorAction SilentlyContinue
Write-Host "[OK] Env var and shortcut cleaned." -ForegroundColor Green

# [6/7] Clean C-drive RustDesk residual configs & optional Clash Verge restore
Write-Host "[6/7] Cleaning C-drive RustDesk config residuals..." -ForegroundColor Yellow
$residuals = @(
    "$env:APPDATA\RustDesk",
    "C:\Windows\ServiceProfiles\LocalService\AppData\Roaming\RustDesk"
)
foreach ($r in $residuals) {
    if (Test-Path $r) {
        Remove-Item $r -Recurse -Force -ErrorAction SilentlyContinue
        Write-Host "[OK] Removed $r" -ForegroundColor Green
    }
}
$cvBak = "$env:APPDATA\io.github.clash-verge-rev.clash-verge-rev\profiles\Merge.yaml.bak"
if (Test-Path $cvBak) {
    $restoreCv = Read-Host "Found Clash Verge backup (Merge.yaml.bak). Restore original? (Y/n)"
    if ($restoreCv -notin @("n","N")) {
        Move-Item $cvBak ($cvBak -replace "\.bak$","") -Force
        Write-Host "[OK] Restored original Clash Verge Merge.yaml." -ForegroundColor Green
    }
}

# [7/7] Optional: Delete the install directory itself
Write-Host "[7/7] Cleanup complete." -ForegroundColor Green
$delDir = Read-Host "Also delete the entire install folder ($ProjectDir)? (y/N)"
if ($delDir -in @("y","Y")) {
    Write-Host "Deleting $ProjectDir in 2 seconds..." -ForegroundColor Yellow
    Start-Process cmd.exe -ArgumentList "/c timeout /t 2 /nobreak >nul & rmdir /s /q `"$ProjectDir`"" -WindowStyle Hidden
    exit 0
}
Write-Host "==========================================================" -ForegroundColor Green
Write-Host " Uninstall finished! (Install folder kept)" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Read-Host "Press Enter to close"
