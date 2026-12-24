// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Eve Brain for Windows (technical trial, stage 0).
//!
//! One window (WebView2), one tray icon and one child process: Eve's server, bound to
//! 127.0.0.1 only. The page Eve serves gets no Tauri command at all, so a script in it can do
//! no more than in a browser. Closing the window hides it; "Thoát hẳn" ends everything.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod core;

use std::sync::Mutex;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, WindowEvent};

struct Running(Mutex<Option<core::Core>>);

fn show(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| show(app)))
        .manage(Running(Mutex::new(None)))
        .setup(|app| {
            let port = core::free_port()?;
            let home = format!("http://127.0.0.1:{port}/");
            let allowed = home.clone();
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
                .title("Eve Brain")
                .inner_size(1200.0, 800.0)
                .min_inner_size(400.0, 560.0)
                // Only Eve itself and the waiting page open inside the window.
                .on_navigation(move |url| {
                    url.as_str().starts_with(&allowed)
                        || url.scheme() == "tauri"
                        || url.host_str() == Some("tauri.localhost")
                })
                .build()?;

            let open = MenuItem::with_id(app, "open", "Mở Eve", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Thoát hẳn", true, None::<&str>)?;
            let line = PredefinedMenuItem::separator(app)?;
            let menu = Menu::with_items(app, &[&open, &line, &quit])?;
            let mut tray = TrayIconBuilder::new()
                .tooltip("Eve Brain")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "open" => show(app),
                    "quit" => app.exit(0),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        show(tray.app_handle());
                    }
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.build(app)?;

            let started = core::Core::start(port)?;
            *app.state::<Running>().0.lock().unwrap() = Some(started);
            std::thread::spawn(move || {
                if core::wait_ready(port, std::time::Duration::from_secs(90)) {
                    if let Ok(url) = home.parse() {
                        let _ = window.navigate(url);
                    }
                }
            });
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .build(tauri::generate_context!())
        .expect("Eve Brain could not start");
    app.run(|app, event| {
        if let RunEvent::Exit = event {
            app.state::<Running>().0.lock().unwrap().take();
        }
    });
}
