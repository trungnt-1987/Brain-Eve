# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Install the package the way a user gets it, use its window, measure it, close it, kill it and
# remove it. GitHub's Windows machines only: it trusts the throw-away certificate.
param([Parameter(Mandatory)][string]$Out, [Parameter(Mandatory)][string]$Pictures)
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "Only for the throw-away machines of GitHub: it opens a debugging port and trusts a test certificate." }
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
    # A Process object reads its numbers when asked: they are taken down at once.
    $before = @{}; Get-Family $shell.Id | ForEach-Object { $before[$_.Id] = $_.CPU }
    Start-Sleep 60
    $use = Get-Family $shell.Id | ForEach-Object { [pscustomobject]@{ Name = $_.Name; Percent = ($_.CPU - ($before[$_.Id] ?? 0)) / 60 * 100 } } |
        Group-Object Name | ForEach-Object { [pscustomobject]@{ Name = $_.Name; Percent = ($_.Group | Measure-Object Percent -Sum).Sum } }
    "== $When"; $rows
    "CPU over 60 s: {0:N2}% of one core ({1})" -f ($use | Measure-Object Percent -Sum).Sum, (($use | ForEach-Object { "{0} {1:N2}" -f $_.Name, $_.Percent }) -join ", ")
}
function Use-Window([string]$Part) {
    # Out-Host keeps the lines in order with ours; the exit code says whether every step passed.
    Push-Location $env:RUNNER_TEMP
    node "$PSScriptRoot/thu_giao_dien.mjs" $Part $Pictures | Out-Host
    if ($LASTEXITCODE) { $script:problems++ }
    Pop-Location
}
$problems = 0
$app = "$Out/app"

"== Programs of the package"
$text = "Xin chào, đây là giọng đọc của Eve."
$text | & "$app/python/python.exe" -I -X utf8 "$app/piper/piper.py" --model "$app/piper/voices/vi_VN-vais1000-medium.onnx" --output_file "$env:RUNNER_TEMP/thu.wav" 2>&1 | Select-Object -Last 3
"piper: {0:N0} KB of sound" -f ((Get-Item "$env:RUNNER_TEMP/thu.wav").Length / 1KB)
foreach ($program in @("git/cmd/git.exe", "--version"), @("node/node.exe", "--version"), @("rclone/rclone.exe", "version"), @("tunnel/cloudflared.exe", "--version"), @("codex/codex.exe", "--version")) {
    "$($program[0]): $(& "$app/$($program[0])" $program[1] 2>&1 | Select-Object -First 1)"
    if ($LASTEXITCODE) { $problems++ }
}

# Test only: lets thu_giao_dien.mjs press the buttons of the real window. These machines run
# everything elevated, where WebView2 reads the policies of the machine, not of the user.
$policy = "HKLM:\Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
New-Item $policy -Force | Out-Null
Set-ItemProperty $policy -Name "EveBrain.exe" -Value "--remote-debugging-port=9222"
try {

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
Start-Sleep 6
Save-Screen "cua-so"
Use-Window "first"
$shell.Refresh()
"Still running in the tray: $(-not $shell.HasExited)"
Start-Process "shell:AppsFolder\$($package.PackageFamilyName)!EveBrain"  # a second start shows the first
Start-Sleep 20
Show-Use "window open"
# By its title: MainWindowHandle may be a helper window of the same program. 16 is WM_CLOSE.
Add-Type -Name W -Namespace U -MemberDefinition ('[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindow(string kind, string title);' +
    '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint what, IntPtr a, IntPtr b);')
"Close button: $([U.W]::PostMessage([U.W]::FindWindow([NullString]::Value, "Eve Brain"), 16, 0, 0))"
Start-Sleep 20
Show-Use "window hidden"

"Who can read the keys folder:"; icacls "$env:USERPROFILE/Eve Brain/keys" | Select-Object -SkipLast 2

$family = Get-Family $shell.Id
Stop-Process -Id $shell.Id -Force
Start-Sleep 5
$left = @($family | Where-Object { $_.Id -ne $shell.Id -and -not $_.HasExited })
"Left running after the program is killed: $($left.Count) $($left.Name -join ', ')"

$port = Start-Eve
"Second start: listening after {0:N1} s" -f $clock.Elapsed.TotalSeconds
Start-Sleep 6
Use-Window "second"
$clock.Restart()
if (-not $shell.WaitForExit(15000)) { "Did not quit"; $problems++; Save-Screen "chua-thoat"; Stop-Process -Id $shell.Id -Force } else { "Quit in {0:N1} s" -f $clock.Elapsed.TotalSeconds }
"Left running after quitting: $(@(Get-Process python, node, cloudflared, codex -ErrorAction SilentlyContinue | Where-Object Path -like "*EveOne.EveBrain*").Count)"
Get-ChildItem "$env:USERPROFILE/Eve Brain/logs" | ForEach-Object { "$($_.Name): {0:N0} KB" -f ($_.Length / 1KB) }
"Warnings in the logs:"; Get-ChildItem "$env:USERPROFILE/Eve Brain/logs/*.log" | Get-Content | Where-Object { $_ -match '"level": ?"(WARNING|ERROR|CRITICAL)"|Traceback|panicked' } | Select-Object -Last 25

Remove-AppxPackage $package.PackageFullName
"Data kept after removal: $(Test-Path "$env:USERPROFILE/Eve Brain/data/core.db")"
} finally { Remove-Item $policy -Recurse -Force -ErrorAction SilentlyContinue }
if ($left.Count -or $problems) { exit 1 }
