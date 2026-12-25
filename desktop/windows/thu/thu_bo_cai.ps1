# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Try the setup by itself, with a small stand-in for the program: its pages in both languages, what
# it refuses, an update over a running program, one that cannot be done and the removal. GitHub's
# Windows machines only: it writes to the registry and to C:\Thu.
param([Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "Only for the throw-away machines of GitHub." }
Add-Type -AssemblyName System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type -Name W -Namespace U -MemberDefinition @'
[DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint what, IntPtr a, IntPtr b);
[DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint what, IntPtr a, IntPtr b);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, uint what, IntPtr a, string b);
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr SendMessage(IntPtr h, uint what, IntPtr a, System.Text.StringBuilder b);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
[DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr h, uint which);
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
'@
[U.W]::SetProcessDPIAware() | Out-Null
$script:problems = 0
function Check([string]$What, [bool]$Right) {
    if ($Right) { "  OK    $What" } else { "  WRONG $What"; $script:problems++ }
}
function Wait-For([scriptblock]$Ready, [int]$Seconds = 60) {
    $until = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $until) { $found = & $Ready; if ($found) { return $found }; Start-Sleep -Milliseconds 200 }
}
$ui = [Windows.Automation.AutomationElement]
function Find-Window($Process) {
    Wait-For { $ui::RootElement.FindFirst("Children", [Windows.Automation.PropertyCondition]::new($ui::ProcessIdProperty, $Process.Id)) } 30
}
function Find-Part($Window, [string]$Name) {
    $all = $Window.FindAll("Descendants", [Windows.Automation.Condition]::TrueCondition)
    $all | Where-Object { $_.Current.Name -like $Name -and -not $_.Current.IsOffscreen } | Select-Object -First 1
}
function Press($Window, [string]$Name) {
    $part = Wait-For { Find-Part $Window $Name } 10
    if (-not $part) { Check "there is '$Name'" $false; return }
    # A dialog that is not the active one may ignore the click.
    [U.W]::SetForegroundWindow([U.W]::GetAncestor($part.Current.NativeWindowHandle, 2)) | Out-Null
    [U.W]::PostMessage($part.Current.NativeWindowHandle, 0xF5, 0, 0) | Out-Null # BM_CLICK
    Start-Sleep -Milliseconds 600
}
function Get-Fields($Window) {
    $Window.FindAll("Descendants", [Windows.Automation.PropertyCondition]::new($ui::ClassNameProperty, "Edit")) | Where-Object { -not $_.Current.IsOffscreen } | Sort-Object { $_.Current.BoundingRectangle.Top }
}
function Read-Field($Field) {
    $handle = $Field.Current.NativeWindowHandle
    $text = [Text.StringBuilder]::new(100000)
    [U.W]::SendMessage($handle, 0xD, $text.Capacity, $text) | Out-Null # WM_GETTEXT
    $text.ToString()
}
function Write-Field($Field, [string]$Text) { [U.W]::SendMessage($Field.Current.NativeWindowHandle, 0xC, 0, $Text) | Out-Null }
function Save-Window($Window, [string]$Name) {
    [U.W]::SetForegroundWindow($Window.Current.NativeWindowHandle) | Out-Null
    Start-Sleep -Milliseconds 400
    $r = $Window.Current.BoundingRectangle
    $picture = [Drawing.Bitmap]::new([int]$r.Width, [int]$r.Height)
    [Drawing.Graphics]::FromImage($picture).CopyFromScreen([int]$r.Left, [int]$r.Top, 0, 0, $picture.Size)
    $bytes = [IO.MemoryStream]::new()
    $picture.Save($bytes, [Drawing.Imaging.ImageFormat]::Png)
    Write-Host "PICTURE $Name $([Convert]::ToBase64String($bytes.ToArray()))"
}
function Read-Key([string]$Path, [string]$Name) { (Get-ItemProperty "HKCU:\$Path" -ErrorAction SilentlyContinue).$Name }
function Run-Setup([string]$File, [string]$Options) {
    $process = Start-Process $File $Options -PassThru
    if (-not $process.WaitForExit(120000)) { Stop-Process $process -Force; return "endless" }
    $process.ExitCode
}
$log = Join-Path ([IO.Path]::GetTempPath()) "eve-gia.log"
Remove-Item $log -ErrorAction SilentlyContinue

# Only administrators there: as in the user's own folder, nobody else can swap a folder.
New-Item -ItemType Directory -Force "C:\Thu" | Out-Null
icacls "C:\Thu" /inheritance:r /grant:r "*S-1-5-32-544:(OI)(CI)F" | Out-Null
# Folders come first in a listing.
function Test-Alone([string]$Folder) {
    $names = (Get-ChildItem $Folder -Force).Name -join " "
    if ($names -ne "app claude-code .evebrain") { Write-Host "  in ${Folder}: $names" }
    $names -eq "app claude-code .evebrain"
}
function Test-Closed([string]$Folder) { -not (icacls $Folder | Select-String "Everyone|BUILTIN\\Users|Authenticated") }

"== Two versions with a stand-in program"
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
foreach ($version in "0.1.33", "0.1.34") {
    $app = "$Out\gia-$version"
    New-Item -ItemType Directory -Force "$app/python/Lib/thư mục có dấu" | Out-Null
    & $csc /nologo /target:winexe "/out:$app\EveBrain.exe" "$PSScriptRoot\Gia.cs"
    if ($LASTEXITCODE) { throw "the stand-in was not built" }
    Set-Content "$app/ban.txt" $version
    Set-Content "$app/python/Lib/thư mục có dấu/tệp $version.txt" "x"
    Copy-Item "$PSScriptRoot/../vo/icons/icon.png" $app
    & "$PSScriptRoot/../bo-cai.ps1" -App $app -Out "$Out/EveBrain-$version-Setup.exe" -Version $version
}
& "$PSScriptRoot/../bo-cai.ps1" -App "$Out/gia-0.1.34" -Out "$Out/EveBrain-terms-Setup.exe" -Version 0.1.35 -Terms 2
$one, $two, $three = "0.1.33", "0.1.34", "terms" | ForEach-Object { "$Out\EveBrain-$_-Setup.exe" }
$info = (Get-Item $one).VersionInfo
"  $($info.ProductName) | $($info.CompanyName) | $($info.LegalCopyright) | $($info.Comments) | $($info.FileVersion)"
Check "the file says whose it is" ($info.ProductName -eq "EveBrain" -and $info.CompanyName -eq "Ngô Thành Trung" -and $info.Comments -match "info@eveone.vn, https://eveone.vn")

"== The small setup that fetches the whole one"
$web = "$Out\Tải về\EveBrain-Setup-Web.exe"
New-Item -ItemType Directory -Force "$Out\Tải về" | Out-Null
Copy-Item $one "$Out\phuc-vu.exe"
& "$PSScriptRoot/../bo-cai-web.ps1" -Setup $one -Url "http://127.0.0.1:9444/EveBrain-Setup.exe" -Version "0.1.33" -Out $web 2>&1 | Select-Object -Last 1
$there = Join-Path ([IO.Path]::GetTempPath()) "EveBrain-0.1.33"
# What a website may have put into Downloads before. Taken for Windows' own, the program would not start.
foreach ($name in "winhttp.dll", "bcrypt.dll", "bcryptprimitives.dll", "comctl32.dll", "advapi32.dll") { Set-Content "$Out\Tải về\$name" "x" }
$dead = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 9444); $dead.Start() # answers never
$small = Start-Process $web -PassThru
Check "its window is there, files next to it do not count" ($null -ne ($window = Find-Window $small))
Check "a second one does not touch the first: 5" ((Run-Setup $web "/S") -eq 5)
[U.W]::PostMessage($window.Current.NativeWindowHandle, 0x10, 0, 0) | Out-Null
Check "cancelled at once, also while the network hangs: 1" ($small.WaitForExit(4000) -and $small.ExitCode -eq 1 -and -not (Test-Path $there))
$dead.Stop()
$small = Start-Process $web "/CLAUDE=0" -PassThru # nobody answers yet
Check "only /S hides it" ($null -ne ($window = Find-Window $small))
$server = Start-Process python "`"$PSScriptRoot/may_chu_cham.py`" `"$Out\phuc-vu.exe`" 9444" -PassThru -WindowStyle Hidden -RedirectStandardOutput "$Out\cham.txt"
Start-Sleep 7
Save-Window (Find-Window $small) "bo-cai-web-1-tai"
$inner = Wait-For { Get-Process "EveBrain-Setup" -ErrorAction SilentlyContinue | Where-Object Path -like "*\EveBrain-0.1.33\*" } 60 # $there may be in the short spelling
Check "the whole setup opens by itself" ($null -ne $inner)
"  $((Get-Content "$Out\cham.txt") -join ", ")"
Check "a cut download went on" ("$(Get-Content "$Out\cham.txt")" -match "asked from [1-9]")
if ($inner) {
    Save-Window (Find-Window $inner) "bo-cai-web-2-mo"
    Check "the folder is closed" (Test-Closed $there)
    Check "it cannot be changed meanwhile" (-not (& { try { [IO.File]::OpenWrite("$there\EveBrain-Setup.exe").Close(); $true } catch { $false } }))
    Stop-Process $inner -Force
}
Check "the small one ends with it" ($small.WaitForExit(10000))
Check "and leaves nothing behind" (-not (Test-Path $there))
Check "words are handed on, and the answer comes back: 4" ((Run-Setup $web "/S") -eq 4)
$bytes = [IO.File]::ReadAllBytes("$Out\phuc-vu.exe"); $bytes[$bytes.Length - 1] = $bytes[$bytes.Length - 1] -bxor 1; [IO.File]::WriteAllBytes("$Out\phuc-vu.exe", $bytes)
$small = Start-Process $web -PassThru
$window = Wait-For { $w = Find-Window $small; if ($w -and (Find-Part $w "Chưa tải được EveBrain*")) { $w } } 40
Check "another file is refused with words" ($null -ne $window)
if (-not $window) {
    "  ended: $($small.HasExited) $($small.ExitCode), $((Get-Content "$Out\cham.txt") -join ", ")"
    if ($window = Find-Window $small) { $window.FindAll("Descendants", [Windows.Automation.Condition]::TrueCondition) | ForEach-Object { "  [$($_.Current.Name)] $($_.Current.IsOffscreen)" } }
}
if ($window) { Save-Window $window "bo-cai-web-3-loi"; [U.W]::PostMessage($window.Current.NativeWindowHandle, 0x10, 0, 0) | Out-Null }
Check "closed: failed, nothing ran" ($small.WaitForExit(10000) -and $small.ExitCode -eq 2 -and -not (Test-Path "$there\EveBrain-Setup.exe"))
Stop-Process $server -Force

"== Refused without a window"
Check "terms not accepted: 4" ((Run-Setup $one "/S") -eq 4)
New-Item -ItemType Directory -Force "C:\Thu\co-san" | Out-Null; Set-Content "C:\Thu\co-san\cua-nguoi-khac.txt" "x"
Check "a folder with other files: 2" ((Run-Setup $one "/S /ACCEPT /D=C:\Thu\co-san") -eq 2)
Check "data in the program: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\a\EveBrain\data /D=C:\Thu\a\EveBrain") -eq 2)
Check "data through ..: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\a\x\..\evebrain\data /D=C:\Thu\a\EveBrain") -eq 2)
Check "a network folder: 2" ((Run-Setup $one "/S /ACCEPT /DATA=\\localhost\c$\Thu\b /D=C:\Thu\a\EveBrain") -eq 2)
New-Item -ItemType Directory -Force "C:\Chung" | Out-Null # everybody may rename it
Check "a folder others may take away: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\b /D=C:\Chung\EveBrain") -eq 2)
Check "the same for the data: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Chung\EveBrain /D=C:\Thu\a\EveBrain") -eq 2)
New-Item -ItemType Directory -Force "C:\Thu\la" | Out-Null; icacls "C:\Thu\la" /setowner "*S-1-5-32-545" | Out-Null
Check "an empty folder of another account: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\la /D=C:\Thu\a\EveBrain") -eq 2)
$disk = [IO.Path]::GetFullPath("$Out\nho.vhdx")
"create vdisk file=`"$disk`" maximum=1400 type=expandable`nselect vdisk file=`"$disk`"`nattach vdisk`ncreate partition primary`nformat fs=ntfs quick`nassign letter=V" | Set-Content "$Out\dia.txt"
diskpart /s "$Out\dia.txt" | Where-Object { $_ } | ForEach-Object { "  $_" }
Check "a disk without room for the data: 6" ((Run-Setup $one "/S /ACCEPT /DATA=V:\EveBrain /D=C:\Thu\a\EveBrain") -eq 6)
Check "a disk without room: 6" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\b /D=V:\EveBrain") -eq 6)
Check "a disk that is not there: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\b /D=Q:\EveBrain") -eq 2)
Check "the same for the data: 2" ((Run-Setup $one "/S /ACCEPT /DATA=Q:\EveBrain /D=C:\Thu\a\EveBrain") -eq 2)
New-Item -ItemType Directory -Force "C:\Thu\san\EveBrain\app" | Out-Null; Copy-Item "$Out\gia-0.1.33\EveBrain.exe" "C:\Thu\san\EveBrain\app"
Check "a folder with somebody's EveBrain.exe: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\b /D=C:\Thu\san\EveBrain") -eq 2)
Set-Content "C:\Thu\san\EveBrain\.evebrain" ""; icacls "C:\Thu\san\EveBrain\app\EveBrain.exe" /setowner "*S-1-5-32-545" | Out-Null
Check "the same with our mark, but of another account: 2" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\b /D=C:\Thu\san\EveBrain") -eq 2)
Check "that program did not run" (-not (Test-Path $log))
Check "nothing was written" (-not (Test-Path "C:\Thu\a") -and -not (Read-Key "Software\EveBrain" "Program") -and (Test-Path "C:\Thu\co-san\cua-nguoi-khac.txt"))

"== The pages"
$program, $data = "C:\Thu\Phần mềm\EveBrain", "C:\Thu\Dữ liệu\EveBrain"
$setup = Start-Process $one -PassThru
$window = Find-Window $setup
Save-Window $window "bo-cai-1-vi"
Check "Vietnamese comes first" ($null -ne (Find-Part $window "Tôi đã đọc và đồng ý*"))
Check "no tick, no way on" (-not (Find-Part $window "Tiếp tục").Current.IsEnabled)
$terms = (Get-Fields $window | Select-Object -First 1)
$text = Read-Field $terms
$whole = [IO.File]::ReadAllText("$PSScriptRoot/../bo-cai/dieu-khoan.vi.txt").Replace("`r", "").Replace("`n", "`r`n")
Check "all the terms are there ($($text.Length) letters)" ($text -ceq $whole)
Press $window "English"
Save-Window $window "bo-cai-1-en"
Check "English at once" ($null -ne (Find-Part $window "I have read and agree*") -and $null -ne (Find-Part $window "Next"))
Press $window "Tiếng Việt"
Press $window "Tôi đã đọc và đồng ý*"
Check "ticked: on" ((Find-Part $window "Tiếp tục").Current.IsEnabled)
Press $window "Tôi đã đọc và đồng ý*"
Check "tick taken back: no way on" (-not (Find-Part $window "Tiếp tục").Current.IsEnabled)
Press $window "Tôi đã đọc và đồng ý*"
Press $window "Tiếp tục"
Save-Window $window "bo-cai-2-vi"
$fields = @(Get-Fields $window)
"  offered: $($fields | ForEach-Object { Read-Field $_ })"
Press $window "English"
Save-Window $window "bo-cai-2-en"
Press $window "Tiếng Việt"
Write-Field $fields[0] $program
Write-Field $fields[1] "$program\data"
Press $window "Cài đặt"
$message = Wait-For { Find-Part $window "Thư mục dữ liệu và thư mục phần mềm không được*" } 5
Check "a data folder inside the program is refused with words" ($null -ne $message)
if ($message) { Save-Window $window "bo-cai-2-tu-choi"; Press $window "OK" }
Write-Field $fields[0] "C:\"
Press $window "Cài đặt"
Check "a whole disk is refused" ($null -ne (Wait-For { Find-Part $window "OK" } 5))
Press $window "OK"
Write-Field $fields[0] "C:\Chung\EveBrain"
Write-Field $fields[1] $data
Press $window "Cài đặt"
$message = Wait-For { Find-Part $window "Tài khoản Windows khác trên máy này*" } 5
Check "a place others may take away is asked about" ($null -ne $message)
if ($message) { Save-Window $window "bo-cai-2-hoi"; Press $window "*No*" }
Write-Field $fields[0] $program
Press $window "Cài đặt"
$done = Wait-For { Find-Part $window "Mở EveBrain ngay" } 60
Check "installed" ($null -ne $done)
Save-Window $window "bo-cai-4-vi"
Press $window "Hoàn tất"
Check "the setup ends" ($setup.WaitForExit(10000) -and $setup.ExitCode -eq 0)
Check "the program runs from its folder" ($null -ne (Wait-For { Get-Process EveBrain -ErrorAction SilentlyContinue | Where-Object Path -eq "$program\app\EveBrain.exe" } 10))
Check "both folders are written down" ((Read-Key "Software\EveBrain" "Program") -eq $program -and (Read-Key "Software\EveBrain" "Data") -eq $data)
$agreed = Read-Key "Software\EveBrain" "TermsAgreed"
Check "when the terms were agreed to: $agreed" ([Math]::Abs(([DateTimeOffset]::UtcNow - [DateTimeOffset]$agreed).TotalSeconds) -lt 60)
$entry = Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EveBrain"
"  Installed apps: $($entry.DisplayName) | $($entry.DisplayVersion) | $($entry.Publisher) | $($entry.Contact) | $($entry.URLInfoAbout) | $($entry.EstimatedSize) KB"
Check "a name with accents was unpacked" (Test-Path "$program\app\python\Lib\thư mục có dấu\tệp 0.1.33.txt")
$named = foreach ($place in "Programs", "Desktop") { (New-Object -ComObject Shell.Application).NameSpace([Environment]::GetFolderPath($place)).ParseName("EveBrain.lnk").ExtendedProperty("System.AppUserModel.ID") }
Check "the shortcuts carry the name Windows pins by" ("$named" -eq "EveOne.EveBrain EveOne.EveBrain")
Check "shortcuts" ((Test-Path "$([Environment]::GetFolderPath('Programs'))\EveBrain.lnk") -and (Test-Path "$([Environment]::GetFolderPath('Desktop'))\EveBrain.lnk"))
"  who may change the program:"; icacls $program | Select-Object -SkipLast 2
Check "nobody else may" (Test-Closed $program)
Check "nor open the data" (Test-Closed $data)

"== An update while the program runs"
New-Item -ItemType Directory -Force "$data\data" | Out-Null; Set-Content "$data\data\core.db" "du lieu"
New-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -ErrorAction SilentlyContinue | Out-Null
Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" EveBrain '"cũ" --tray'
# Somebody put links where the setup unpacks and puts the old program away.
New-Item -ItemType Directory -Force "C:\Thu\quy" | Out-Null; Set-Content "C:\Thu\quy\giu-lai.txt" "x"
foreach ($link in "$program\moi", "$program\cu") { New-Item -ItemType Junction $link -Target "C:\Thu\quy" | Out-Null }
$clock = [Diagnostics.Stopwatch]::StartNew()
Check "code 0" ((Run-Setup $two "/S /UPDATE /TRAY") -eq 0)
"  {0:N1} s" -f $clock.Elapsed.TotalSeconds
Check "the new version started in the tray" ($null -ne (Wait-For { (Get-Content $log -Tail 1) -eq "0.1.34 --tray" } 10))
Check "what the links led to is still there" (Test-Path "C:\Thu\quy\giu-lai.txt")
Check "files of the old version are gone" (-not (Test-Path "$program\app\python\Lib\thư mục có dấu\tệp 0.1.33.txt"))
Check "nothing is left beside it" ((Test-Alone $program))
Check "the data is untouched" ((Get-Content "$data\data\core.db") -eq "du lieu" -and (Read-Key "Software\EveBrain" "Data") -eq $data)
Check "it still starts with Windows" ((Read-Key "Software\Microsoft\Windows\CurrentVersion\Run" "EveBrain") -eq "`"$program\app\EveBrain.exe`" --tray")
Check "agreed to once: the time stays" ((Read-Key "Software\EveBrain" "TermsAgreed") -eq $agreed)
Check "one entry in Installed apps" ((Read-Key "Software\Microsoft\Windows\CurrentVersion\Uninstall\EveBrain" "DisplayVersion") -eq "0.1.34")

"== An update that cannot be done: one file stays open"
$held = [IO.File]::Open("$program\app\icon.png", "Open", "Read", "None")
Check "code 5" ((Run-Setup $one "/S /UPDATE") -eq 5)
$held.Close()
Check "the old one runs again, with its window as before" ($null -ne (Wait-For { (Get-Content $log -Tail 1) -eq "0.1.34" -and (Get-Process EveBrain -ErrorAction SilentlyContinue) } 10))
Check "it can say why" ((Read-Key "Software\EveBrain" "UpdateCode") -eq "5")
Check "it is whole, with nothing beside it" ((Get-Content "$program\app\ban.txt") -eq "0.1.34" -and (Test-Alone $program))

"== Cut short between the two renames"
Start-Process "$program\app\EveBrain.exe" "--quit" -Wait; Start-Sleep 3
Rename-Item "$program\app" "cu"
Check "code 0" ((Run-Setup $two "/S /UPDATE /TRAY") -eq 0)
Check "the program is back" (Test-Path "$program\app\EveBrain.exe")
Check "nothing is left beside it" ((Test-Alone $program))

"== New terms are shown before an update"
Check "at night nobody is asked: 4" ((Run-Setup $three "/S /UPDATE /TRAY /NIGHT") -eq 4)
Check "the program goes on" ((Get-Content "$program\app\ban.txt") -eq "0.1.34")
$setup = Start-Process $three "/S /UPDATE" -PassThru
$window = Find-Window $setup
Check "the terms come up, not agreed yet" ($null -ne $window -and -not (Find-Part $window "Cập nhật").Current.IsEnabled)
Save-Window $window "bo-cai-dieu-khoan-moi"
Press $window "Tôi đã đọc và đồng ý*"
Press $window "Cập nhật"
Check "then it goes on by itself" ($setup.WaitForExit(60000) -and (Read-Key "Software\EveBrain" "Terms") -eq 2)

"== A second setup by hand keeps the data where it is"
$setup = Start-Process $two -PassThru
$window = Find-Window $setup
Press $window "Tôi đã đọc và đồng ý*"
Press $window "Tiếp tục"
Save-Window $window "bo-cai-2-da-co"
$fields = @(Get-Fields $window)
Check "the data folder is fixed" (-not $fields[1].Current.IsEnabled)
Press $window "Huỷ"
Check "cancelled: 1" ($setup.WaitForExit(10000) -and $setup.ExitCode -eq 1)

"== Removal"
$setup = Start-Process "$program\app\Uninstall.exe" -PassThru
$setup.WaitForExit(10000) | Out-Null
$remover = Wait-For { Get-Process | Where-Object { $_.Name -like "Un*" -and $_.MainWindowHandle -ne 0 } | Select-Object -First 1 } 15
$window = Find-Window $remover
Save-Window $window "go-1"
Press $window "Gỡ"
Check "removed" ($null -ne (Wait-For { Find-Part $window "Đã gỡ EveBrain" } 60))
Save-Window $window "go-2"
Press $window "Hoàn tất"
Check "the program is gone" (-not (Test-Path $program))
Check "the data is still there" ((Get-Content "$data\data\core.db") -eq "du lieu")
Check "nothing is left in Windows" (-not (Test-Path "HKCU:\Software\Classes\evebrain") -and -not (Test-Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\EveBrain") -and -not (Read-Key "Software\Microsoft\Windows\CurrentVersion\Run" "EveBrain") -and -not (Test-Path "$([Environment]::GetFolderPath('Programs'))\EveBrain.lnk") -and -not (Test-Path "$([Environment]::GetFolderPath('Desktop'))\EveBrain.lnk"))
Check "no program runs" (-not (Get-Process EveBrain -ErrorAction SilentlyContinue))

"== Eve never got as far as a database"
New-Item -ItemType Directory -Force "C:\Thu\dở\logs" | Out-Null; Set-Content "C:\Thu\dở\.rieng" ""
Check "its folder is taken again" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\dở /D=$program") -eq 0)
Start-Process "$program\app\Uninstall.exe" "/S" -Wait
Check "removed" ($null -ne (Wait-For { -not (Test-Path $program) } 40))

"== The data folder was moved by hand"
Move-Item $data "C:\Thu\chỗ mới"
icacls "C:\Thu\chỗ mới" /grant "*S-1-5-11:(OI)(CI)M" | Out-Null; icacls "C:\Thu\chỗ mới\data\core.db" /grant "*S-1-5-11:F" | Out-Null
Check "code 0" ((Run-Setup $one "/S /ACCEPT /DATA=C:\Thu\chỗ mới /D=$program") -eq 0)
Check "the setup takes the folder with the data" ((Read-Key "Software\EveBrain" "Data") -eq "C:\Thu\chỗ mới")
Check "and closes it again" ((Test-Closed "C:\Thu\chỗ mới") -and (Test-Closed "C:\Thu\chỗ mới\data\core.db"))
"== Claude Code is always wanted but for /CLAUDE=0, and what was fetched is kept"
New-Item -ItemType Directory "$program\claude-code\1.2.3" -Force | Out-Null; Set-Content "$program\claude-code\1.2.3\claude.exe" "x"
Check "an update leaves it alone" ((Run-Setup $two "/S /UPDATE") -eq 0 -and (Test-Path "$program\claude-code\1.2.3\claude.exe"))
Check "without it" ((Run-Setup $one "/S /ACCEPT /CLAUDE=0") -eq 0 -and -not (Test-Path "$program\claude-code"))
Check "an update does not bring it back" ((Run-Setup $two "/S /UPDATE") -eq 0 -and -not (Test-Path "$program\claude-code"))
Get-Process EveBrain -ErrorAction SilentlyContinue | Stop-Process -Force; Start-Sleep 1
Check "with it again" ((Run-Setup $one "/S /ACCEPT") -eq 0 -and (Test-Path "$program\claude-code"))
New-Item -ItemType Directory "$program\claude-code\1.2.3" -Force | Out-Null; Set-Content "$program\claude-code\1.2.3\claude.exe" "x"
"== The program moves to another folder"
Check "code 0" ((Run-Setup $two "/S /ACCEPT /D=C:\Thu\Nơi khác\EveBrain") -eq 0)
Check "Claude Code came along" (Test-Path "C:\Thu\Nơi khác\EveBrain\claude-code\1.2.3\claude.exe")
Check "it is there and nowhere else" ((Test-Alone "C:\Thu\Nơi khác\EveBrain") -and -not (Test-Path $program))
Check "and back" ((Run-Setup $one "/S /ACCEPT /D=$program") -eq 0 -and (Test-Alone $program) -and -not (Test-Path "C:\Thu\Nơi khác\EveBrain"))
"== A virus scanner took EveBrain.exe"
Remove-Item "$program\app\EveBrain.exe"
Check "the same folder is taken again" ((Run-Setup $one "/S /ACCEPT") -eq 0 -and (Test-Path "$program\app\EveBrain.exe") -and (Test-Alone $program))
Check "not a folder inside the program" ((Run-Setup $one "/S /ACCEPT /D=$program\app\EveBrain") -eq 2)
Remove-Item "$program\app\EveBrain.exe"
Start-Process "$program\app\Uninstall.exe" "/S" -Wait
Check "what is left can be removed" ($null -ne (Wait-For { -not (Test-Path $program) } 40))
Check "and installed again" ((Run-Setup $one "/S /ACCEPT /D=$program") -eq 0)
"== Windows forgot the program"
Remove-ItemProperty "HKCU:\Software\EveBrain" Program
Start-Process "$program\app\EveBrain.exe"; Start-Sleep 2
Check "code 0" ((Run-Setup $two "/S /ACCEPT /D=$program") -eq 0)
Check "it was replaced" ((Get-Content "$program\app\ban.txt") -eq "0.1.34" -and (Test-Alone $program))
Start-Process "$program\app\Uninstall.exe" "/S" -Wait
Check "removed" ($null -ne (Wait-For { -not (Test-Path $program) } 40))
$data = "C:\Thu\chỗ mới"

"== Everything in the usual places, without a window"
Check "code 0" ((Run-Setup $one "/S /ACCEPT") -eq 0)
Check "it finds the data of before" ((Read-Key "Software\EveBrain" "Data") -eq $data)
Check "in the user's own programs" (Test-Path "$env:LOCALAPPDATA\Programs\EveBrain\app\EveBrain.exe")
Start-Process "$env:LOCALAPPDATA\Programs\EveBrain\app\Uninstall.exe" "/S" -Wait
Check "removed again" ($null -ne (Wait-For { -not (Test-Path "$env:LOCALAPPDATA\Programs\EveBrain") } 40))
if ($problems) { "$problems wrong"; exit 1 }
"All right"
