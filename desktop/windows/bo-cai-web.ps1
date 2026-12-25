# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Make the small setup (tai-ve): it fetches exactly the setup file given here from $Url.
param(
    [Parameter(Mandatory)][string]$Setup,
    [Parameter(Mandatory)][string]$Url,
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][string]$Out
)
$ErrorActionPreference = "Stop"
$env:EVE_SETUP_VERSION = $Version
$env:EVE_SETUP_URL = $Url
$env:EVE_SETUP_SIZE = (Get-Item $Setup).Length
$env:EVE_SETUP_SHA256 = (Get-FileHash $Setup).Hash.ToLower()
# It needs no other file of Windows (crt-static).
$cargo = @("build", "--release", "--locked", "--manifest-path", "$PSScriptRoot/tai-ve/Cargo.toml", "--config", 'target.x86_64-pc-windows-msvc.rustflags=["-C","target-feature=+crt-static"]')
cargo @cargo
if ($LASTEXITCODE) { throw "the small setup was not built" }
Copy-Item "$PSScriptRoot/tai-ve/target/release/EveBrain-Setup-Web.exe" $Out
"{0}: {1:N1} MB, fetches {2}" -f (Split-Path $Out -Leaf), ((Get-Item $Out).Length / 1MB), $Url
