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
use std::time::Duration;

use windows::core::{HRESULT, HSTRING, PCWSTR};
use windows::Win32::Foundation::{GetLastError, ERROR_ALREADY_EXISTS, HWND, LPARAM, S_FALSE, S_OK, WPARAM};
use windows::Win32::System::Environment::GetCommandLineW;
use windows::Win32::System::LibraryLoader::{GetModuleHandleW, SetDefaultDllDirectories, LOAD_LIBRARY_SEARCH_SYSTEM32};
use windows::Win32::System::Threading::CreateMutexW;
use windows::Win32::UI::Controls::*;
use windows::Win32::UI::WindowsAndMessaging::{SendMessageW, IDCANCEL, IDRETRY};

use crate::fetch::{fetch, Problem, Progress, Wanted};

const VERSION: &str = env!("EVE_SETUP_VERSION");
const NAME: &str = "EveBrain-Setup.exe";
/// The exit codes of the setup (docs/deploy/cai-dat-windows.md).
const CANCELLED: i32 = 1;
const FAILED: i32 = 2;
const IN_USE: i32 = 5;
const NO_ROOM: i32 = 6;
/// The icon in this program's own resources (tauri-winres gives it this number).
const ICON: usize = 32512;

type Outcome = Result<fs::File, Problem>;

pub fn run() -> i32 {
    // For what is loaded later; build.rs takes care of what comes before this line.
    // SAFETY: no pointers.
    let _ = unsafe { SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32) };
    let words = words();
    let seen = !words.split_whitespace().any(|word| word == "/S");
    // SAFETY: the name is a constant; the lock is held until this program ends.
    let lock = unsafe { CreateMutexW(None, false, &HSTRING::from(format!("Local\\EveBrainSetupWeb-{VERSION}"))) };
    // SAFETY: directly after the call it is about.
    if lock.is_err() || unsafe { GetLastError() } == ERROR_ALREADY_EXISTS {
        if seen {
            dialog(
                "Bộ cài EveBrain đang mở rồi\nThe EveBrain setup is open already",
                "Xem cửa sổ kia trên taskbar.\nLook for its window on the taskbar.",
                TASKDIALOG_FLAGS(0),
                &[],
                None,
            );
        }
        return IN_USE;
    }
    let wanted = Wanted { url: env!("EVE_SETUP_URL"), size: env!("EVE_SETUP_SIZE").parse().unwrap_or(0), sha256: env!("EVE_SETUP_SHA256") };
    let folder = std::env::temp_dir().join(format!("EveBrain-{VERSION}"));
    let setup = folder.join(NAME);
    let code = loop {
        let ended = closed(&folder).and_then(|()| if seen { with_window(&wanted, &setup) } else { fetch(&wanted, &setup, &Progress::default()) });
        match ended.and_then(|held| start(&setup, &words, held)) {
            Ok(code) => break code,
            Err(Problem::Stopped) => break CANCELLED,
            Err(problem) if seen && again(problem) => {}
            Err(Problem::Full) => break NO_ROOM,
            Err(Problem::Network) => return FAILED, // what has arrived is used next time
            Err(_) => break FAILED,
        }
    };
    let _ = fs::remove_file(&setup);
    let _ = fs::remove_dir(&folder);
    code
}

/// The folder of the download, for this account alone: nobody else can put a file or a link there
/// between the check and the start.
fn closed(folder: &Path) -> Result<(), Problem> {
    match thu_muc::close(folder)? {
        thu_muc::FINE => Ok(()),
        _ => Err(Problem::Blocked),
    }
}

/// The setup, and its exit code. `held` keeps the file as it was checked.
fn start(setup: &Path, words: &str, held: fs::File) -> Result<i32, Problem> {
    let ended = Command::new(setup).raw_arg(words).status();
    drop(held);
    Ok(ended.map_err(|_| Problem::Blocked)?.code().unwrap_or(FAILED))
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
    /// The window closed because the work was done, not because the user wanted it.
    finished: Cell<bool>,
}

fn with_window(wanted: &Wanted, setup: &Path) -> Outcome {
    let work = Work { progress: Arc::default(), outcome: Arc::default(), size: wanted.size, shown: Cell::new(u64::MAX), finished: Cell::new(false) };
    let (progress, outcome, to) = (work.progress.clone(), work.outcome.clone(), setup.to_owned());
    let wanted = Wanted { ..*wanted };
    let thread = std::thread::spawn(move || {
        let got = fetch(&wanted, &to, &progress);
        if let Ok(mut place) = outcome.lock() {
            *place = Some(got);
        }
    });
    let shown = dialog(
        "Đang tải EveBrain\nDownloading EveBrain",
        &amount(0, work.size),
        TDF_SHOW_PROGRESS_BAR | TDF_CALLBACK_TIMER | TDF_CAN_BE_MINIMIZED,
        &[],
        Some(&work),
    );
    if shown.is_some() && !work.finished.get() {
        // A network that hangs may hold the download for half a minute. It ends with this program;
        // the file can be deleted meanwhile.
        work.progress.stop.store(true, Relaxed);
        for _ in 0..20 {
            if thread.is_finished() {
                break;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        return Err(Problem::Stopped);
    }
    let _ = thread.join();
    let got = work.outcome.lock().ok().and_then(|mut place| place.take());
    got.unwrap_or(Err(Problem::Blocked))
}

/// "Thử lại" or not.
fn again(problem: Problem) -> bool {
    let title = match problem {
        Problem::Blocked => "Chưa mở được bộ cài EveBrain\nThe EveBrain setup could not be opened",
        _ => "Chưa tải được EveBrain\nEveBrain could not be downloaded",
    };
    let why = match problem {
        Problem::Full => "Ổ đĩa không đủ chỗ. Dọn bớt rồi thử lại.\nThe disk is full. Free some space and try again.",
        Problem::Damaged => "Tệp tải về không đúng nên không dùng được. Hãy thử lại.\nThe downloaded file is not the right one. Try again.",
        Problem::Blocked => "Windows hoặc phần mềm diệt virus không cho lưu hay mở bộ cài.\nWindows or a virus scanner does not let the setup be saved or opened.",
        Problem::Gone => "Tệp của phiên bản này không còn nữa. Tải bản mới ở github.com/trungnt-1987/Brain-Eve/releases\nThis version is no longer there. Get the new one from the page above.",
        _ => "Kiểm tra mạng rồi thử lại, phần đã tải được giữ nguyên. Vẫn không được thì tải tệp đủ EveBrain-Setup.exe bằng trình duyệt ở github.com/trungnt-1987/Brain-Eve/releases\nCheck the network and try again. What has arrived is kept. If it still fails, get the complete EveBrain-Setup.exe with a browser from the page above.",
    };
    dialog(title, why, TASKDIALOG_FLAGS(0), &[(IDRETRY.0, "Thử lại (Try again)")], None) == Some(IDRETRY.0)
}

fn amount(done: u64, size: u64) -> String {
    let mb = |bytes: u64| bytes.div_ceil(1 << 20);
    let (done, size) = (mb(done), mb(size));
    format!("Phiên bản {VERSION}: {done} trên {size} MB. Tải xong, bộ cài tự mở.\nVersion {VERSION}: {done} of {size} MB. The setup then opens by itself.")
}

/// The button that closed it; nothing when Windows could not show it.
fn dialog(title: &str, text: &str, flags: TASKDIALOG_FLAGS, buttons: &[(i32, &str)], work: Option<&Work>) -> Option<i32> {
    let [title, text, foot, name] = [title, text, "info@eveone.vn · https://eveone.vn", "EveBrain"].map(HSTRING::from);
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
        TaskDialogIndirect(&config, Some(&mut pressed), None, None).ok()?;
    }
    Some(pressed)
}

/// Called by Windows five times a second.
unsafe extern "system" fn news(window: HWND, what: TASKDIALOG_NOTIFICATIONS, _: WPARAM, _: LPARAM, work: isize) -> HRESULT {
    if what != TDN_TIMER {
        return S_OK;
    }
    let work = &*(work as *const Work);
    if work.outcome.lock().map_or(true, |place| place.is_some()) {
        work.finished.set(true);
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
