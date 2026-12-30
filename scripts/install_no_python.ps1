Add-Type -AssemblyName System.Windows.Forms
$src = Split-Path -Parent $PSScriptRoot
$fbd = New-Object System.Windows.Forms.FolderBrowserDialog
$fbd.Description = "Select install folder for MyRemoteHub (e.g. D:\MyRemoteHub)"
$fbd.SelectedPath = "D:\"
if ($fbd.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) {
    Write-Host "Installation cancelled." -ForegroundColor Yellow
    exit 0
}
$dst = Join-Path $fbd.SelectedPath "MyRemoteHub"
Write-Host "Installing to: $dst ..." -ForegroundColor Cyan
New-Item -ItemType Directory -Path $dst -Force | Out-Null
Get-ChildItem -Path $src -Force | Where-Object { $_.Name -notin @("???","__pycache__") } | Copy-Item -Destination $dst -Recurse -Force
Write-Host "[OK] Files copied to $dst" -ForegroundColor Green
Write-Host "Launching Admin Setup (Service + Firewall + Password)..." -ForegroundColor Yellow
Start-Process powershell -Verb RunAs -ArgumentList '-NoExit','-ExecutionPolicy','Bypass','-File',"`"$dst\scripts\setup_admin_all.ps1`""
