# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Make the setup file of EveBrain out of the unpacked program (bo-cai/bo-cai.nsi).
param(
    [Parameter(Mandatory)][string]$App,
    [Parameter(Mandatory)][string]$Out,
    [Parameter(Mandatory)][string]$Version,
    [int]$Terms = 0,
    [switch]$Quick # a trial: packed in a fraction of the time, but larger
)
$ErrorActionPreference = "Stop"
$App = (Resolve-Path $App).Path
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
$work = Join-Path ([IO.Path]::GetTempPath()) "eve-bo-cai"
New-Item -ItemType Directory -Force $work, (Split-Path $Out) | Out-Null

# NSIS 3.12, zlib licence. The sum is that of the file on its makers' own page, whose SHA-1 and
# MD5 it matches. To raise the version, download the zip and compare it with that page again.
$sum = "56581f90db321581c5381193d796fffcf2d24b2f8fed2160a6c6a3baa67f2c4f"
$zip = Join-Path $work "nsis-3.12.zip"
if (-not (Test-Path $zip) -or (Get-FileHash $zip).Hash -ne $sum) {
    Invoke-WebRequest "https://downloads.sourceforge.net/project/nsis/NSIS%203/3.12/nsis-3.12.zip" -OutFile $zip -UserAgent "curl/8" -MaximumRetryCount 3 -RetryIntervalSec 10
    if ((Get-FileHash $zip).Hash -ne $sum) { throw "NSIS: checksum mismatch" }
    Expand-Archive $zip $work -Force
}

# The small program that looks after folders. It needs no other file of Windows (crt-static).
$cargo = @("build", "--release", "--locked", "--manifest-path", "$PSScriptRoot/thu-muc/Cargo.toml", "--config", 'target.x86_64-pc-windows-msvc.rustflags=["-C","target-feature=+crt-static"]')
cargo @cargo
if ($LASTEXITCODE) { throw "thu-muc.exe was not built" }
$folders = (Resolve-Path "$PSScriptRoot/thu-muc/target/release/thu-muc.exe").Path

# The text box of the setup wants UTF-16 and Windows line ends.
foreach ($name in "dieu-khoan.vi.txt", "dieu-khoan.en.txt") {
    $text = [IO.File]::ReadAllText("$PSScriptRoot/bo-cai/$name").Replace("`r", "").Replace("`n", "`r`n")
    [IO.File]::WriteAllText("$work/$name", $text, [Text.Encoding]::Unicode)
    [IO.File]::WriteAllText("$App/$name", $text, [Text.UTF8Encoding]::new($true))
}
$files = Get-ChildItem $App -Recurse -Force
$longest = ($files | ForEach-Object { $_.FullName.Length - $App.Length - 1 } | Measure-Object -Maximum).Maximum
$bytes = ($files | Where-Object { -not $_.PSIsContainer } | Measure-Object Length -Sum).Sum
# C:\Users\<20 letters>\AppData\Local\Programs\EveBrain\moi\ leaves this much of Windows' 260.
if ($longest -gt 190) { throw "a path of $longest letters inside the program is too long" }

$options = @("/V2", "/WX", "/INPUTCHARSET", "UTF8", "/DAPP=$App", "/DTEXTS=$work", "/DFOLDERS=$folders", "/DOUT=$Out", "/DVERSION=$Version", "/DLONGEST=$longest", "/DNEED_MB=$([Math]::Ceiling($bytes / 1MB))")
if ($Quick) { $options += "/DQUICK" }
if ($Terms) { $options += "/DTERMS=$Terms" }
& "$work/nsis-3.12/makensis.exe" @options "$PSScriptRoot/bo-cai/bo-cai.nsi"
if ($LASTEXITCODE) { throw "makensis failed" }
"{0}: {1:N0} MB, installed {2:N0} MB, longest path {3}" -f (Split-Path $Out -Leaf), ((Get-Item $Out).Length / 1MB), ($bytes / 1MB), $longest
