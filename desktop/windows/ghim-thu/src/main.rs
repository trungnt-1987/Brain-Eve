// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Trial only: what Windows answers when a program asks to be pinned to the taskbar.
use windows::core::{factory, w, IInspectable, Interface, GUID, HRESULT, PCWSTR};
use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, WPARAM};
use windows::Win32::System::WinRT::{RoInitialize, IActivationFactory, RO_INIT_SINGLETHREADED};
use windows::Win32::UI::Input::KeyboardAndMouse::*;
use windows::Win32::UI::WindowsAndMessaging::*;
use windows::Win32::Storage::EnhancedStorage::PKEY_AppUserModel_ID;
use windows::Win32::System::Com::{CoCreateInstance, IPersistFile, CLSCTX_INPROC_SERVER, StructuredStorage::PROPVARIANT};
use windows::Win32::UI::Shell::{IShellLinkW, SetCurrentProcessExplicitAppUserModelID, ShellLink, PropertiesSystem::IPropertyStore};
use windows::core::HSTRING;
use windows::UI::Shell::TaskbarManager;

unsafe extern "system" fn proc(h: HWND, m: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    DefWindowProcW(h, m, w, l)
}
fn pump(ms: u64) {
    let end = std::time::Instant::now() + std::time::Duration::from_millis(ms);
    let mut msg = MSG::default();
    while std::time::Instant::now() < end {
        unsafe {
            while PeekMessageW(&mut msg, None, 0, 0, PM_REMOVE).as_bool() {
                let _ = TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }
        }
        std::thread::sleep(std::time::Duration::from_millis(15));
    }
}
const ID: windows::core::PCWSTR = w!("EveOne.GhimThu");
unsafe fn shortcut() -> windows::core::Result<()> {
    let link: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER)?;
    link.SetPath(&HSTRING::from(std::env::current_exe().unwrap().as_os_str()))?;
    let store: IPropertyStore = link.cast()?;
    store.SetValue(&PKEY_AppUserModel_ID, &PROPVARIANT::from("EveOne.GhimThu"))?;
    store.Commit()?;
    let to = format!("{}\\Microsoft\\Windows\\Start Menu\\Programs\\Ghim thu.lnk", std::env::var("APPDATA").unwrap());
    link.cast::<IPersistFile>()?.Save(&HSTRING::from(to), true)
}
fn main() -> windows::core::Result<()> {
    let words: Vec<String> = std::env::args().collect();
    unsafe {
        RoInitialize(RO_INIT_SINGLETHREADED)?;
        if words.iter().any(|w| w == "make") {
            println!("shortcut: {:?}", shortcut());
            return Ok(());
        }
        if words.iter().any(|w| w == "id") {
            println!("id: {:?}", SetCurrentProcessExplicitAppUserModelID(ID));
        }
        let class = WNDCLASSW { lpfnWndProc: Some(proc), lpszClassName: w!("GhimThu"), ..Default::default() };
        RegisterClassW(&class);
        let window = CreateWindowExW(WINDOW_EX_STYLE(0), w!("GhimThu"), w!("Ghim thu"), WS_OVERLAPPEDWINDOW | WS_VISIBLE, 100, 100, 500, 300, None, None, None, None)?;
        // What a user does: close the Start menu, click the window.
        let key = |code, flags| INPUT {
            r#type: INPUT_KEYBOARD,
            Anonymous: INPUT_0 { ki: KEYBDINPUT { wVk: code, dwFlags: flags, ..Default::default() } },
        };
        let click = |flags| INPUT { r#type: INPUT_MOUSE, Anonymous: INPUT_0 { mi: MOUSEINPUT { dwFlags: flags, ..Default::default() } } };
        let size = std::mem::size_of::<INPUT>() as i32;
        pump(1000);
        SendInput(&[key(VK_ESCAPE, KEYBD_EVENT_FLAGS(0)), key(VK_ESCAPE, KEYEVENTF_KEYUP)], size);
        pump(1500);
        let _ = SetWindowPos(window, Some(HWND_TOPMOST), 100, 100, 500, 300, SWP_SHOWWINDOW);
        let _ = SetCursorPos(350, 300);
        SendInput(&[click(MOUSEEVENTF_LEFTDOWN), click(MOUSEEVENTF_LEFTUP)], size);
        pump(2000);
        println!("in front: {}", GetForegroundWindow() == window);
        // ITaskbarManagerDesktopAppSupportStatics
        let made: windows::core::Result<IActivationFactory> = factory::<TaskbarManager, IActivationFactory>();
        println!("factory: {:?}", made.as_ref().map(|_| ()));
        if let Ok(made) = made {
            let id = GUID::from_u128(0xCDFEFD63_E879_4134_B9A7_8283F05F9480);
            let mut out = std::ptr::null_mut();
            let r: HRESULT = made.query(&id, &mut out);
            println!("desktop app support: {r:?}");
        }
        let _: Option<(IInspectable, PCWSTR)> = None;
        let bar = TaskbarManager::GetDefault();
        println!("manager: {:?}", bar.as_ref().map(|_| ()));
        let bar = bar?;
        println!("supported: {:?} allowed: {:?}", bar.IsSupported(), bar.IsPinningAllowed());
        match bar.IsCurrentAppPinnedAsync() {
            Ok(ask) => { pump(2000); println!("pinned: {:?} {:?}", ask.Status(), ask.GetResults()); }
            Err(e) => println!("pinned: {e:?}"),
        }
        match bar.RequestPinCurrentAppAsync() {
            Ok(ask) => {
                pump(6000);
                println!("asked: {:?}", ask.Status());
                pump(5000);
                println!("request: {:?} {:?} {:?}", ask.Status(), ask.ErrorCode(), ask.GetResults());
            }
            Err(e) => println!("request: {e:?}"),
        }
    }
    Ok(())
}
