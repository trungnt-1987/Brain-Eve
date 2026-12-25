# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Install the real setup, use its window, measure it, close it, kill it, let it update itself to a
# second version and remove it. Both folders have blanks and Vietnamese letters, as the folders of
# many users do. GitHub's Windows machines only.
param([Parameter(Mandatory)][string]$Out, [Parameter(Mandatory)][string]$Pictures)
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "Only for the throw-away machines of GitHub: it opens a debugging port and changes the installed program." }
New-Item -ItemType Directory -Force $Pictures | Out-Null
Add-Type -AssemblyName System.Drawing, System.Windows.Forms

$program = "C:\Phần mềm\EveBrain" # with the program itself in "app"
$data = "C:\Dữ liệu của Lan\EveBrain"
$next = "9.9.9"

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
    node "$PSScriptRoot/thu_giao_dien.mjs" $Part $Pictures "$program\app" | Out-Host
    if ($LASTEXITCODE) { $script:problems++ }
    Pop-Location
}
$problems = 0
$app = "$Out/app"

# Test only: lets thu_giao_dien.mjs press the buttons of the real window. These machines run
# everything elevated, where WebView2 reads the policies of the machine, not of the user.
$policy = "HKLM:\Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
New-Item $policy -Force | Out-Null
Set-ItemProperty $policy -Name "EveBrain.exe" -Value "--remote-debugging-port=9222 --use-fake-device-for-media-stream --use-fake-ui-for-media-stream" # there is no microphone
try {

. "$PSScriptRoot/bo_webview2.ps1"
Remove-WebView2
if (Get-WebView2) { "WRONG: WebView2 is still there, so nothing is said about a Windows without it"; $problems++ }
$clock = [Diagnostics.Stopwatch]::StartNew()
$setup = Start-Process "$Out\EveBrain-Setup.exe" "/S /ACCEPT /DATA=$data /D=$program" -PassThru -Wait
"Installed in {0:N1} s, exit code {1}" -f $clock.Elapsed.TotalSeconds, $setup.ExitCode
if ($setup.ExitCode) { throw "the setup failed" }
"The setup brought WebView2: $(Get-WebView2)"
if (-not (Get-WebView2)) { throw "the setup did not bring WebView2" }
# The same program again, for the version it updates to.
Copy-Item "$program/app" $app -Recurse
Remove-Item "$app/Uninstall.exe"

"== Programs of the package"
$text = "Xin chào, đây là giọng đọc của Eve."
$text | & "$app/python/python.exe" -I -X utf8 "$app/piper/piper.py" --model "$app/piper/voices/vi_VN-vais1000-medium.onnx" --output_file "$env:RUNNER_TEMP/thu.wav" 2>&1 | Select-Object -Last 3
"piper: {0:N0} KB of sound" -f ((Get-Item "$env:RUNNER_TEMP/thu.wav").Length / 1KB)
foreach ($one in @("git/cmd/git.exe", "--version"), @("node/node.exe", "--version"), @("rclone/rclone.exe", "version"), @("tunnel/cloudflared.exe", "--version"), @("codex/codex.exe", "--version")) {
    "$($one[0]): $(& "$app/$($one[0])" $one[1] 2>&1 | Select-Object -First 1)"
    if ($LASTEXITCODE) { $problems++ }
}

$info = (Get-Item "$program\app\EveBrain.exe").VersionInfo
"EveBrain.exe: $($info.ProductName) $($info.ProductVersion) | $($info.CompanyName) | $($info.LegalCopyright)"

function Start-Eve {
    $clock.Restart()
    Start-Process "$program\app\EveBrain.exe"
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
Get-Content "$data/logs/eve.log" -Tail 15 -ErrorAction SilentlyContinue
if (-not $port) { Save-Screen "loi"; throw "Eve did not start in 120 s" }
"Server listening after {0:N1} s on {1}" -f $clock.Elapsed.TotalSeconds, $port.LocalAddress
Start-Sleep 6
Save-Screen "cua-so"
Use-Window "first"
$shell.Refresh()
"Still running in the tray: $(-not $shell.HasExited)"
Start-Process "$program\app\EveBrain.exe"  # a second start shows the first
Start-Sleep 20
Show-Use "window open"
# MainWindowHandle may be a helper window of the same program. 16 is WM_CLOSE.
Add-Type -Path "$env:RUNNER_TEMP/eve-windows.dll"  # made by thu_giao_dien.mjs
Add-Type -Name W -Namespace U -MemberDefinition '[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint what, IntPtr a, IntPtr b);'
"Close button: $([U.W]::PostMessage([Eve]::Main($shell.Id), 16, 0, 0))"
Start-Sleep 20
Show-Use "window hidden"

"Who can read the keys folder:"; icacls "$data/keys" | Select-Object -SkipLast 2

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
"Left running after quitting: $(@(Get-Process python, node, cloudflared, codex -ErrorAction SilentlyContinue | Where-Object Path -like "$program\*").Count)"
Get-ChildItem "$data/logs" | ForEach-Object { "$($_.Name): {0:N0} KB" -f ($_.Length / 1KB) }
"Warnings in the logs:"; Get-ChildItem "$data/logs/*.log" | Get-Content | Where-Object { $_ -match '"level": ?"(WARNING|ERROR|CRITICAL)"|Traceback|panicked' } | Select-Object -Last 25

"== Claude Code, fetched by Eve itself"
if (Get-ChildItem "$app" -Recurse -Filter "claude.exe") { "It is in the package"; $problems++ }
$claude = Get-Item "$program\claude-code\*\claude.exe" -ErrorAction SilentlyContinue
if ($claude) { "{0}: {1}, signed by {2}" -f $claude.FullName, (& $claude.FullName --version), (Get-AuthenticodeSignature $claude.FullName).SignerCertificate.Subject } else { "It did not arrive"; $problems++ }
if ((Get-ChildItem "$program\claude-code").Count -ne 1) { "Something is left beside it"; $problems++ }

"== Eve updates itself"
# The real program with three changes: it asks this machine instead of GitHub, trusts a key made
# here, and the version it finds is the same program under the name $next.
function Edit-Eve([string]$Folder, [string]$Version) {
    $eve = "$Folder\python\Lib\site-packages\eve"
    $signer = (Get-Content "$Out/khoa-thu.pub").Split(" ")[1]
    (Get-Content "$eve\desktop\signed.py" -Raw) -creplace '(?m)^KEYS: tuple\[str, \.\.\.\] = .*$', "KEYS: tuple[str, ...] = (`"$signer`",)" | Set-Content "$eve\desktop\signed.py"
    (Get-Content "$eve\desktop\update.py" -Raw) -creplace '(?m)^RELEASES = .*$', 'RELEASES = "http://127.0.0.1:9333/releases"' | Set-Content "$eve\desktop\update.py"
    if ($Version) { Set-Content "$eve\__init__.py" "__all__ = [`"__version__`"]`n__version__ = `"$Version`"`n" }
    & "$Folder\python\python.exe" -I -m compileall -q -f --invalidation-mode unchecked-hash "$eve\__init__.py" "$eve\desktop"
    if ($LASTEXITCODE) { throw "the changed Eve cannot be read" }
}
ssh-keygen -q -t ed25519 -N "" -C thu -f "$Out/khoa-thu"
Edit-Eve "$program\app"
Edit-Eve $app $next
$clock.Restart()
$site = "$Out/trang/releases"
New-Item -ItemType Directory -Force "$site/latest/download", "$site/download/eve-v$next" | Out-Null
& "$PSScriptRoot/../bo-cai.ps1" -App $app -Out "$site/download/eve-v$next/EveBrain-Setup.exe" -Version $next -Quick
$installed = (Get-ChildItem $app -Recurse -File -Force | Measure-Object Length -Sum).Sum
python -X utf8 "$PSScriptRoot/../ban-moi.py" "$site/download/eve-v$next/EveBrain-Setup.exe" $next $installed "$Out/thu.json"
# The commands of docs/ops/ky-ban-windows.md, in a repository of their own.
git init -q "$Out/kho"
git -C "$Out/kho" -c user.name=thu -c user.email=thu@example.invalid commit -q --allow-empty -m thu
git -C "$Out/kho" -c user.name=thu -c user.email=thu@example.invalid -c gpg.format=ssh -c user.signingkey="$Out/khoa-thu" tag -s --cleanup=verbatim -F "$Out/thu.json" "windows-v$next"
if ($LASTEXITCODE) { throw "the trial's tag was not signed" }
cmd /c "git -C `"$Out/kho`" cat-file tag windows-v$next > `"$site/latest/download/EveBrain-windows.update`""
"The next version was made in {0:N0} s: {1:N0} MB" -f $clock.Elapsed.TotalSeconds, ((Get-Item "$site/download/eve-v$next/EveBrain-Setup.exe").Length / 1MB)
$server = Start-Process python "-m http.server 9333 --bind 127.0.0.1 --directory `"$Out/trang`"" -PassThru -WindowStyle Hidden
$port = Start-Eve
Start-Sleep 6
Use-Window "update"
$before = $shell
$clock.Restart()
if (-not $before.WaitForExit(240000)) { "Eve was not closed by its update"; $problems++; Save-Screen "chua-cap-nhat" }
"Closed for the update after {0:N1} s" -f $clock.Elapsed.TotalSeconds
$port = $null
while (-not $port -and $clock.Elapsed.TotalSeconds -lt 300) {
    Start-Sleep -Milliseconds 300
    $shell = Get-Process EveBrain -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($shell) { $port = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object OwningProcess -in @(Get-Family $shell.Id | Where-Object Name -eq python | ForEach-Object Id) | Select-Object -First 1 }
}
"Listening again after {0:N1} s" -f $clock.Elapsed.TotalSeconds
if (-not $port) { $problems++; Save-Screen "khong-mo-lai"; Get-Content "$data/logs/eve.log" -Tail 20 }
Start-Sleep 6
Use-Window "updated"
if (-not $shell.WaitForExit(15000)) { "Did not quit"; $problems++ }
Stop-Process -Id $server.Id -Force
$beside = @(Get-ChildItem $program -Force)
"In the program folder: $($beside.Name -join ', ')"; if (($beside.Name -join " ") -ne "app claude-code .evebrain") { $problems++ }
if (-not (Test-Path $claude.FullName)) { "The update took Claude Code away"; $problems++ }
"In the updates folder: $((Get-ChildItem "$data/updates").Name -join ', ')"

"== Removal"
Start-Process "$program\app\Uninstall.exe" "/S" -Wait
foreach ($i in 1..120) { if (-not (Test-Path $program)) { break }; Start-Sleep -Milliseconds 500 }
"Program gone: $(-not (Test-Path $program))"; if (Test-Path $program) { $problems++ }
"Data kept after removal: $(Test-Path "$data/data/core.db")"
} finally { Remove-Item $policy -Recurse -Force -ErrorAction SilentlyContinue }
if ($left.Count -or $problems) { exit 1 }
