// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Starts Eve's server, watches it, starts it again when it ends by itself and says why when
//! that does not help. Also listens to what the server wants from the window.

use crate::core::Core;
use crate::http::Address;
use crate::win::{self, Notice};
use crate::{aside, kept, open, reg, window, Eve};
use serde_json::{json, Value};
use std::io;
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::Command;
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

/// The setup of a newer Eve, in `updates` of the data folder.
const SETUP: &str = "EveBrain-Setup.exe";
/// Where the setup writes down why an update did not work.
const UPDATE_CODE: &str = "UpdateCode";
const BELOW_NORMAL_PRIORITY: u32 = 0x0000_4000;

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
    loop {
        let began = Instant::now();
        let end = run_once(app, restore).unwrap_or(End::Failed);
        *eve.address.lock().unwrap() = None;
        eve.core.lock().unwrap().take();
        restore = false;
        if eve.quitting.load(SeqCst) {
            return;
        }
        match end {
            End::Restart => {
                failures = 0;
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
        failures = 0;
        kept::forget_start(&eve.home);
        window::go_here(app, false);
    }
}

/// One life of the server, from start to end.
fn run_once(app: &AppHandle, restore: bool) -> io::Result<End> {
    let eve = app.state::<Eve>();
    let refused = check_home(&eve.home);
    eve.refused.lock().unwrap().clone_from(&refused);
    if !refused.is_null() {
        return Ok(End::Cannot);
    }
    let (wanted, key) = (eve.kept.lock().unwrap().port.unwrap_or(0), win::random_key()?);
    kept::forget_start(&eve.home);
    let core = Core::start(&eve.home, &key, wanted, kept::settings(&eve.home).1, restore)?;
    *eve.core.lock().unwrap() = Some(core);

    let address = match wait_ready(app) {
        Ok(port) => Address { port, key },
        Err(end) => return Ok(end),
    };
    *eve.address.lock().unwrap() = Some(address.clone());
    {
        let mut kept = eve.kept.lock().unwrap();
        kept.port = Some(address.port);
        kept.save(&eve.home);
    }
    if let Some(core) = eve.core.lock().unwrap().as_ref() {
        core.job.used(); // the processor time of the start does not count as use
    }
    // Every start of the server ends the page's session: it is opened again with a new ticket.
    while !sign_in(app) {
        if let Some(end) = ended(&eve) {
            return Ok(end);
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    if !eve.updating.load(SeqCst) {
        // The setup had ended the Eve before this one and could not put the new one in place.
        if let Some(code) = reg::text(reg::EVE, UPDATE_CODE).and_then(|code| code.parse().ok()) {
            aside(app, move |_, eve| say_update_ended(eve, code));
        }
    }
    Ok(listen(app, &address))
}

/// The data folder: there, ours and closed to other accounts, before anything is read from it or
/// written to it. Null when all is well, or else why not.
fn check_home(home: &Path) -> Value {
    let reason = if home.ancestors().last().is_some_and(|disk| !disk.exists()) {
        "away"
    } else if thu_muc::close(home).is_ok_and(|code| code == thu_muc::FINE) {
        return Value::Null;
    } else {
        "private"
    };
    json!({ "phase": "failed", "reason": reason, "home": home })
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
            Some("disk" | "private" | "key" | "newer" | "no_backup") => End::Cannot,
            _ => End::Failed,
        },
        _ => End::Failed,
    })
}

/// The port of the ready server. It holds that address since before it wrote the number down in
/// a folder only this Windows account can open: nothing asks, or shows the key to, a program
/// that merely stands there.
fn wait_ready(app: &AppHandle) -> Result<u16, End> {
    let eve = app.state::<Eve>();
    let (mut until, mut shown) = (Instant::now() + START, String::new());
    loop {
        if let Some(end) = ended(&eve) {
            return Err(end);
        }
        let state = kept::start_state(&eve.home);
        let phase = state["phase"].as_str().unwrap_or("");
        if phase != shown {
            phase.clone_into(&mut shown);
            window::fill(app);
        }
        match phase {
            "serving" => return state["port"].as_u64().and_then(|p| u16::try_from(p).ok()).ok_or(End::Failed),
            "backup" | "upgrade" | "restore" => until = Instant::now() + START,
            _ => {}
        }
        if Instant::now() > until {
            return Err(End::Failed);
        }
        std::thread::sleep(Duration::from_millis(80));
    }
}

/// Open Eve in the window, signed in, with a ticket that works once.
pub fn sign_in(app: &AppHandle) -> bool {
    let address = app.state::<Eve>().address.lock().unwrap().clone();
    let Some(address) = address else { return false };
    let path = address
        .post("/api/desktop/shell/ticket", json!({}))
        .ok()
        .and_then(|answer| answer.body["path"].as_str().map(str::to_owned));
    let Some(path) = path.filter(|p| p.starts_with("/api/desktop/open?")) else { return false };
    window::go(app, &format!("http://127.0.0.1:{}{path}", address.port));
    true
}

/// Wait for what the server wants from the window, until the server ends.
fn listen(app: &AppHandle, address: &Address) -> End {
    let eve = app.state::<Eve>();
    let (mut last, mut heard) = (0, Instant::now());
    loop {
        // Asked first: the address of a server that ended may belong to another program now.
        if let Some(end) = ended(&eve) {
            return end;
        }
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
        "update" if word("file") == SETUP => update(app, event["night"] == true),
        "settings" => {
            let level = kept::settings(&eve.home).1;
            if let Some(core) = eve.core.lock().unwrap().as_ref() {
                let _ = core.job.change(level);
            }
        }
        "show" => win::open_folder(&if word("what") == "log" { eve.home.join("logs") } else { eve.home.clone() }),
        _ => {}
    }
}

/// Run the setup the server downloaded and checked. It unpacks next to this program while Eve
/// goes on, then asks this program to end and starts the new one. When it returns to a program
/// that still runs, it did not work: the server hears why.
/// `night`: nobody is there to answer it.
fn update(app: &AppHandle, night: bool) {
    aside(app, move |app, eve| {
        if eve.updating.swap(true, SeqCst) {
            return;
        }
        let mut setup = Command::new(eve.home.join("updates").join(SETUP));
        setup.args(["/S", "/UPDATE"]).current_dir(std::env::temp_dir()).creation_flags(BELOW_NORMAL_PRIORITY);
        if !window::visible(app) {
            setup.arg("/TRAY");
        }
        if night {
            setup.arg("/NIGHT");
        }
        let code = setup.status().ok().and_then(|status| status.code()).unwrap_or(-1);
        // The setup knows more than NSIS lets it say with its exit code.
        let code = reg::text(reg::EVE, UPDATE_CODE).and_then(|code| code.parse().ok()).unwrap_or(code);
        eve.updating.store(false, SeqCst);
        if !eve.quitting.load(SeqCst) {
            say_update_ended(eve, code);
        }
    });
}

/// To the server that runs now: it may have started again while the setup ran.
fn say_update_ended(eve: &Eve, code: i32) {
    for _ in 0..180 {
        let address = eve.address.lock().unwrap().clone();
        let said = address.and_then(|address| address.post("/api/desktop/shell/update", json!({ "code": code })).ok());
        if said.is_some_and(|answer| answer.status == 204) || eve.quitting.load(SeqCst) {
            break;
        }
        std::thread::sleep(Duration::from_secs(1));
    }
    reg::remove(reg::EVE, UPDATE_CODE);
}

fn report(eve: &Eve, address: &Address) {
    let used = eve.core.lock().unwrap().as_ref().map(|core| core.job.used());
    if let Some((memory, cpu)) = used {
        let body = json!({ "memory_mb": memory, "cpu_percent": cpu, "autostart": win::autostart(), "idle_s": win::idle_seconds() });
        let _ = address.post("/api/desktop/shell/report", body);
    }
}
