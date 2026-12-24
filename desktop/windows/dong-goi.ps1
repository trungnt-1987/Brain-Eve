# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Build the MSIX package of Eve for Windows (ADR 0027). Needs: EveBrain.exe built, web/dist built,
# uv, npm, cargo, Python and the Windows SDK. The Store signs the real package; -SelfSign signs a
# copy for trying out with a throw-away certificate.
param(
    [Parameter(Mandatory)][string]$Out,
    [string]$Version = "0.0.1.0",
    [switch]$SelfSign
)
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$repo = (Resolve-Path "$PSScriptRoot/../..").Path
$app = Join-Path $Out "app"
New-Item -ItemType Directory -Force $app, "$app/Assets" | Out-Null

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
python -X utf8 "$PSScriptRoot/thanh-phan.py" $app

Copy-Item "$repo/web/dist" "$app/web" -Recurse
Copy-Item "$PSScriptRoot/vo/target/release/EveBrain.exe" $app
Copy-Item "$repo/LICENSE", "$repo/THIRD_PARTY_NOTICES.md" $app

Add-Type -AssemblyName System.Drawing
$source = [System.Drawing.Image]::FromFile("$repo/web/public/app-icons/icon-512.png")
foreach ($size in 44, 50, 150) {
    $picture = [System.Drawing.Bitmap]::new($source, $size, $size)
    $picture.Save("$app/Assets/Logo$size.png", [System.Drawing.Imaging.ImageFormat]::Png)
    $picture.Dispose()
}
$source.Dispose()
(Get-Content "$PSScriptRoot/AppxManifest.xml" -Raw).Replace("0.0.0.0", $Version) | Set-Content "$app/AppxManifest.xml" -Encoding utf8

$kit = Get-ChildItem "${env:ProgramFiles(x86)}/Windows Kits/10/bin/10.*/x64/makeappx.exe" | Sort-Object FullName | Select-Object -Last 1
$package = Join-Path $Out "EveBrain_$Version`_x64.msix"
& $kit.FullName pack /o /d $app /p $package | Select-Object -Last 3
if ($LASTEXITCODE) { throw "makeappx failed" }
if ($SelfSign) {
    $certificate = New-SelfSignedCertificate -Type Custom -Subject "CN=Eve Brain Trial" -KeyUsage DigitalSignature -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddDays(7) -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
    & (Join-Path $kit.DirectoryName "signtool.exe") sign /q /fd SHA256 /sha1 $certificate.Thumbprint $package
    if ($LASTEXITCODE) { throw "signtool failed" }
    Export-Certificate -Cert $certificate -FilePath "$Out/thu.cer" | Out-Null
}
$folder = (Get-ChildItem $app -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
$claude = (Get-ChildItem $app -Recurse -Filter claude.exe | Measure-Object Length -Sum).Sum / 1MB
"{0:N0} MB package, {1:N0} MB installed, of which Claude Code {2:N0} MB" -f ((Get-Item $package).Length / 1MB), $folder, $claude
