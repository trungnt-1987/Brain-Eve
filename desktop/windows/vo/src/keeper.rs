// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Starts Eve's server, watches it, starts it again when it ends by itself and says why when
//! that does not help. Also listens to what the server wants from the window.

use crate::core::Core;
use crate::http::Address;
use crate::win::{self, Notice};
use crate::{kept, open, window, Eve};
use serde_json::{json, Value};
use std::io;
use std::sync::atomic::Ordering::SeqCst;
use std::sync::mpsc::Receiver;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager};

/// How often Eve starts again by itself before it asks.
const TRIES: u32 = 3;
/// A server that ran this long was fine: an end after that counts from the beginning.
const STEADY: Duration = Duration::from_secs(600);
/// Longest start, without the time for a backup, an upgrade or a restore.
const START: Duration = Duration::from_secs(120);
/// A server that says nothing for this long hangs. It answers at least every 25 seconds.
const SILENCE: Duration = Duration::from_secs(120);

/// Exit codes of `eve desktop`.
const RESTART: i32 = 75;
const CANNOT_START: i32 = 78;

enum End {
    /// It asked to be started again: a backup was put in place.
    Restart,
    /// Trying again would not help before the user did something.
    Cannot,
    Failed,
}

pub fn keep(app: &AppHandle, retries: &Receiver<bool>) {
    let eve = app.state::<Eve>();
    let (mut failures, mut restore) = (0, false);
    // The page has to be opened: the first time, after a restore and after the error page.
    // When only the server ended, the page stays and finds the new one by itself.
    let mut open = true;
    loop {
        let began = Instant::now();
        let end = run_once(app, &mut open, restore).unwrap_or(End::Failed);
        *eve.address.lock().unwrap() = None;
        eve.core.lock().unwrap().take();
        restore = false;
        if eve.quitting.load(SeqCst) {
            return;
        }
        match end {
            End::Restart => {
                (failures, open) = (0, true);
                window::go_here(app, false);
                continue;
            }
            End::Cannot => failures = TRIES + 1,
            End::Failed if began.elapsed() > STEADY => failures = 1,
            End::Failed => failures += 1,
        }
        if failures <= TRIES {
            std::thread::sleep(Duration::from_secs(1 << failures));
            continue;
        }
        window::go_here(app, true);
        if !eve.hidden_start.load(SeqCst) {
            window::show(app);
        }
        match retries.recv() {
            Ok(wanted) => restore = wanted,
            Err(_) => return,
        }
        (failures, open) = (0, true);
        kept::forget_start(&eve.home);
        window::go_here(app, false);
    }
}

/// One life of the server, from start to end.
fn run_once(app: &AppHandle, open: &mut bool, restore: bool) -> io::Result<End> {
    let eve = app.state::<Eve>();
    let wanted = eve.kept.lock().unwrap().port;
    let address = Address { port: kept::port(wanted)?, key: win::random_key()? };
    kept::forget_start(&eve.home);
    let core = Core::start(&eve.home, &address, kept::settings(&eve.home).1, restore)?;
    *eve.core.lock().unwrap() = Some(core);

    if let Some(end) = wait_ready(app, &address) {
        return Ok(end);
    }
    *eve.address.lock().unwrap() = Some(address.clone());
    {
        let mut kept = eve.kept.lock().unwrap();
        kept.port = Some(address.port);
        kept.save(&eve.home);
    }
    if let Some(core) = eve.core.lock().unwrap().as_ref() {
        core.job.used(); // the processor time of the start does not count as use
    }
    if *open {
        sign_in(app);
        *open = false;
    }
    Ok(listen(app, &address))
}

/// `Some` when the server ended or this program is ending.
fn ended(eve: &Eve) -> Option<End> {
    let mut core = eve.core.lock().unwrap();
    let code = match core.as_mut() {
        Some(core) => core.ended()?,
        None => 0,
    };
    Some(match code {
        RESTART => End::Restart,
        CANNOT_START => match kept::start_state(&eve.home)["reason"].as_str() {
            Some("disk" | "key" | "newer" | "no_backup") => End::Cannot,
            _ => End::Failed,
        },
        _ => End::Failed,
    })
}

fn wait_ready(app: &AppHandle, address: &Address) -> Option<End> {
    let eve = app.state::<Eve>();
    let (mut until, mut shown) = (Instant::now() + START, String::new());
    loop {
        if let Some(end) = ended(&eve) {
            return Some(end);
        }
        let state = kept::start_state(&eve.home);
        let phase = state["phase"].as_str().unwrap_or("");
        if phase != shown {
            phase.clone_into(&mut shown);
            window::fill(app);
        }
        match phase {
            "serving" => {
                if address.get("/api/health", Duration::from_secs(3)).is_ok_and(|a| a.status == 200) {
                    return None;
                }
            }
            "backup" | "upgrade" | "restore" => until = Instant::now() + START,
            _ => {}
        }
        if Instant::now() > until {
            return Some(End::Failed);
        }
        std::thread::sleep(Duration::from_millis(80));
    }
}

/// Open Eve in the window, signed in, with a ticket that works once.
pub fn sign_in(app: &AppHandle) {
    let address = app.state::<Eve>().address.lock().unwrap().clone();
    let Some(address) = address else { return };
    let path = address
        .post("/api/desktop/shell/ticket", json!({}))
        .ok()
        .and_then(|answer| answer.body["path"].as_str().map(str::to_owned));
    if let Some(path) = path.filter(|p| p.starts_with("/api/desktop/open?")) {
        window::go(app, &format!("http://127.0.0.1:{}{path}", address.port));
    }
}

/// Wait for what the server wants from the window, until the server ends.
fn listen(app: &AppHandle, address: &Address) -> End {
    let eve = app.state::<Eve>();
    let (mut last, mut heard) = (0, Instant::now());
    loop {
        let path = format!("/api/desktop/shell/events?after={last}");
        match address.get(&path, Duration::from_secs(40)) {
            Ok(answer) if answer.status == 200 => {
                heard = Instant::now();
                last = answer.body["last"].as_u64().unwrap_or(last);
                for event in answer.body["events"].as_array().into_iter().flatten() {
                    handle(app, address, event);
                }
            }
            _ => std::thread::sleep(Duration::from_millis(500)),
        }
        if let Some(end) = ended(&eve) {
            return end;
        }
        if heard.elapsed() > SILENCE {
            return End::Failed;
        }
    }
}

fn handle(app: &AppHandle, address: &Address, event: &Value) {
    let eve = app.state::<Eve>();
    let word = |name: &str| event[name].as_str().unwrap_or("");
    match word("kind") {
        "notice" if !window::in_front(app) => {
            let notice = Notice {
                title: word("title"),
                body: word("body"),
                url: word("url"),
                tag: word("tag"),
                reminder: event["reminder"] == true,
            };
            let _ = win::show_notice(&notice, eve.words());
        }
        // A sign-in in the user's browser ended: Eve shows the result.
        "open" => open(app, word("url")),
        "report" => report(&eve, address),
        "autostart" => {
            win::set_autostart(event["on"] == true);
            report(&eve, address);
        }
        "settings" => {
            let level = kept::settings(&eve.home).1;
            if let Some(core) = eve.core.lock().unwrap().as_ref() {
                // Less memory than is in use now would end whatever asks next: that waits
                // for the next start.
                if core.job.used().0 * 1024 * 1024 < level.memory() as u64 * 8 / 10 {
                    let _ = core.job.limit(level);
                }
            }
        }
        "show" => win::open_folder(&if word("what") == "log" { eve.home.join("logs") } else { eve.home.clone() }),
        _ => {}
    }
}

fn report(eve: &Eve, address: &Address) {
    let used = eve.core.lock().unwrap().as_ref().map(|core| core.job.used());
    if let Some((memory, cpu)) = used {
        let body = json!({ "memory_mb": memory, "cpu_percent": cpu, "autostart": win::autostart() });
        let _ = address.post("/api/desktop/shell/report", body);
    }
}
