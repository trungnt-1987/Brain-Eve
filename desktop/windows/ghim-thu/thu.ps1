# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Trial only: the real Eve on a real Windows 11 asks for its place on the taskbar.
$v = Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion"; "$($v.DisplayVersion) $($v.CurrentBuild).$($v.UBR)"
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type -Name M -Namespace U -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y); [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint x, uint y, uint d, IntPtr e);'
function Shot($name) {
    $b = [Windows.Forms.SystemInformation]::VirtualScreen; $p = [Drawing.Bitmap]::new($b.Width, $b.Height)
    [Drawing.Graphics]::FromImage($p).CopyFromScreen(0, 0, 0, 0, $p.Size)
    $m = [IO.MemoryStream]::new(); $p.Save($m, [Drawing.Imaging.ImageFormat]::Png); "PICTURE $name $([Convert]::ToBase64String($m.ToArray()))"
}
function Pins { "pins: $((Get-ChildItem "$env:APPDATA\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar" -Filter *.lnk -ErrorAction SilentlyContinue).Name -join ', ')" }
New-Item "HKLM:\SOFTWARE\Policies\Microsoft\Windows\OOBE" -Force | Out-Null
Set-ItemProperty "HKLM:\SOFTWARE\Policies\Microsoft\Windows\OOBE" DisablePrivacyExperience 1
$policy = "HKLM:\Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
New-Item $policy -Force | Out-Null; Set-ItemProperty $policy -Name "EveBrain.exe" -Value "--remote-debugging-port=9222"
Get-Process WWAHost, UserOOBEBroker, CloudExperienceHostBroker -ErrorAction SilentlyContinue | Stop-Process -Force
Get-Process explorer -ErrorAction SilentlyContinue | Stop-Process -Force; Start-Sleep 12
if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer; Start-Sleep 10 }

# The setup refuses ARM, so its files are taken out of it.
$out = "$env:RUNNER_TEMP\ra"
7z x "$env:RUNNER_TEMP\goi\EveBrain-Setup.exe" "-o$out" -y | Select-Object -Last 3
$exe = (Get-ChildItem $out -Recurse -Filter EveBrain.exe | Select-Object -First 1).FullName
$tool = (Get-ChildItem $out -Recurse -Filter thu-muc.exe | Select-Object -First 1).FullName
"$exe | $tool"
$lnk = "$([Environment]::GetFolderPath('Programs'))\EveBrain.lnk"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk); $s.TargetPath = $exe; $s.WorkingDirectory = Split-Path $exe; $s.Save()
& $tool mark $lnk; "mark: $LASTEXITCODE"; Start-Sleep 8
Pins
Push-Location $env:RUNNER_TEMP
npm install --no-audit --no-fund --silent playwright-core@1.65.1
Start-Process $exe
foreach ($i in 1..90) { Start-Sleep 2; if (Test-NetConnection 127.0.0.1 -Port 9222 -InformationLevel Quiet -WarningAction SilentlyContinue) { break } }
Start-Sleep 25; Shot "mo"
@'
import { chromium } from 'playwright-core';
const b = await chromium.connectOverCDP('http://127.0.0.1:9222', { noDefaults: true });
const p = b.contexts()[0].pages()[0];
p.setDefaultTimeout(60000);
await p.locator('.dk-form input').first().fill('Lan');
await p.locator('.dk-actions button').last().click();
await p.getByRole('button', { name: /Để sau|Later/ }).click();
await p.getByRole('switch').first().waitFor();
const at = await p.getByRole('button', { name: /Bắt đầu dùng Eve|Start using Eve/ }).evaluate((b) => {
  const r = b.getBoundingClientRect();
  return [screenX + r.x + r.width / 2, screenY + r.y + r.height / 2].map((n) => Math.round(n * devicePixelRatio));
});
console.log(at.join(' '));
process.exit(0);
'@ | Set-Content thu.mjs -Encoding utf8
# As a person does it: no Start menu over it, Eve in front, a press of the mouse.
[Windows.Forms.SendKeys]::SendWait("{ESC}"); Start-Sleep 1
$at = (node thu.mjs | Select-Object -Last 1) -split " "; "button: $at"
Start-Process $exe; Start-Sleep 4; Shot "truoc"
[U.M]::SetCursorPos($at[0], $at[1]); [U.M]::mouse_event(2, 0, 0, 0, 0); [U.M]::mouse_event(4, 0, 0, 0, 0)
Start-Sleep 8; Shot "hoi"
$name = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty, "Yes")
$yes = [Windows.Automation.AutomationElement]::RootElement.FindFirst("Descendants", $name)
"yes: $($yes.Current.BoundingRectangle)"
if ($yes) {
    $r = $yes.Current.BoundingRectangle
    [U.M]::SetCursorPos([int]($r.X + $r.Width / 2), [int]($r.Y + $r.Height / 2)); [U.M]::mouse_event(2, 0, 0, 0, 0); [U.M]::mouse_event(4, 0, 0, 0, 0)
}
Start-Sleep 6; Shot "ghim"; Pins
& $exe --quit; Start-Sleep 8; Shot "tat"
& $tool unpin $lnk; "unpin: $LASTEXITCODE"; Start-Sleep 5; Shot "bo"; Pins
