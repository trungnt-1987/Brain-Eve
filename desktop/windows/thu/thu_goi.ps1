# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Install the trial package the way a user gets it, open it, measure it, close it, kill it and
# remove it. GitHub's Windows machines only: it trusts the throw-away certificate.
param([Parameter(Mandatory)][string]$Out, [Parameter(Mandatory)][string]$Pictures)
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force $Pictures | Out-Null
Import-Module Appx -UseWindowsPowerShell -WarningAction SilentlyContinue
Add-Type -AssemblyName System.Drawing, System.Windows.Forms

function Save-Screen([string]$Name) {
    $area = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $picture = [System.Drawing.Bitmap]::new($area.Width, $area.Height)
    [System.Drawing.Graphics]::FromImage($picture).CopyFromScreen($area.Location, [System.Drawing.Point]::Empty, $area.Size)
    $picture.Save("$Pictures/$Name.png")
    # A small copy in the job log too, readable where the artifact store is not.
    $small = [System.Drawing.Bitmap]::new($picture, 1024, [int](1024 * $area.Height / $area.Width))
    $bytes = [System.IO.MemoryStream]::new()
    $small.Save($bytes, [System.Drawing.Imaging.ImageFormat]::Jpeg)
    Write-Host "PICTURE $Name $([Convert]::ToBase64String($bytes.ToArray()))"
}
function Get-Family([int]$Id) {
    $all = Get-CimInstance Win32_Process
    $found = @($Id)
    do { $count = $found.Count; $found = @($all | Where-Object { $_.ParentProcessId -in $found -or $_.ProcessId -in $found } | ForEach-Object ProcessId) } while ($found.Count -gt $count)
    Get-Process -Id $found -ErrorAction SilentlyContinue
}
function Show-Use([string]$When) {
    $rows = Get-Family $shell.Id | Group-Object Name | ForEach-Object {
        "{0} x{1}: {2:N0} MB private" -f $_.Name, $_.Count, (($_.Group | Measure-Object PrivateMemorySize64 -Sum).Sum / 1MB)
    }
    $cpu = (Get-Family $shell.Id | Measure-Object CPU -Sum).Sum; Start-Sleep 30
    $used = (Get-Family $shell.Id | Measure-Object CPU -Sum).Sum - $cpu
    "== $When"; $rows; "CPU over 30 s: {0:N2}% of one core" -f ($used / 30 * 100)
}

Import-Certificate "$Out/thu.cer" -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
$clock = [Diagnostics.Stopwatch]::StartNew()
Add-AppxPackage (Get-Item "$Out/*.msix").FullName
$package = Get-AppxPackage EveOne.EveBrain.Trial
"Installed in {0:N1} s as {1}" -f $clock.Elapsed.TotalSeconds, $package.PackageFullName

function Start-Eve {
    $clock.Restart()
    Start-Process "shell:AppsFolder\$($package.PackageFamilyName)!EveBrain"
    while ($clock.Elapsed.TotalSeconds -lt 120) {
        Start-Sleep -Milliseconds 300
        $script:shell = Get-Process EveBrain -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $shell) { continue }
        $ids = @(Get-Family $shell.Id | Where-Object Name -eq python | ForEach-Object Id)
        $port = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object OwningProcess -in $ids | Select-Object -First 1
        if ($port) { return $port }
    }
}
$port = Start-Eve
Get-Content "$env:USERPROFILE/Eve Brain/logs/eve.log" -Tail 15 -ErrorAction SilentlyContinue
if (-not $port) { Save-Screen "loi"; throw "Eve did not start in 120 s" }
"Server listening after {0:N1} s on {1}" -f $clock.Elapsed.TotalSeconds, $port.LocalAddress
Start-Sleep 12
Save-Screen "cua-so"
Show-Use "window open"

"Close button: $($shell.CloseMainWindow())"
Start-Sleep 5
$shell.Refresh()
"Still running in the tray: $(-not $shell.HasExited)"
Save-Screen "sau-khi-dong"
Show-Use "window hidden"

"Who can read the keys folder:"; icacls "$env:USERPROFILE/Eve Brain/keys" | Select-Object -SkipLast 2

$family = Get-Family $shell.Id
Stop-Process -Id $shell.Id -Force
Start-Sleep 5
$left = @($family | Where-Object { $_.Id -ne $shell.Id -and -not $_.HasExited })
"Left running after the program is killed: $($left.Count) $($left.Name -join ', ')"

$port = Start-Eve
"Second start: listening after {0:N1} s" -f $clock.Elapsed.TotalSeconds
Stop-Process -Id $shell.Id -Force
Start-Sleep 3

Remove-AppxPackage $package.PackageFullName
"Data kept after removal: $(Test-Path "$env:USERPROFILE/Eve Brain/data/core.db")"
if ($left.Count) { exit 1 }
