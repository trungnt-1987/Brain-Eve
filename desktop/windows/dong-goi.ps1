# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Build the setup of Eve for Windows (ADR 0029) and the text that describes it for the self-update.
# Needs: EveBrain.exe built, web/dist built, uv, npm, cargo and Python.
param(
    [Parameter(Mandatory)][string]$Out,
    [switch]$Quick # a trial: see bo-cai.ps1
)
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$repo = (Resolve-Path "$PSScriptRoot/../..").Path
$app = Join-Path $Out "app"
New-Item -ItemType Directory -Force $app | Out-Null
$Version = [regex]::Match((Get-Content "$repo/server/eve/__init__.py" -Raw), '(?m)^__version__ = "([0-9.]+)"').Groups[1].Value

# Python itself, then Eve and its packages, all in one folder that never changes afterwards.
uv python install 3.12.16 --install-dir "$Out/py" --no-bin
$python = Get-ChildItem "$Out/py" -Directory -Filter "cpython-3.12*" | Where-Object { -not $_.LinkType } | Select-Object -First 1
Copy-Item $python.FullName "$app/python" -Recurse
Remove-Item "$app/python/Lib/EXTERNALLY-MANAGED" -ErrorAction SilentlyContinue
# uv carries the checksum of that Python; the lock files carry those of every package.
uv pip install --python "$app/python/python.exe" --break-system-packages --only-binary :all: --require-hashes -r "$PSScriptRoot/python-requirements.txt"
uv pip install --python "$app/python/python.exe" --break-system-packages --no-deps --build-constraints "$PSScriptRoot/python-build.txt" "$repo/server"
uv pip check --python "$app/python/python.exe"
Remove-Item "$app/python/Lib/test", "$app/python/Lib/idlelib", "$app/python/tcl", "$app/python/include", "$app/python/libs" -Recurse -ErrorAction SilentlyContinue
& "$app/python/python.exe" -m compileall -q "$app/python/Lib" --invalidation-mode unchecked-hash

# Git, Node, rclone, cloudflared, Codex, Piper, Zalo personal and the licenses: pinned and checked.
# Claude Code goes out again: Eve fetches it from its maker.
python -X utf8 "$PSScriptRoot/thanh-phan.py" $app

Copy-Item "$repo/web/dist" "$app/web" -Recurse
Copy-Item "$PSScriptRoot/vo/target/release/EveBrain.exe" $app
Copy-Item "$repo/LICENSE", "$repo/THIRD_PARTY_NOTICES.md" $app

Copy-Item "$PSScriptRoot/vo/icons/icon.png" $app # for the notices of Windows

$setup = Join-Path $Out "EveBrain-Setup.exe"
& "$PSScriptRoot/bo-cai.ps1" -App $app -Out $setup -Version $Version -Quick:$Quick
$installed = (Get-ChildItem $app -Recurse -File -Force | Measure-Object Length -Sum).Sum
python -X utf8 "$PSScriptRoot/ban-moi.py" $setup $Version $installed "$Out/EveBrain-windows.json"
"SHA-256 $((Get-FileHash $setup).Hash.ToLower())"
