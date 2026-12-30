param(
    [ValidateSet("on", "off", "toggle")]
    [string]$Action = "toggle"
)

$ProjectDir = Split-Path -Parent $PSScriptRoot
$vdispDir = Join-Path $ProjectDir "bin\usbmmidd_v2"
$inst = Get-ChildItem $vdispDir -Recurse -Filter "deviceinstaller64.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $inst) {
    Write-Host "[ERROR] deviceinstaller64.exe not found under $vdispDir" -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

Set-Location $inst.DirectoryName
$vdisp = Get-PnpDevice -Class Display -Status OK -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match "USB Mobile Monitor|usbmmidd|Amyuni" }

if ($Action -eq "off") {
    & $inst.FullName enableidd 0 | Out-Host
    Write-Host "[OK] Virtual display turned OFF." -ForegroundColor Yellow
} elseif ($Action -eq "on") {
    & $inst.FullName enableidd 1 | Out-Host
    Write-Host "[OK] Virtual display turned ON." -ForegroundColor Green
} else {
    if ($vdisp) {
        & $inst.FullName enableidd 0 | Out-Host
        Write-Host "[OK] Virtual display turned OFF." -ForegroundColor Yellow
    } else {
        & $inst.FullName enableidd 1 | Out-Host
        Write-Host "[OK] Virtual display turned ON." -ForegroundColor Green
    }
}
Start-Sleep -Seconds 1
