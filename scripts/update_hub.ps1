param(
    [string]$TargetDir = "",
    [string]$GitHubRepo = "",
    [string]$Branch = "main"
)

$ErrorActionPreference = "Stop"
$SourceDir = Split-Path -Parent $PSScriptRoot

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " MyRemoteHub v3.0 Smart Incremental Updater" -ForegroundColor Cyan
Write-Host " (Auto-detects install path, preserves config.json & bin/)" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

function Test-InstallDir([string]$DirPath) {
    if ([string]::IsNullOrWhiteSpace($DirPath)) { return $false }
    if (-not (Test-Path -LiteralPath $DirPath)) { return $false }
    return (Test-Path -LiteralPath (Join-Path $DirPath "bin\rustdesk\rustdesk.exe"))
}

function Find-InstalledDir([string]$StartDir) {
    # Tier 1: Running inside installed folder
    if (Test-InstallDir $StartDir) { return $StartDir }

    # Tier 2: Walk up 1..4 parent folders (e.g. patch unzipped inside D:\MyRemoteHub\...)
    $cur = $StartDir
    for ($i = 0; $i -lt 4; $i++) {
        $parent = Split-Path -Parent $cur
        if ([string]::IsNullOrWhiteSpace($parent) -or ($parent -eq $cur)) { break }
        if (Test-InstallDir $parent) { return $parent }
        $cur = $parent
    }

    # Tier 3: Inspect C:\Program Files\RustDesk 0-byte Junction target
    $link = "C:\Program Files\RustDesk"
    if (Test-Path -LiteralPath $link) {
        try {
            $item = Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
            $jt = $item.Target
            if ($jt -is [array]) { $jt = $jt[0] }
            if ($jt) {
                $cand = Split-Path -Parent (Split-Path -Parent $jt)
                if (Test-InstallDir $cand) { return $cand }
            }
        } catch {}
    }

    # Tier 4: Inspect MyRemoteHub_AutoStart Scheduled Task working directory
    try {
        $task = Get-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -ErrorAction SilentlyContinue
        if ($task -and $task.Actions[0].WorkingDirectory) {
            $wd = [string]$task.Actions[0].WorkingDirectory
            if (Test-InstallDir $wd) { return $wd }
        }
    } catch {}

    # Tier 5: Check common install paths across existing drives
    foreach ($guess in @("D:\MyRemoteHub", "E:\MyRemoteHub", "C:\MyRemoteHub")) {
        if (Test-InstallDir $guess) { return $guess }
    }
    return ""
}

# 1. Resolve TargetDir (the installed MyRemoteHub folder on this PC)
if ([string]::IsNullOrWhiteSpace($TargetDir)) {
    $detected = Find-InstalledDir $SourceDir
    if (-not [string]::IsNullOrWhiteSpace($detected)) {
        Write-Host "[AUTO] Detected installed folder: $detected" -ForegroundColor Green
        $TargetDir = $detected
    } else {
        # Fallback: WinForms folder picker or manual input
        try {
            Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop
            $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
            $dlg.Description = "Select your installed MyRemoteHub folder (contains bin\rustdesk)"
            if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
                $TargetDir = $dlg.SelectedPath
            }
        } catch {}
        if ([string]::IsNullOrWhiteSpace($TargetDir)) {
            $TargetDir = (Read-Host "Enter installed MyRemoteHub folder path (e.g. D:\MyRemoteHub)").Trim('"')
        }
    }
}

if ([string]::IsNullOrWhiteSpace($TargetDir) -or (-not (Test-Path -LiteralPath $TargetDir))) {
    Write-Host "[ERR] Target folder not found: $TargetDir" -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}
Write-Host "Target Install Dir: $TargetDir" -ForegroundColor Green

# Check config.json for saved github_repo if not passed
$cfgPath = Join-Path $TargetDir "config.json"
if ([string]::IsNullOrWhiteSpace($GitHubRepo) -and (Test-Path -LiteralPath $cfgPath)) {
    try {
        $cfg = Get-Content -LiteralPath $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($cfg.github_repo) { $GitHubRepo = [string]$cfg.github_repo }
    } catch {}
}

# If running in-place (SourceDir == TargetDir), default to user's official GitHub repo
$tempDownloadDir = ""
if ($SourceDir.TrimEnd('\') -ieq $TargetDir.TrimEnd('\')) {
    if ([string]::IsNullOrWhiteSpace($GitHubRepo)) {
        $defaultRepo = "https://github.com/longmeizai/remote_control"
        Write-Host ""
        Write-Host "Running inside installed folder -> GitHub Online Update Mode" -ForegroundColor Yellow
        $inputRepo = Read-Host "GitHub Repo URL (press Enter for default: $defaultRepo)"
        $GitHubRepo = if ([string]::IsNullOrWhiteSpace($inputRepo)) { $defaultRepo } else { $inputRepo.Trim() }
    }
}

# 2. If GitHubRepo is specified, fetch latest snapshot into temp folder
$SyncRoot = $SourceDir
if (-not [string]::IsNullOrWhiteSpace($GitHubRepo)) {
    $cleanRepo = $GitHubRepo.Trim().TrimEnd('/')
    if ($cleanRepo.EndsWith(".git")) { $cleanRepo = $cleanRepo.Substring(0, $cleanRepo.Length - 4) }
    $zipUrl = "$cleanRepo/archive/refs/heads/$Branch.zip"
    $tempDownloadDir = Join-Path $env:TEMP ("MyRemoteHub_Update_" + (Get-Date -Format "yyyyMMdd_HHmmss"))
    New-Item -ItemType Directory -Path $tempDownloadDir -Force | Out-Null
    $zipFile = Join-Path $tempDownloadDir "repo.zip"

    Write-Host "[1/4] Downloading latest code from GitHub (auto multi-mirror fallback)..." -ForegroundColor Yellow
    $candidates = @(
        $zipUrl,
        "https://gh-proxy.com/$zipUrl",
        "https://ghproxy.net/$zipUrl",
        "https://gh-proxy.org/$zipUrl",
        "https://hk.gh-proxy.com/$zipUrl"
    )
    $downloaded = $false
    $curlExe = (Get-Command curl.exe -ErrorAction SilentlyContinue).Source
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

    foreach ($candUrl in $candidates) {
        Write-Host "  Trying: $candUrl" -ForegroundColor DarkGray
        Remove-Item -LiteralPath $zipFile -Force -ErrorAction SilentlyContinue
        try {
            if ($curlExe) {
                & $curlExe -fsSL --connect-timeout 8 --max-time 25 -o $zipFile $candUrl 2>$null
            } else {
                Invoke-WebRequest -Uri $candUrl -OutFile $zipFile -UseBasicParsing -TimeoutSec 20
            }
            if ((Test-Path -LiteralPath $zipFile) -and ((Get-Item -LiteralPath $zipFile).Length -gt 1024)) {
                $hdr = [System.IO.File]::ReadAllBytes($zipFile)
                if ($hdr.Length -ge 2 -and $hdr[0] -eq 0x50 -and $hdr[1] -eq 0x4B) {
                    $downloaded = $true
                    Write-Host "  [OK] Downloaded via: $candUrl ($($hdr.Length) bytes)" -ForegroundColor Green
                    break
                }
            }
        } catch {}
    }

    if (-not $downloaded) {
        Write-Host "[ERR] Failed to download from GitHub and all mirrors. Check network/proxy or use offline patch ZIP." -ForegroundColor Red
        Remove-Item -LiteralPath $tempDownloadDir -Recurse -Force -ErrorAction SilentlyContinue
        Read-Host "Press Enter to close"
        exit 1
    }

    try {
        Expand-Archive -Path $zipFile -DestinationPath $tempDownloadDir -Force
        $extracted = Get-ChildItem -LiteralPath $tempDownloadDir | Where-Object { $_.PSIsContainer } | Select-Object -First 1
        if (-not $extracted) { throw "Archive extracted empty." }
        $SyncRoot = $extracted.FullName
        Write-Host "[OK] Extracted to temp staging dir." -ForegroundColor Green
    } catch {
        Write-Host "[ERR] Failed to extract downloaded archive: $_" -ForegroundColor Red
        Remove-Item -LiteralPath $tempDownloadDir -Recurse -Force -ErrorAction SilentlyContinue
        Read-Host "Press Enter to close"
        exit 1
    }
} else {
    Write-Host "[1/4] Using local patch folder: $SyncRoot" -ForegroundColor Yellow
}

# 3. SHA256 Differential Sync (NEVER overwrite config.json, bin/, android_apks/, backups)
Write-Host "[2/4] Comparing SHA256 hashes & applying changed files only..." -ForegroundColor Yellow
$excludeDirs = @("bin", "android_apks", "backup_flclash", "backup_update", "__pycache__", ".git")
$excludeFiles = @("config.json")
$backupDir = Join-Path $TargetDir ("backup_update\" + (Get-Date -Format "yyyyMMdd_HHmmss"))

$updatedCount = 0
$skippedCount = 0

$allFiles = Get-ChildItem -LiteralPath $SyncRoot -Recurse | Where-Object { -not $_.PSIsContainer }
foreach ($f in $allFiles) {
    $rel = $f.FullName.Substring($SyncRoot.Length).TrimStart('\', '/')
    $parts = $rel -split '[\\/]'
    if ($parts | Where-Object { $excludeDirs -contains $_ }) { continue }
    if ($excludeFiles -contains $f.Name) { continue }
    if ($f.Extension -in @(".zip", ".pyc", ".bak", ".log")) { continue }

    $dst = Join-Path $TargetDir $rel
    $dstDir = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $dstDir)) {
        New-Item -ItemType Directory -Path $dstDir -Force | Out-Null
    }

    $needCopy = $true
    if (Test-Path -LiteralPath $dst) {
        $h1 = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash
        $h2 = (Get-FileHash -LiteralPath $dst -Algorithm SHA256).Hash
        if ($h1 -eq $h2) {
            $needCopy = $false
            $skippedCount++
        } else {
            $bakDst = Join-Path $backupDir $rel
            $bakParent = Split-Path -Parent $bakDst
            if (-not (Test-Path -LiteralPath $bakParent)) { New-Item -ItemType Directory -Path $bakParent -Force | Out-Null }
            Copy-Item -LiteralPath $dst -Destination $bakDst -Force
        }
    }

    if ($needCopy) {
        Copy-Item -LiteralPath $f.FullName -Destination $dst -Force
        Write-Host "  [UPDATED] $rel" -ForegroundColor Green
        $updatedCount++
    }
}

Write-Host "[OK] Diff sync finished: $updatedCount file(s) updated, $skippedCount unchanged file(s) skipped." -ForegroundColor Cyan

# Clean temp download dir
if ($tempDownloadDir -and (Test-Path -LiteralPath $tempDownloadDir)) {
    Remove-Item -LiteralPath $tempDownloadDir -Recurse -Force -ErrorAction SilentlyContinue
}

# Clean stray nested bin\rustdesk\RustDesk if present
$nestedRd = Join-Path $TargetDir "bin\rustdesk\RustDesk"
if (Test-Path -LiteralPath $nestedRd) {
    Remove-Item -LiteralPath $nestedRd -Recurse -Force -ErrorAction SilentlyContinue
}

# 4. Restart Tray Guardian & Refresh Scheduled Task + Desktop Shortcut if Admin
Write-Host "[3/4] Refreshing MyRemoteHub Tray Guardian & Autostart..." -ForegroundColor Yellow
Stop-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match "my_remote_hub\.py" } | ForEach-Object {
    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
}
Get-Process -Name "pythonw" -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -match "MyRemoteHub" } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($isAdmin) {
    $pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
    if (-not $pyw) { $pyw = (Get-Command python.exe -ErrorAction SilentlyContinue).Source }
    $hubPy = Join-Path $TargetDir "my_remote_hub.py"
    if ($pyw -and (Test-Path -LiteralPath $hubPy)) {
        $action = New-ScheduledTaskAction -Execute $pyw -Argument "`"$hubPy`" --tray" -WorkingDirectory $TargetDir
        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
        $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -MultipleInstances IgnoreNew
        Unregister-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -Confirm:$false -ErrorAction SilentlyContinue
        Register-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "MyRemoteHub v3.0 Silent Tray Guardian" | Out-Null
        Start-ScheduledTask -TaskName "MyRemoteHub_AutoStart" -ErrorAction SilentlyContinue
        Write-Host "[OK] Refreshed & restarted MyRemoteHub_AutoStart (Zero-UAC Boot Tray Guardian)." -ForegroundColor Green

        # Ensure Desktop shortcut points to this PC's actual TargetDir launcher
        $desktop = [Environment]::GetFolderPath("Desktop")
        $batFile = Get-ChildItem -LiteralPath $TargetDir -Filter "*.bat" -ErrorAction SilentlyContinue | Where-Object { (Get-Content -LiteralPath $_.FullName -Raw -ErrorAction SilentlyContinue) -match "--wake-or-task" } | Select-Object -First 1
        if ($batFile) {
            $exe = Join-Path $TargetDir "bin\rustdesk\rustdesk.exe"
            $wsh = New-Object -ComObject WScript.Shell
            $sc = $wsh.CreateShortcut((Join-Path $desktop "MyRemoteHub.lnk"))
            $sc.TargetPath = $batFile.FullName
            $sc.WorkingDirectory = $TargetDir
            if (Test-Path -LiteralPath $exe) { $sc.IconLocation = "$exe,0" }
            $sc.WindowStyle = 7
            $sc.Save()
            Write-Host "[OK] Desktop shortcut updated: MyRemoteHub.lnk -> $($batFile.FullName)" -ForegroundColor Green
        }
    }
} else {
    Write-Host "[INFO] Non-admin mode: skipped Scheduled Task refresh." -ForegroundColor Yellow
}

Write-Host "[4/4] Upgrade Complete!" -ForegroundColor Green
$verFile = Join-Path $TargetDir "VERSION.txt"
if (Test-Path -LiteralPath $verFile) { Write-Host ("  Current Version: " + (Get-Content -LiteralPath $verFile -Raw).Trim()) -ForegroundColor Cyan }
Write-Host "  You may now safely delete the extracted patch folder." -ForegroundColor DarkGray
Read-Host "Press Enter to close"
