// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Trial only: what Windows answers when a program asks to be pinned to the taskbar.
use windows::core::{factory, w, IInspectable, Interface, GUID, HRESULT, PCWSTR};
use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, WPARAM};
use windows::Win32::System::WinRT::{RoInitialize, IActivationFactory, RO_INIT_SINGLETHREADED};
use windows::Win32::UI::Input::KeyboardAndMouse::*;
use windows::Win32::UI::WindowsAndMessaging::*;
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
fn main() -> windows::core::Result<()> {
    unsafe {
        RoInitialize(RO_INIT_SINGLETHREADED)?;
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
