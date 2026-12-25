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

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "Cần GitHub CLI để kiểm nguồn gốc bộ cài. Cài một lần: winget install --id GitHub.cli, rồi mở lại PowerShell."
}

# What the owner signed is the measure: the commit of their own tag, not what the release page says.
Invoke-Git fetch origin "refs/tags/eve-v${Version}:refs/tags/eve-v${Version}"
Invoke-Git verify-tag "refs/tags/eve-v$Version"
$commit = Invoke-Git rev-parse "refs/tags/eve-v$Version^{commit}"

"Tải bộ cài của bản $Version..."
foreach ($name in "EveBrain-windows.json", "EveBrain-windows.sigstore.json", "EveBrain-Setup-Web.exe", "EveBrain-Setup.exe") {
    Invoke-WebRequest "$release/$name" -OutFile "$folder/$name" -UseBasicParsing
}
# One of GitHub's own machines made these files from that commit with that workflow. Somebody who took over
# the GitHub account can change the files on the release page, but not this.
$workflow = "trungnt-1987/Brain-Eve/.github/workflows/windows-package.yml"
foreach ($name in "EveBrain-Setup.exe", "EveBrain-Setup-Web.exe", "EveBrain-windows.json") {
    & gh attestation verify "$folder/$name" --bundle "$folder/EveBrain-windows.sigstore.json" --repo trungnt-1987/Brain-Eve --signer-workflow $workflow --signer-digest $commit --source-digest $commit --source-ref "refs/tags/eve-v$Version" --deny-self-hosted-runners
    if ($LASTEXITCODE) { throw "$name không phải do GitHub tạo từ đúng mã nguồn đã ký. Không ký, không mở tệp này." }
}
$about = [IO.File]::ReadAllText("$folder/EveBrain-windows.json") | ConvertFrom-Json
$sum = (Get-FileHash "$folder/EveBrain-Setup.exe").Hash.ToLower()
if ($about.version -ne $Version -or $about.sha256 -ne $sum -or $about.size -ne (Get-Item "$folder/EveBrain-Setup.exe").Length) {
    throw "Bộ cài khác với nội dung mô tả. Không ký."
}

"`nBản $Version, $([math]::Round($about.size / 1MB)) MB, tạo từ commit $commit"
"SHA-256 $sum"
"Bộ cài nằm ở $folder\EveBrain-Setup.exe. Cài thử tệp này trước khi ký, tốt nhất trong Windows Sandbox hoặc máy ảo."
if ((Read-Host "Đã cài thử và chạy tốt? Gõ $Version để ký") -ne $Version) { "Chưa ký."; return }

# The text is signed byte for byte: git may not tidy it up.
Invoke-Git tag -s --cleanup=verbatim -F "$folder/EveBrain-windows.json" "windows-v$Version" $commit
Invoke-Git verify-tag "refs/tags/windows-v$Version"
Invoke-Git push origin "refs/tags/windows-v$Version"
"Xong. Vài phút nữa Eve trên Windows sẽ thấy bản $Version."
