// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! What only Windows offers: notices, the start-up entry, the lock screen, opening folders.

use crate::reg;
use crate::text::Words;
use std::io;
use std::path::Path;
use std::sync::OnceLock;
use thu_muc::APP_ID;
use windows::core::{w, HSTRING, PCWSTR};
use windows::Data::Xml::Dom::XmlDocument;
use windows::Win32::Foundation::{HWND, LPARAM, LRESULT, WPARAM};
use windows::Win32::Security::Cryptography::{BCryptGenRandom, BCRYPT_USE_SYSTEM_PREFERRED_RNG};
use windows::Win32::System::RemoteDesktop::{WTSRegisterSessionNotification, NOTIFY_FOR_THIS_SESSION};
use windows::Win32::System::SystemInformation::GetTickCount;
use windows::Win32::System::Threading::{GetCurrentProcess, SetPriorityClass, NORMAL_PRIORITY_CLASS};
use windows::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
use windows::Win32::UI::Shell::{SetCurrentProcessExplicitAppUserModelID, ShellExecuteW};
use windows::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DispatchMessageW, GetMessageW, MessageBoxW, RegisterClassW,
    IDOK, IDYES, MB_DEFBUTTON2, MB_ICONINFORMATION, MB_ICONWARNING, MB_OK, MB_OKCANCEL, MB_SETFOREGROUND, MB_TOPMOST, MB_YESNO, MSG, SW_SHOWNORMAL, WINDOW_EX_STYLE, WM_ENDSESSION, WM_WTSSESSION_CHANGE,
    WNDCLASSW, WS_POPUP, WTS_SESSION_LOCK,
};
use windows::UI::Notifications::{ToastNotification, ToastNotificationManager};
use windows::UI::Shell::TaskbarManager;

/// The name of the start-up entry.
const NAME: &str = "EveBrain";
/// The address Windows opens when a notice is pressed: `evebrain:/inbox`.
pub const SCHEME: &str = "evebrain:";

/// 64 hexadecimal digits from Windows' own generator.
pub fn random_key() -> io::Result<String> {
    let mut bytes = [0u8; 32];
    unsafe { BCryptGenRandom(None, &mut bytes, BCRYPT_USE_SYSTEM_PREFERRED_RNG) }.ok()?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

/// Where Windows looks for what starts with it, and where Task Manager writes down what the
/// user switched off there.
const RUN: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
const RUN_ALLOWED: &str = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run";

/// The start-up entry as Windows has it now.
pub fn autostart() -> &'static str {
    let there = reg::text(RUN, NAME).is_some();
    // The first byte is even while the entry is allowed.
    match reg::bytes(RUN_ALLOWED, NAME).and_then(|state| state.first().copied()) {
        // Switched off in Task Manager or in Settings: only there it comes back on.
        Some(first) if there && first % 2 == 1 => "blocked",
        _ if there => "on",
        _ => "off",
    }
}

pub fn set_autostart(on: bool) {
    if !on {
        reg::remove(RUN, NAME);
    } else if let Ok(exe) = std::env::current_exe() {
        reg::set_text(RUN, NAME, &format!("\"{}\" --tray", exe.display()));
    }
}

/// Seconds since anybody touched the keyboard or the mouse.
pub fn idle_seconds() -> u32 {
    let mut last = LASTINPUTINFO { cbSize: size_of::<LASTINPUTINFO>() as u32, dwTime: 0 };
    if !unsafe { GetLastInputInfo(&mut last) }.as_bool() {
        return 0;
    }
    unsafe { GetTickCount() }.wrapping_sub(last.dwTime) / 1000
}

pub struct Notice<'a> {
    pub title: &'a str,
    pub body: &'a str,
    /// Where in Eve it leads; empty: only bring the window to the front.
    pub url: &'a str,
    pub tag: &'a str,
    pub reminder: bool,
}

fn escape(text: &str) -> String {
    text.chars()
        .filter(|c| *c >= ' ' || *c == '\n')
        .fold(String::with_capacity(text.len()), |mut out, c| {
            match c {
                '&' => out.push_str("&amp;"),
                '<' => out.push_str("&lt;"),
                '>' => out.push_str("&gt;"),
                '"' => out.push_str("&quot;"),
                '\'' => out.push_str("&apos;"),
                other => out.push(other),
            }
            out
        })
}

/// A notice as Windows wants it. Pressing it opens the right place in Eve. Approving is never
/// offered here: whoever stands next to the computer could press it.
pub fn notice_xml(notice: &Notice, words: &Words) -> String {
    let target = escape(&format!("{SCHEME}{}", if inside(notice.url) { notice.url } else { "/" }));
    let body = if notice.body.is_empty() { String::new() } else { format!("<text>{}</text>", escape(notice.body)) };
    let (scenario, actions) = if notice.reminder {
        let choices: String =
            words.minutes.iter().map(|(id, name)| format!("<selection id=\"{id}\" content=\"{name}\"/>")).collect();
        (
            " scenario=\"reminder\"",
            format!(
                "<input id=\"wait\" type=\"selection\" defaultInput=\"10\">{choices}</input>\
                 <action activationType=\"system\" arguments=\"snooze\" hint-inputId=\"wait\" content=\"{}\"/>\
                 <action activationType=\"system\" arguments=\"dismiss\" content=\"{}\"/>",
                words.again, words.done
            ),
        )
    } else {
        (
            "",
            format!(
                "<action activationType=\"protocol\" arguments=\"{target}\" content=\"{}\"/>\
                 <action activationType=\"system\" arguments=\"dismiss\" content=\"{}\"/>",
                words.view, words.later
            ),
        )
    };
    format!(
        "<toast activationType=\"protocol\" launch=\"{target}\"{scenario}><visual><binding template=\"ToastGeneric\">\
         <text>{}</text>{body}</binding></visual><actions>{actions}</actions></toast>",
        escape(notice.title)
    )
}

/// A path of Eve's own pages, nothing else: any website may ask Windows to open `evebrain:`.
pub fn inside(path: &str) -> bool {
    path.starts_with('/')
        && !path.starts_with("//")
        && !path.starts_with("/api")
        && path.len() <= 300
        && !path.contains("..")
        && path.bytes().all(|b| b.is_ascii_alphanumeric() || b"/_-?=&%.:".contains(&b))
}

pub fn show_notice(notice: &Notice, words: &Words) -> windows::core::Result<()> {
    let document = XmlDocument::new()?;
    document.LoadXml(&HSTRING::from(notice_xml(notice, words)))?;
    let toast = ToastNotification::CreateToastNotification(&document)?;
    if !notice.tag.is_empty() {
        toast.SetTag(&HSTRING::from(notice.tag))?;
    }
    ToastNotificationManager::CreateToastNotifierWithId(APP_ID)?.Show(&toast)
}

/// Take Eve's notices out of the notification centre: it locks, they must not be read there.
pub fn clear_notices() {
    let _ = ToastNotificationManager::History().and_then(|history| history.ClearWithId(APP_ID));
}

fn open(what: &HSTRING) {
    unsafe { ShellExecuteW(None, w!("open"), what, PCWSTR::null(), PCWSTR::null(), SW_SHOWNORMAL) };
}

pub fn open_folder(path: &Path) {
    if path.is_dir() {
        open(&HSTRING::from(path.as_os_str()));
    }
}

/// A page outside Eve, in the user's own browser. Only addresses a browser or a mail program
/// opens: a page must not start programs through this.
pub fn open_address(address: &tauri::Url) {
    if matches!(address.scheme(), "http" | "https" | "mailto") {
        open(&HSTRING::from(address.as_str()));
    }
}

/// Before the first window: the taskbar takes the window and the shortcuts for one program.
pub fn be_eve() {
    let _ = unsafe { SetCurrentProcessExplicitAppUserModelID(APP_ID) };
}

/// Let Windows ask the user whether Eve may stay on the taskbar. Only Windows 11 since 2026 has
/// this question; it wants to be asked on the window's own thread, with the window in front. It
/// says nothing when Eve is there already. Whatever the answer is, nobody asks again.
pub fn ask_for_taskbar() {
    let _ = TaskbarManager::GetDefault().and_then(|bar| {
        if bar.IsSupported()? && bar.IsPinningAllowed()? {
            bar.RequestPinCurrentAppAsync()?;
        }
        Ok(())
    });
}

/// Not the one of whoever started this program.
pub fn normal_priority() {
    let _ = unsafe { SetPriorityClass(GetCurrentProcess(), NORMAL_PRIORITY_CLASS) };
}

pub fn warn(text: &str) {
    unsafe { MessageBoxW(None, &HSTRING::from(text), w!("EveBrain"), MB_OK | MB_ICONWARNING) };
}

/// OK or cancel.
pub fn offer(text: &str) -> bool {
    unsafe { MessageBoxW(None, &HSTRING::from(text), w!("EveBrain"), MB_OKCANCEL | MB_ICONINFORMATION) == IDOK }
}

/// Yes or no; Enter alone says no. Waits: never on the window's own thread.
pub fn sure(text: &str) -> bool {
    let how = MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2 | MB_SETFOREGROUND | MB_TOPMOST;
    unsafe { MessageBoxW(None, &HSTRING::from(text), w!("EveBrain"), how) == IDYES }
}

pub enum Session {
    /// Windows locked its screen.
    Locked,
    /// The user signs out or Windows shuts down: a few seconds are left.
    Ending,
}

static TELL: OnceLock<Box<dyn Fn(Session) + Send + Sync>> = OnceLock::new();

/// Call `tell` when Windows locks or ends. A window of its own, never shown, receives it.
pub fn watch_session(tell: impl Fn(Session) + Send + Sync + 'static) {
    if TELL.set(Box::new(tell)).is_err() {
        return;
    }
    std::thread::spawn(|| unsafe {
        let class = WNDCLASSW { lpfnWndProc: Some(session_window), lpszClassName: w!("EveBrainSession"), ..Default::default() };
        RegisterClassW(&class);
        let window = CreateWindowExW(
            WINDOW_EX_STYLE(0),
            w!("EveBrainSession"),
            w!("EveBrain"),
            WS_POPUP,
            0,
            0,
            0,
            0,
            None,
            None,
            None,
            None,
        );
        let Ok(window) = window else { return };
        let _ = WTSRegisterSessionNotification(window, NOTIFY_FOR_THIS_SESSION);
        let mut message = MSG::default();
        while GetMessageW(&mut message, None, 0, 0).as_bool() {
            DispatchMessageW(&message);
        }
    });
}

unsafe extern "system" fn session_window(window: HWND, message: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    let news = match message {
        WM_WTSSESSION_CHANGE if w.0 as u32 == WTS_SESSION_LOCK => Some(Session::Locked),
        WM_ENDSESSION if w.0 != 0 => Some(Session::Ending),
        _ => None,
    };
    if let (Some(news), Some(tell)) = (news, TELL.get()) {
        tell(news);
    }
    unsafe { DefWindowProcW(window, message, w, l) }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::text::words;

    #[test]
    fn a_notice_cannot_break_out_of_its_text() {
        let notice = Notice {
            title: "Họp </text><action content='x'/>",
            body: "a & b",
            url: "/inbox?id=\"/><x",
            tag: "t",
            reminder: false,
        };
        let xml = notice_xml(&notice, words(false));
        assert!(xml.contains("Họp &lt;/text&gt;&lt;action"));
        assert!(xml.contains("<text>a &amp; b</text>"));
        assert!(xml.contains("launch=\"evebrain:/\""));
        XmlDocument::new().unwrap().LoadXml(&HSTRING::from(&xml)).unwrap();
        let again = notice_xml(&Notice { reminder: true, ..notice }, words(true));
        assert!(again.contains("arguments=\"snooze\""));
        XmlDocument::new().unwrap().LoadXml(&HSTRING::from(&again)).unwrap();
    }

    #[test]
    fn only_pages_of_eve_open() {
        assert!(inside("/b/chinh/inbox?item=5&x=a%20b"));
        for bad in ["", "inbox", "//evil.example", "/api/desktop/open?ticket=1", "/a\\b", "/../x", "/a b", "https://e.vn"] {
            assert!(!inside(bad), "{bad}");
        }
    }

    #[test]
    fn keys_are_long_and_new() {
        let (one, two) = (random_key().unwrap(), random_key().unwrap());
        assert_eq!(one.len(), 64);
        assert_ne!(one, two);
    }
}
