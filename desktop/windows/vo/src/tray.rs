// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! The icon next to the clock: Eve keeps working while its window is closed.

use crate::{aside, leave, lock, tell, text, window, Eve};
use serde_json::json;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, Wry};

const ID: &str = "eve";
/// Moving over the icon asks for the numbers, at most this often.
const LOOK: Duration = Duration::from_secs(2);

struct Line {
    item: MenuItem<Wry>,
    looked: Option<Instant>,
}

pub struct Status(Mutex<Line>);

fn menu(app: &AppHandle) -> tauri::Result<(Menu<Wry>, MenuItem<Wry>)> {
    let words = app.state::<Eve>().words();
    let item = |id: &str, name: &str, on: bool| MenuItem::with_id(app, id, name, on, None::<&str>);
    let status = item("status", words.starting, false)?;
    let menu = Menu::with_items(
        app,
        &[
            &status,
            &PredefinedMenuItem::separator(app)?,
            &item("open", words.open, true)?,
            &item("lock", words.lock, true)?,
            &item("settings", words.settings, true)?,
            &PredefinedMenuItem::separator(app)?,
            &item("quit", words.quit, true)?,
        ],
    )?;
    Ok((menu, status))
}

pub fn make(app: &AppHandle) -> tauri::Result<()> {
    let (menu, status) = menu(app)?;
    app.manage(Status(Mutex::new(Line { item: status, looked: None })));
    let mut tray = TrayIconBuilder::with_id(ID)
        .tooltip("EveBrain")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => window::show(app),
            "lock" => lock(app, "user"),
            "settings" => {
                window::show(app);
                tell(app, json!({ "kind": "settings" }));
            }
            "quit" => leave(app),
            _ => {}
        })
        .on_tray_icon_event(|tray, event| match event {
            TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } => {
                window::show(tray.app_handle());
            }
            TrayIconEvent::Enter { .. } => look(tray.app_handle()),
            _ => {}
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    Ok(())
}

/// The language changed.
pub fn rebuild(app: &AppHandle) {
    if let (Some(tray), Ok((menu, status))) = (app.tray_by_id(ID), menu(app)) {
        let _ = tray.set_menu(Some(menu));
        let line = app.state::<Status>();
        *line.0.lock().unwrap() = Line { item: status, looked: None };
    }
}

/// Fresh numbers in the first line, before the menu opens.
fn look(app: &AppHandle) {
    let status = app.state::<Status>();
    let item = {
        let mut line = status.0.lock().unwrap();
        if line.looked.is_some_and(|at| at.elapsed() < LOOK) {
            return;
        }
        line.looked = Some(Instant::now());
        line.item.clone()
    };
    aside(app, move |_, eve| {
        let running = eve.address.lock().unwrap().is_some();
        let used = eve.core.lock().unwrap().as_ref().map(|core| core.job.used());
        let line = match used {
            Some((memory, cpu)) if running => text::running(eve.english(), memory, cpu),
            Some(_) => eve.words().starting.to_owned(),
            None => eve.words().stopped.to_owned(),
        };
        let _ = item.set_text(line);
    });
}
