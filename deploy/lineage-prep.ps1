# Downloads everything needed to install official LineageOS 23.x on a Galaxy Tab S6 Lite LTE (SM-P615,
# codename gta4xl) into C:\LineageTab and verifies the LineageOS files' SHA-256 checksums.
# Follows https://wiki.lineageos.org/devices/gta4xl/install/  (nothing is flashed by this script)
# Usage (PowerShell):  irm https://raw.githubusercontent.com/meirvbb-png/cryptppilot-ai/claude/computer-check-optimization-l2lweg/deploy/lineage-prep.ps1 | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$D = 'C:\LineageTab'
New-Item -ItemType Directory -Force -Path $D | Out-Null
Set-Location $D
function Say($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Get-File($url, $out) { if (-not (Test-Path $out)) { Invoke-WebRequest $url -OutFile $out -UseBasicParsing } }

Say '1/5 ADB (Google platform-tools)'
Get-File 'https://dl.google.com/android/repository/platform-tools-latest-windows.zip' "$D\platform-tools.zip"
Expand-Archive "$D\platform-tools.zip" -DestinationPath $D -Force

Say '2/5 samloader-rs (flashing tool recommended by LineageOS)'
try {
    $rel = Invoke-RestMethod 'https://api.github.com/repos/topjohnwu/samloader-rs/releases/latest'
    $asset = $rel.assets | Where-Object { $_.name -like '*windows-x86_64.zip' } | Select-Object -First 1
    $samUrl = $asset.browser_download_url
} catch { $samUrl = 'https://github.com/topjohnwu/samloader-rs/releases/download/2.2.0/samloader-v2.2.0-windows-x86_64.zip' }
Get-File $samUrl "$D\samloader.zip"
Expand-Archive "$D\samloader.zip" -DestinationPath "$D\samloader" -Force
$sam = Get-ChildItem "$D\samloader" -Recurse -Filter 'samloader*.exe' | Select-Object -First 1
Copy-Item $sam.FullName "$D\samloader.exe" -Force

Say '3/5 LineageOS (latest official build for gta4xl) + Lineage Recovery'
$build = (Invoke-RestMethod 'https://download.lineageos.org/api/v2/devices/gta4xl/builds')[0]
foreach ($f in $build.files) {
    if ($f.filename -like 'lineage-*.zip' -or $f.filename -eq 'recovery.img') {
        $out = Join-Path $D $f.filename
        Write-Host "  $($f.filename)  ($([math]::Round($f.size/1MB)) MB)"
        Get-File $f.url $out
        $h = (Get-FileHash $out -Algorithm SHA256).Hash.ToLower()
        if ($h -ne $f.sha256) { Remove-Item $out; throw "Checksum mismatch for $($f.filename) - run the script again." }
        Write-Host "    checksum OK" -ForegroundColor Green
    }
}

Say '4/5 Google Play (MindTheGapps 16, arm64 - required for TradingView from Play Store)'
try {
    $g = Invoke-RestMethod 'https://api.github.com/repos/MindTheGapps/16.0.0-arm64/releases/latest'
    $ga = $g.assets | Where-Object { $_.name -like '*.zip' } | Select-Object -First 1
    Get-File $ga.browser_download_url (Join-Path $D $ga.name)
    Write-Host "  $($ga.name)"
} catch {
    Write-Host "  Could not fetch MindTheGapps automatically. Download the latest .zip from" -ForegroundColor Yellow
    Write-Host "  https://github.com/MindTheGapps/16.0.0-arm64/releases/latest  into $D" -ForegroundColor Yellow
}

Say '5/5 Checking'
$env:Path = "$D\platform-tools;$D;$env:Path"
& "$D\platform-tools\adb.exe" version | Select-Object -First 1
& "$D\samloader.exe" --version 2>$null
Get-ChildItem $D -File | Where-Object { $_.Name -match '\.(zip|img|exe)$' } | Format-Table Name, @{n='MB';e={[math]::Round($_.Length/1MB)}} -AutoSize
Write-Host "`nREADY. All files are in $D" -ForegroundColor Green
Write-Host "To use the tools in a new PowerShell window run:  cd C:\LineageTab; `$env:Path = 'C:\LineageTab\platform-tools;C:\LineageTab;' + `$env:Path" -ForegroundColor Green
