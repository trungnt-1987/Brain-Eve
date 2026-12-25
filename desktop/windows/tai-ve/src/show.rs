// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! What the user sees: one window of Windows itself with the progress, then the real setup.
use std::cell::Cell;
use std::fs;
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::Command;
use std::sync::atomic::Ordering::Relaxed;
use std::sync::{Arc, Mutex};

use windows::core::{HRESULT, HSTRING, PCWSTR};
use windows::Win32::Foundation::{HWND, LPARAM, S_FALSE, S_OK, WPARAM};
use windows::Win32::System::Environment::GetCommandLineW;
use windows::Win32::System::LibraryLoader::{GetModuleHandleW, SetDefaultDllDirectories, LOAD_LIBRARY_SEARCH_SYSTEM32};
use windows::Win32::UI::Controls::*;
use windows::Win32::UI::WindowsAndMessaging::{SendMessageW, IDCANCEL, IDRETRY};

use crate::fetch::{fetch, Problem, Progress, Wanted};

const VERSION: &str = env!("EVE_SETUP_VERSION");
const NAME: &str = "EveBrain-Setup.exe";
/// The exit codes of the setup (docs/deploy/cai-dat-windows.md).
const CANCELLED: i32 = 1;
const FAILED: i32 = 2;
const NO_ROOM: i32 = 6;
/// The icon in this program's own resources (tauri-winres gives it this number).
const ICON: usize = 32512;

type Outcome = Result<fs::File, Problem>;

pub fn run() -> i32 {
    // SAFETY: no pointers. Files next to this one, in Downloads say, are not taken for Windows' own.
    let _ = unsafe { SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32) };
    let wanted = Wanted { url: env!("EVE_SETUP_URL"), size: env!("EVE_SETUP_SIZE").parse().unwrap_or(0), sha256: env!("EVE_SETUP_SHA256") };
    let words = words();
    let folder = std::env::temp_dir().join(format!("EveBrain-{VERSION}"));
    let setup = folder.join(NAME);
    let code = match get(&wanted, &folder, &setup, words.is_empty()) {
        Ok(held) => start(&setup, &words, held),
        Err(Problem::Stopped) => CANCELLED,
        Err(Problem::Full) => NO_ROOM,
        Err(Problem::Network) => return FAILED, // what has arrived is used next time
        Err(_) => FAILED,
    };
    let _ = fs::remove_file(&setup);
    let _ = fs::remove_dir(&folder);
    code
}

fn get(wanted: &Wanted, folder: &Path, setup: &Path, seen: bool) -> Outcome {
    loop {
        let got = fs::create_dir_all(folder).map_err(Problem::from).and_then(|()| if seen { with_window(wanted, setup) } else { fetch(wanted, setup, &Progress::default()) });
        match got {
            Err(problem) if seen && problem != Problem::Stopped && again(problem) => {}
            other => return other,
        }
    }
}

/// The setup, and its exit code. `held` keeps the file as it was checked.
fn start(setup: &Path, words: &str, held: fs::File) -> i32 {
    let ended = Command::new(setup).raw_arg(words).status();
    drop(held);
    match ended {
        Ok(status) => status.code().unwrap_or(FAILED),
        Err(_) => {
            if words.is_empty() {
                again(Problem::Blocked);
            }
            FAILED
        }
    }
}

/// Everything behind the name of this program, as it was written: `/D=` takes no quotes.
fn words() -> String {
    // SAFETY: Windows keeps this text for as long as the program runs.
    let line = unsafe { GetCommandLineW().to_string() }.unwrap_or_default();
    behind_name(&line).to_owned()
}
fn behind_name(line: &str) -> &str {
    let rest = match line.strip_prefix('"') {
        Some(quoted) => quoted.split_once('"').map_or("", |(_, rest)| rest),
        None => line.split_once(' ').map_or("", |(_, rest)| rest),
    };
    rest.trim()
}

// -- windows --------------------------------------------------------------------------------------

struct Work {
    progress: Arc<Progress>,
    outcome: Arc<Mutex<Option<Outcome>>>,
    size: u64,
    shown: Cell<u64>,
}

fn with_window(wanted: &Wanted, setup: &Path) -> Outcome {
    let work = Work { progress: Arc::default(), outcome: Arc::default(), size: wanted.size, shown: Cell::new(u64::MAX) };
    let (progress, outcome, to) = (work.progress.clone(), work.outcome.clone(), setup.to_owned());
    let wanted = Wanted { ..*wanted };
    let thread = std::thread::spawn(move || {
        let got = fetch(&wanted, &to, &progress);
        if let Ok(mut place) = outcome.lock() {
            *place = Some(got);
        }
    });
    dialog(
        "Đang tải EveBrain",
        &amount(0, work.size),
        "Tải xong, bộ cài tự mở.\nThe setup opens by itself after the download.",
        TDF_SHOW_PROGRESS_BAR | TDF_CALLBACK_TIMER | TDF_CAN_BE_MINIMIZED,
        &[],
        Some(&work),
    );
    work.progress.stop.store(true, Relaxed); // too late when it has arrived already
    let _ = thread.join();
    let got = work.outcome.lock().ok().and_then(|mut place| place.take());
    got.unwrap_or(Err(Problem::Stopped))
}

/// "Thử lại" or not.
fn again(problem: Problem) -> bool {
    let why = match problem {
        Problem::Full => "Ổ đĩa không đủ chỗ. Dọn bớt rồi thử lại.\nThe disk is full. Free some space and try again.",
        Problem::Damaged => "Tệp tải về không đúng nên không dùng được. Hãy thử lại.\nThe downloaded file is not the right one. Try again.",
        Problem::Blocked => "Windows hoặc phần mềm diệt virus không cho lưu hay mở bộ cài.\nWindows or a virus scanner does not let the setup be saved or opened.",
        _ => "Không tải được. Kiểm tra mạng rồi thử lại, phần đã tải được giữ nguyên.\nCheck the network and try again. What has arrived is kept.",
    };
    dialog("Chưa tải được EveBrain", why, "info@eveone.vn · https://eveone.vn", TASKDIALOG_FLAGS(0), &[(IDRETRY.0, "Thử lại")], None) == IDRETRY.0
}

fn amount(done: u64, size: u64) -> String {
    let mb = |bytes: u64| bytes.div_ceil(1 << 20);
    format!("Phiên bản {VERSION}: {} trên {} MB", mb(done), mb(size))
}

fn dialog(title: &str, text: &str, foot: &str, flags: TASKDIALOG_FLAGS, buttons: &[(i32, &str)], work: Option<&Work>) -> i32 {
    let [title, text, foot, name] = [title, text, foot, "EveBrain"].map(HSTRING::from);
    let words: Vec<HSTRING> = buttons.iter().map(|(_, word)| HSTRING::from(*word)).collect();
    let buttons: Vec<TASKDIALOG_BUTTON> =
        buttons.iter().zip(&words).map(|((id, _), word)| TASKDIALOG_BUTTON { nButtonID: *id, pszButtonText: PCWSTR(word.as_ptr()) }).collect();
    let mut pressed = IDCANCEL.0;
    // SAFETY: every text, the buttons and `work` outlive the call.
    unsafe {
        let config = TASKDIALOGCONFIG {
            cbSize: size_of::<TASKDIALOGCONFIG>() as u32,
            hInstance: GetModuleHandleW(None).unwrap_or_default().into(),
            dwFlags: flags | TDF_ALLOW_DIALOG_CANCELLATION | TDF_SIZE_TO_CONTENT,
            dwCommonButtons: TDCBF_CANCEL_BUTTON,
            pszWindowTitle: PCWSTR(name.as_ptr()),
            Anonymous1: TASKDIALOGCONFIG_0 { pszMainIcon: PCWSTR(ICON as *const u16) },
            pszMainInstruction: PCWSTR(title.as_ptr()),
            pszContent: PCWSTR(text.as_ptr()),
            cButtons: buttons.len() as u32,
            pButtons: buttons.as_ptr(),
            pszFooter: PCWSTR(foot.as_ptr()),
            pfCallback: work.is_some().then_some(news),
            lpCallbackData: work.map_or(0, |work| std::ptr::from_ref(work) as isize),
            ..Default::default()
        };
        let _ = TaskDialogIndirect(&config, Some(&mut pressed), None, None);
    }
    pressed
}

/// Called by Windows five times a second.
unsafe extern "system" fn news(window: HWND, what: TASKDIALOG_NOTIFICATIONS, _: WPARAM, _: LPARAM, work: isize) -> HRESULT {
    if what != TDN_TIMER {
        return S_OK;
    }
    let work = &*(work as *const Work);
    if work.outcome.lock().map_or(true, |place| place.is_some()) {
        SendMessageW(window, TDM_CLICK_BUTTON.0 as u32, Some(WPARAM(IDCANCEL.0 as usize)), None);
        return S_FALSE;
    }
    let done = work.progress.done.load(Relaxed);
    if done != work.shown.replace(done) {
        let share = done.saturating_mul(100) / work.size.max(1);
        SendMessageW(window, TDM_SET_PROGRESS_BAR_POS.0 as u32, Some(WPARAM(share as usize)), None);
        let text = HSTRING::from(amount(done, work.size));
        SendMessageW(window, TDM_SET_ELEMENT_TEXT.0 as u32, Some(WPARAM(TDE_CONTENT.0 as usize)), Some(LPARAM(text.as_ptr() as isize)));
    }
    S_OK
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn words_are_handed_on_as_they_are() {
        assert_eq!(behind_name(r#""C:\Tải về\EveBrain-Setup-Web.exe" /S /ACCEPT /D=C:\Phần mềm\Eve"#), r"/S /ACCEPT /D=C:\Phần mềm\Eve");
        assert_eq!(behind_name(r"C:\a.exe /S"), "/S");
        assert_eq!(behind_name(r#""C:\a.exe""#), "");
    }
}
