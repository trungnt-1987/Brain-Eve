// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! EveBrain for Windows (ADR 0029).
//!
//! One window (WebView2), one tray icon and one child process: Eve's server, bound to
//! 127.0.0.1 only. The page Eve serves gets no Tauri command at all: it can only open an
//! `eve-window:` address with one of the few words in [`order`], so a script in it can do no
//! more than press the window's own buttons.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(not(windows))]
compile_error!("Eve Brain's window is for Windows; on Linux Eve runs in Docker");

mod core;
mod http;
mod job;
mod keeper;
mod kept;
mod reg;
mod text;
mod tray;
mod webview;
mod win;
mod window;

use serde_json::{json, Value};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering::SeqCst};
use std::sync::mpsc::Sender;
use std::sync::Mutex;
use tauri::{AppHandle, Manager, RunEvent};

/// What the whole program shares. Never hold a lock while asking the window something.
pub struct Eve {
    pub home: PathBuf,
    pub kept: Mutex<kept::Kept>,
    pub core: Mutex<Option<core::Core>>,
    /// Set while the server answers.
    pub address: Mutex<Option<http::Address>>,
    pub quitting: AtomicBool,
    /// Asked whether to end; a second press meanwhile does nothing.
    pub leaving: AtomicBool,
    /// The error page shows: only there "Thử lại" and "Khôi phục" mean something.
    pub failed: AtomicBool,
    /// Eve's page runs and listens; until then what it must know waits in `news`.
    pub page_ready: AtomicBool,
    pub news: Mutex<Vec<Value>>,
    /// The page asked what closing means; a second try closes without asking.
    pub asked: AtomicBool,
    /// The window was shown once its first page was there. Never again by itself after that: a
    /// cancelled `eve-window:` address counts as a loaded page too.
    pub shown: AtomicBool,
    /// The page draws nothing now: nobody sees the window.
    pub resting: AtomicBool,
    /// Started with Windows: the window waits in the tray until it is asked for.
    pub hidden_start: AtomicBool,
    /// The setup of a newer version runs.
    pub updating: AtomicBool,
    /// Why the server was not even started, in the form of its own `start.json`.
    pub refused: Mutex<Value>,
    /// "Try again": whether to restore the newest backup first.
    pub retry: Sender<bool>,
}

impl Eve {
    pub fn english(&self) -> bool {
        self.kept.lock().unwrap().english
    }

    pub fn words(&self) -> &'static text::Words {
        text::words(self.english())
    }

    /// End the server, politely first.
    pub fn stop_core(&self) {
        let core = self.core.lock().unwrap().take();
        if let Some(core) = core {
            core.stop();
        }
    }
}

/// Run something that may wait for the server, away from the window's thread.
pub fn aside(app: &AppHandle, work: impl FnOnce(&AppHandle, &Eve) + Send + 'static) {
    let app = app.clone();
    std::thread::spawn(move || work(&app, &app.state::<Eve>()));
}

/// Tell Eve's page something, now or as soon as it listens.
pub fn tell(app: &AppHandle, news: Value) {
    let eve = app.state::<Eve>();
    if !eve.page_ready.load(SeqCst) {
        let mut waiting = eve.news.lock().unwrap();
        waiting.retain(|old| old["kind"] != news["kind"]);
        waiting.push(news);
        return;
    }
    if let Some(window) = window::get(app) {
        let _ = window.eval(format!("window.dispatchEvent(new CustomEvent('eve-desktop', {{ detail: {news} }}))"));
    }
}

/// The words a page may say to the window, through `eve-window:<word>`.
pub fn order(app: &AppHandle, word: &str) {
    let eve = app.state::<Eve>();
    let failed = eve.failed.load(SeqCst);
    match word {
        "minimize" => window::minimize(app),
        "maximize" => window::maximize(app),
        "close" => window::close(app),
        // The answer to "what does closing mean" when the server could not write it down.
        "quit" => leave(app),
        "tray" => window::to_tray(app),
        "locked" => window::close_views(app),
        // The first steps are done. From another thread: not in the middle of this word.
        "taskbar" => aside(app, |app, _| drop(app.run_on_main_thread(win::ask_for_taskbar))),
        // The owner changed their mind in the "what does closing mean" question.
        "stay" => eve.asked.store(false, SeqCst),
        "ready" => {
            eve.page_ready.store(true, SeqCst);
            let waiting = std::mem::take(&mut *eve.news.lock().unwrap());
            for news in waiting {
                tell(app, news);
            }
        }
        // The session of the page ended (signed out elsewhere, data restored).
        "signin" => aside(app, |app, _| _ = keeper::sign_in(app)),
        "language-vi" | "language-en" => {
            let english = word == "language-en";
            let changed = {
                let mut kept = eve.kept.lock().unwrap();
                let changed = kept.english != english;
                kept.english = english;
                kept.save(&eve.home);
                changed
            };
            if changed {
                tray::rebuild(app);
            }
        }
        "log" => win::open_folder(&eve.home.join("logs")),
        "data" => win::open_folder(&eve.home),
        "retry" if failed => drop(eve.retry.send(false)),
        "restore" if failed => drop(eve.retry.send(true)),
        _ => {}
    }
}

/// Lock Eve. Without a PIN there is nothing to open it with: offer to set one instead.
pub fn lock(app: &AppHandle, reason: &'static str) {
    aside(app, move |app, eve| {
        let Some(address) = eve.address.lock().unwrap().clone() else { return };
        let Ok(answer) = address.post("/api/desktop/shell/lock", json!({ "reason": reason })) else { return };
        if answer.body["locked"] == true {
            win::clear_notices();
            window::close_views(app);
            tell(app, json!({ "kind": "locked" }));
        } else if reason == "user" && answer.status == 200 {
            window::show(app);
            tell(app, json!({ "kind": "pin" }));
        }
    });
}

/// The owner wants Eve to end: asked once more while a meeting is being recorded.
pub fn leave(app: &AppHandle) {
    aside(app, |app, eve| {
        if eve.leaving.swap(true, SeqCst) {
            return; // the question is on the screen
        }
        let address = eve.address.lock().unwrap().clone();
        let answer = address.and_then(|address| address.post("/api/desktop/shell/leaving", json!({})).ok());
        if answer.is_none_or(|a| a.body["recording"] != true) || win::sure(eve.words().recording) {
            quit(app);
        }
        eve.leaving.store(false, SeqCst);
    });
}

pub fn quit(app: &AppHandle) {
    app.state::<Eve>().quitting.store(true, SeqCst);
    window::put_away(app);
    app.exit(0);
}

/// Bring the window to the front at a path of Eve's own pages.
pub fn open(app: &AppHandle, path: &str) {
    window::show(app);
    if path != "/" && win::inside(path) {
        tell(app, json!({ "kind": "open", "url": path }));
    }
}

/// How the setup asks a running Eve to end before it replaces the program.
const QUIT: &str = "--quit";
/// The setup asks for what draws the window, when Windows does not have it.
const WEBVIEW: &str = "--webview";

/// Only alone: an `evebrain:` address from a web page must not end Eve by a word behind it.
fn wants_quit(arguments: &[String]) -> bool {
    matches!(arguments, [_, only] if only == QUIT)
}

/// Another start of the program, or a pressed notice: `evebrain:/inbox`.
fn arrived(app: &AppHandle, arguments: &[String]) {
    if wants_quit(arguments) {
        return quit(app);
    }
    open(app, arguments.iter().skip(1).find_map(|a| a.strip_prefix(win::SCHEME)).unwrap_or("/"));
}

/// The setup could not do it, or it was removed since: with the user's yes, in Microsoft's window.
fn get_webview(english: bool) -> bool {
    let agreed = win::offer(if english {
        "Eve shows its window with the Microsoft Edge WebView2 Runtime, which this computer does not have. After OK Eve downloads it from Microsoft and installs it. This takes a few minutes, then Eve opens."
    } else {
        "Eve hiện cửa sổ bằng Microsoft Edge WebView2 Runtime, máy này chưa có. Bấm OK để Eve tải từ Microsoft rồi cài. Việc này mất vài phút, xong thì Eve tự mở."
    });
    if !agreed {
        return false;
    }
    // Another start may have fetched it while this one asked.
    if webview::there() || webview::install(false) {
        return true;
    }
    let by_hand = win::offer(if english {
        "WebView2 could not be installed. Check the network and open Eve again. Or press OK to download Microsoft's installer with the browser, run it, then open Eve."
    } else {
        "Chưa cài được WebView2. Kiểm tra mạng rồi mở lại Eve. Hoặc bấm OK để tải bộ cài của Microsoft bằng trình duyệt, chạy tệp đó rồi mở lại Eve."
    });
    if let (true, Ok(address)) = (by_hand, webview::ADDRESS.parse()) {
        win::open_address(&address);
    }
    false
}

fn main() {
    // The setup of an update runs below that and hands it on.
    win::normal_priority();
    win::be_eve();
    let arguments: Vec<String> = std::env::args().collect();
    if matches!(&arguments[..], [_, only] if only == WEBVIEW) {
        std::process::exit(if webview::there() || webview::install(true) { 0 } else { 1 });
    }
    let home = match kept::home() {
        Ok(home) => home,
        // Without it nobody knows the language either.
        Err(_) => return win::warn("Không tìm thấy thư mục người dùng của Windows.\n\nWindows did not say where the user's folder is."),
    };
    let english = kept::Kept::load(&home).english;
    if !webview::there() {
        if wants_quit(&arguments) || !get_webview(english) {
            return; // without it nobody could have opened Eve
        }
    }
    let hidden = arguments.iter().any(|a| a == "--tray");
    let (retry, retries) = std::sync::mpsc::channel();
    let eve = Eve {
        kept: Mutex::new(kept::Kept::load(&home)),
        home,
        core: Mutex::new(None),
        address: Mutex::new(None),
        quitting: AtomicBool::new(false),
        leaving: AtomicBool::new(false),
        failed: AtomicBool::new(false),
        page_ready: AtomicBool::new(false),
        news: Mutex::new(Vec::new()),
        asked: AtomicBool::new(false),
        shown: AtomicBool::new(hidden),
        resting: AtomicBool::new(false),
        hidden_start: AtomicBool::new(hidden),
        updating: AtomicBool::new(false),
        refused: Mutex::new(Value::Null),
        retry,
    };
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, arguments, _| arrived(app, &arguments)))
        .manage(eve)
        .setup(move |app| {
            if wants_quit(&arguments) {
                std::process::exit(0); // no other Eve runs: nothing to end
            }
            let handle = app.handle().clone();
            // The server first: it gets ready while the window is still being made.
            let keeping = handle.clone();
            std::thread::spawn(move || keeper::keep(&keeping, &retries));
            window::make(&handle)?;
            tray::make(&handle)?;
            if arguments.iter().any(|a| a.starts_with(win::SCHEME)) {
                arrived(&handle, &arguments);
            }
            let watching = handle.clone();
            win::watch_session(move |news| match news {
                win::Session::Locked => lock(&watching, "windows"),
                win::Session::Ending => {
                    let eve = watching.state::<Eve>();
                    eve.quitting.store(true, SeqCst);
                    eve.stop_core();
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!());
    let app = match app {
        Ok(app) => app,
        Err(error) if english => return win::warn(&format!("Eve could not open its window. {error}")),
        Err(error) => return win::warn(&format!("Eve chưa mở được cửa sổ. {error}")),
    };
    app.run(|app, event| match event {
        RunEvent::ExitRequested { code: None, api, .. } => api.prevent_exit(),
        RunEvent::Exit => {
            let eve = app.state::<Eve>();
            eve.quitting.store(true, SeqCst);
            eve.stop_core();
        }
        _ => {}
    });
}

#[cfg(test)]
mod tests {
    #[test]
    fn only_the_setup_ends_eve() {
        let given = |all: &[&str]| super::wants_quit(&all.iter().map(|a| (*a).to_owned()).collect::<Vec<_>>());
        assert!(given(&["EveBrain.exe", "--quit"]));
        assert!(!given(&["EveBrain.exe", "evebrain:x", "--quit"]));
        assert!(!given(&["EveBrain.exe", "--quit", "evebrain:x"]));
        assert!(!given(&["--quit"]));
    }
}
