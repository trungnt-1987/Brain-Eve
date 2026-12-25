# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Take WebView2 off one of GitHub's throw-away machines: some Windows 10 never had it.
if (-not $env:GITHUB_ACTIONS) { throw "Only for the throw-away machines of GitHub." }
function Get-WebView2 {
    # Where Microsoft writes its version down: for the whole computer or for one user.
    $name = "Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    foreach ($place in "HKLM:\SOFTWARE\WOW6432Node", "HKCU:\Software") {
        $version = (Get-ItemProperty "$place\$name" -ErrorAction SilentlyContinue).pv
        if ($version -and $version -ne "0.0.0.0") { "$($place.Substring(0, 4)) $version" }
    }
}
function Remove-WebView2 {
    "WebView2 before: $(Get-WebView2)"
    foreach ($setup in Get-ChildItem "${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application\*\Installer\setup.exe") {
        $done = Start-Process $setup.FullName "--uninstall --msedgewebview --system-level --verbose-logging --force-uninstall" -PassThru -Wait
        "  its own uninstaller ended with $($done.ExitCode)"
    }
    "WebView2 now: $(Get-WebView2)"
}
