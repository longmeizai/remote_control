$ErrorActionPreference = "Continue"
$ProjectDir = Split-Path -Parent $PSScriptRoot
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " MyRemoteHub v3.0 All-in-One Admin Setup & Guardian" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "Install Dir: $ProjectDir"

$pwdInput = Read-Host "Enter permanent password (press Enter for default: Long.55555)"
if ([string]::IsNullOrWhiteSpace($pwdInput)) { $pwdInput = "Long.55555" }

# Clean stray nested RustDesk folder if accidental built-in installer created it
$nestedRd = Join-Path $ProjectDir "bin\rustdesk\RustDesk"
if (Test-Path $nestedRd) {
    Remove-Item $nestedRd -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "[CLEAN] Removed stray nested folder: $nestedRd" -ForegroundColor DarkGray
}

# [1/7] 0-byte NTFS Junction on C: -> custom install dir (keeps C: clean, fixes --password)
Write-Host "[1/7] Checking 0-byte C:\Program Files\RustDesk junction..." -ForegroundColor Yellow
$link = "C:\Program Files\RustDesk"
$target = Join-Path $ProjectDir "bin\rustdesk"
if (-not (Test-Path $link)) {
    New-Item -ItemType Junction -Path $link -Target $target | Out-Null
    Write-Host "[OK] Created 0-byte junction -> $target" -ForegroundColor Green
} else {
    Write-Host "[SKIP] Already exists: $link" -ForegroundColor DarkGray
}
$exe = Join-Path $link "rustdesk.exe"

# [2/7] RustDesk Windows Service + Auto-Restart + Permanent Password + Lock-Screen Access
Write-Host "[2/7] Configuring RustDesk Service, Direct IP (21118) & Password..." -ForegroundColor Yellow
if (-not (Get-Service RustDesk -ErrorAction SilentlyContinue)) {
    New-Service -Name "RustDesk" -BinaryPathName "`"$exe`" --service" -DisplayName "RustDesk Service (MyRemoteHub)" -StartupType Automatic | Out-Null
}
Set-Service -Name "RustDesk" -StartupType Automatic
sc.exe failure RustDesk reset= 86400 actions= restart/5000/restart/5000/restart/5000 | Out-Null
Start-Service RustDesk -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2
& $exe --password "$pwdInput" | Out-Host
& $exe --option verification-method use-both-passwords | Out-Host
& $exe --option approve-mode both | Out-Host
& $exe --option direct-server Y | Out-Host
& $exe --option allow-logon-screen-password Y | Out-Host
Restart-Service RustDesk -Force
Start-Sleep -Seconds 2

# [3/7] Tailscale Safe Mode + Unattended Boot Autostart (Zero Proxy Conflict)
Write-Host "[3/7] Configuring Tailscale Safe Mode (if installed)..." -ForegroundColor Yellow
$tsExe = "C:\Program Files\Tailscale\tailscale.exe"
if ((Test-Path $tsExe) -and (Get-Service Tailscale -ErrorAction SilentlyContinue)) {
    Set-Service -Name "Tailscale" -StartupType Automatic
    sc.exe failure Tailscale reset= 86400 actions= restart/5000/restart/5000/restart/5000 | Out-Null
    Start-Service Tailscale -ErrorAction SilentlyContinue
    & $tsExe up --accept-dns=false --accept-routes=false --unattended | Out-Host
    Write-Host "[OK] Tailscale Safe Mode (--accept-dns=false --accept-routes=false --unattended) ready." -ForegroundColor Green
} else {
    Write-Host "[INFO] Tailscale not installed yet (install & login Tailscale, or use EasyTier)." -ForegroundColor DarkGray
}

# [4/7] Windows Firewall (Private Mesh TCP 21118 + Tailscale P2P UDP 41641)
Write-Host "[4/7] Configuring Windows Firewall (TCP 21118 + UDP 41641)..." -ForegroundColor Yellow
if (-not (Get-NetFirewallRule -DisplayName "MyRemoteHub-RustDesk-PrivateMesh-Only" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "MyRemoteHub-RustDesk-PrivateMesh-Only" -Direction Inbound -Protocol TCP -LocalPort 21118 -RemoteAddress @("10.144.144.0/24","100.64.0.0/10") -Action Allow | Out-Null
}
if (-not (Get-NetFirewallRule -DisplayName "Tailscale-UDP-41641" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "Tailscale-UDP-41641" -Direction Inbound -Protocol UDP -LocalPort 41641 -Action Allow | Out-Null
}
Write-Host "[OK] Firewall rules verified." -ForegroundColor Green

# [5/7] Clash Verge Auto-Coexistence (Safe Backup, Never Overwrites Custom Rules)
Write-Host "[5/7] Checking Clash Verge Merge.yaml for P2P direct bypass..." -ForegroundColor Yellow
$mergeSrc = Join-Path $ProjectDir "scripts\clash_verge_merge.yaml"
if (Test-Path $mergeSrc) {
    $mergeYaml = Get-Content $mergeSrc -Raw -Encoding UTF8
    $cvPaths = @(
        "$env:APPDATA\io.github.clash-verge-rev.clash-verge-rev\profiles\Merge.yaml",
        "$env:APPDATA\clash-verge\profiles\Merge.yaml"
    )
    foreach ($p in $cvPaths) {
        if (Test-Path $p) {
            $raw = Get-Content $p -Raw -Encoding UTF8
            if ($raw -match "tailscaled\.exe") {
                Write-Host "[SKIP] Clash Verge Merge.yaml already configured: $p" -ForegroundColor DarkGray
            } elseif (($raw -notmatch "prepend-rules:\s*\n\s*-") -and ($raw -notmatch "(?m)^tun:")) {
                Copy-Item $p "$p.bak" -Force
                Set-Content -Path $p -Value $mergeYaml -Encoding UTF8
                Write-Host "[OK] Backed up (.bak) and updated Clash Verge Merge.yaml." -ForegroundColor Green
            } else {
                Write-Host "[INFO] Existing custom Merge.yaml detected at $p; see scripts\clash_verge_merge.yaml." -ForegroundColor Yellow
            }
            break
        }
    }
}

# [6/7] Install Offline Virtual Display Driver (usbmmidd_v2) + Disable AC Sleep
Write-Host "[6/7] Checking offline Virtual Display driver (usbmmidd_v2) & AC power..." -ForegroundColor Yellow
powercfg -change -standby-timeout-ac 0
$vInst = Get-ChildItem (Join-Path $ProjectDir "bin\usbmmidd_v2") -Recurse -Filter "deviceinstaller64.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($vInst) {
    $hasVdisp = Get-PnpDevice -Class Display -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match "USB Mobile Monitor|usbmmidd|Amyuni" }
    if (-not $hasVdisp) {
        Push-Location $vInst.DirectoryName
        & $vInst.FullName install usbmmidd.inf usbmmidd | Out-Host
        Pop-Location
        Write-Host "[OK] Virtual display driver installed." -ForegroundColor Green
    } else {
        Write-Host "[SKIP] Virtual display driver already installed." -ForegroundColor DarkGray
    }
}

# [7/7] Register Boot Silent Tray Autostart Task (Zero-UAC High-Privilege Guardian) & Desktop Shortcut
Write-Host "[7/7] Registering MyRemoteHub_AutoStart (Zero-UAC Boot Tray Guardian)..." -ForegroundColor Yellow
$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) { $pyw = (Get-Command python.exe -ErrorAction SilentlyContinue).Source }
$hubPy = Join-Path $ProjectDir "my_remote_hub.py"
if ($pyw -and (Test-Path $hubPy)) {
    $action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$hubPy`" --tray" -WorkingDirectory $ProjectDir
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -MultipleInstances IgnoreNew
    Unregister-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -Confirm:$false -ErrorAction SilentlyContinue
    Register-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "MyRemoteHub v3.0 Silent Tray Guardian" | Out-Null
    Write-Host "[OK] Registered Boot Autostart Task: MyRemoteHub_AutoStart (RunLevel=Highest, Zero-UAC)." -ForegroundColor Green

    # Create Desktop Shortcut pointing to the smart launcher (pure-ASCII lookup for PS 5.1 safety)
    $desktop = [Environment]::GetFolderPath("Desktop")
    $batFile = Get-ChildItem $ProjectDir -Filter "*.bat" -ErrorAction SilentlyContinue | Where-Object { (Get-Content $_.FullName -Raw -ErrorAction SilentlyContinue) -match "--wake-or-task" } | Select-Object -First 1
    if ($batFile) {
        $wsh = New-Object -ComObject WScript.Shell
        $sc = $wsh.CreateShortcut((Join-Path $desktop "MyRemoteHub.lnk"))
        $sc.TargetPath = $batFile.FullName
        $sc.WorkingDirectory = $ProjectDir
        if (Test-Path $exe) { $sc.IconLocation = "$exe,0" }
        $sc.WindowStyle = 7
        $sc.Save()
        Write-Host "[OK] Desktop shortcut created: MyRemoteHub.lnk -> $($batFile.Name)" -ForegroundColor Green
    }

    # Start the tray guardian right now
    Start-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -ErrorAction SilentlyContinue
    Write-Host "[OK] Launched MyRemoteHub Tray Guardian in background." -ForegroundColor Green
} else {
    Write-Host "[INFO] pythonw.exe not found; skipped tray autostart registration (RustDesk service still boots automatically)." -ForegroundColor Yellow
}

Write-Host "==========================================================" -ForegroundColor Green
Write-Host " DONE! Final Verification:" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Get-Service RustDesk, Tailscale -ErrorAction SilentlyContinue | Select-Object Name, Status, StartType | Format-Table -AutoSize
Get-NetTCPConnection -LocalPort 21118 -State Listen -ErrorAction SilentlyContinue | Format-Table LocalAddress,LocalPort,OwningProcess -AutoSize
Get-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -ErrorAction SilentlyContinue | Select-Object TaskName, State | Format-Table -AutoSize
Read-Host "Press Enter to close this window"
