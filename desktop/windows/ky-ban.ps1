# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# On the owner's computer only: sign the setup of a version so that Eve for Windows offers it as an
# update (docs/ops/ky-ban-windows.md). Run it in the clone that signs the eve-vX.Y.Z tags.
param([Parameter(Mandatory)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue" # the bar makes downloads of Windows PowerShell slow
$release = "https://github.com/trungnt-1987/Brain-Eve/releases/download/eve-v$Version"
$folder = Join-Path ([IO.Path]::GetTempPath()) "eve-ky-$Version"
New-Item -ItemType Directory -Force $folder | Out-Null
function Invoke-Git { & git @args; if ($LASTEXITCODE) { throw "git $($args[0]): lỗi" } }

"Tải bộ cài của bản $Version..."
Invoke-WebRequest "$release/EveBrain-windows.json" -OutFile "$folder/ban.json" -UseBasicParsing
Invoke-WebRequest "$release/EveBrain-Setup.exe" -OutFile "$folder/EveBrain-Setup.exe" -UseBasicParsing
$about = [IO.File]::ReadAllText("$folder/ban.json") | ConvertFrom-Json
$sum = (Get-FileHash "$folder/EveBrain-Setup.exe").Hash.ToLower()
if ($about.version -ne $Version -or $about.sha256 -ne $sum -or $about.size -ne (Get-Item "$folder/EveBrain-Setup.exe").Length) {
    throw "Bộ cài khác với nội dung mô tả. Không ký."
}
Invoke-Git fetch origin "refs/tags/eve-v${Version}:refs/tags/eve-v${Version}"
Invoke-Git verify-tag "eve-v$Version"

"`nBản $Version, $([math]::Round($about.size / 1MB)) MB"
"SHA-256 $sum"
"Bộ cài nằm ở $folder\EveBrain-Setup.exe. Cài thử tệp này trước khi ký."
if ((Read-Host "Đã cài thử và chạy tốt? Gõ $Version để ký") -ne $Version) { "Chưa ký."; return }

# The text is signed byte for byte: git may not tidy it up.
Invoke-Git tag -s --cleanup=verbatim -F "$folder/ban.json" "windows-v$Version" "eve-v$Version^{commit}"
Invoke-Git verify-tag "windows-v$Version"
Invoke-Git push origin "windows-v$Version"
"Xong. Vài phút nữa Eve trên Windows sẽ thấy bản $Version."
