// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! The one window: what it may show, how it opens, closes and rests.

use crate::kept::{self, Bounds, Close};
use crate::{order, quit, tell, text, win, Eve};
use serde_json::json;
use std::sync::atomic::Ordering::SeqCst;
use tauri::webview::{NewWindowResponse, PageLoadEvent};
use tauri::window::Color;
use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, Theme, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};
use webview2_com::Microsoft::Web::WebView2::Win32::{
    ICoreWebView2_19, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL,
};
use windows::core::Interface;
use windows::Win32::UI::WindowsAndMessaging::GetForegroundWindow;

const WORD: &str = "eve-window";
/// Eve's own waiting and error pages, inside the program.
const HERE: &str = "http://tauri.localhost/";

pub fn get(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

/// Whether the address stays in the window; everything else goes to the user's browser.
fn stays(app: &AppHandle, url: &Url) -> bool {
    if url.scheme() == WORD {
        order(app, url.path());
        return false;
    }
    let port = app.state::<Eve>().address.lock().unwrap().as_ref().map(|a| a.port);
    let own = url.scheme() == "http" && url.host_str() == Some("127.0.0.1") && url.port() == port && port.is_some();
    if own || url.as_str().starts_with(HERE) || url.as_str() == "about:blank" {
        return true;
    }
    win::open_address(url);
    false
}

pub fn make(app: &AppHandle) -> tauri::Result<()> {
    let (going, opening) = (app.clone(), app.clone());
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("Eve Brain")
        .inner_size(1200.0, 800.0)
        .min_inner_size(400.0, 560.0)
        .center()
        .visible(false)
        .decorations(false) // Eve's top bar is the title bar
        .shadow(true)
        .zoom_hotkeys_enabled(true)
        .general_autofill_enabled(false)
        .disable_drag_drop_handler() // files are dropped on the page itself
        .initialization_script("window.__EVE_DESKTOP__ = true;")
        .on_navigation(move |url| stays(&going, url))
        .on_new_window(move |url, _| {
            if url.scheme() == WORD {
                order(&opening, url.path());
            } else {
                win::open_address(&url);
            }
            NewWindowResponse::Deny
        })
        .on_page_load(|window, load| {
            let app = window.app_handle();
            let own_page = load.url().as_str().starts_with(HERE);
            match load.event() {
                PageLoadEvent::Started => app.state::<Eve>().page_ready.store(false, SeqCst),
                PageLoadEvent::Finished if own_page => {
                    fill(app);
                    if !app.state::<Eve>().hidden_start.load(SeqCst) && !window.is_visible().unwrap_or(true) {
                        show(app);
                    }
                }
                PageLoadEvent::Finished => {}
            }
        })
        .build()?;
    let color = if window.theme().is_ok_and(|t| t == Theme::Dark) { Color(10, 17, 32, 255) } else { Color(246, 248, 251, 255) };
    let _ = window.set_background_color(Some(color));
    let bounds = app.state::<Eve>().kept.lock().unwrap().bounds;
    if let Some(bounds) = bounds {
        place(&window, bounds);
    }
    let app = app.clone();
    window.on_window_event(move |event| match event {
        WindowEvent::CloseRequested { api, .. } => {
            api.prevent_close();
            close(&app);
        }
        WindowEvent::Resized(_) | WindowEvent::Moved(_) => moved(&app),
        _ => {}
    });
    win::come_back_after_update(app_hidden(&window));
    Ok(())
}

fn app_hidden(window: &WebviewWindow) -> bool {
    window.state::<Eve>().hidden_start.load(SeqCst)
}

/// Where the window was last time, when that place is still on a screen.
fn place(window: &WebviewWindow, bounds: Bounds) {
    let top = (bounds.x + bounds.width as i32 / 2, bounds.y + 20);
    let on_screen = window.available_monitors().is_ok_and(|all| {
        all.iter().any(|m| {
            let (at, size) = (m.position(), m.size());
            (at.x..at.x + size.width as i32).contains(&top.0) && (at.y..at.y + size.height as i32).contains(&top.1)
        })
    });
    if on_screen && bounds.width >= 300 && bounds.height >= 300 {
        let _ = window.set_position(PhysicalPosition::new(bounds.x, bounds.y));
        let _ = window.set_size(PhysicalSize::new(bounds.width, bounds.height));
    }
    if bounds.maximized {
        let _ = window.maximize();
    }
}

/// Remember the place, tell the page about the maximize button, rest while minimized.
fn moved(app: &AppHandle) {
    let Some(window) = get(app) else { return };
    if window.is_minimized().unwrap_or(false) {
        return rest(&window, true);
    }
    if !window.is_visible().unwrap_or(false) {
        return;
    }
    let maximized = window.is_maximized().unwrap_or(false);
    let place = window.outer_position().ok().zip(window.inner_size().ok());
    let eve = app.state::<Eve>();
    let changed = {
        let mut kept = eve.kept.lock().unwrap();
        let before = kept.bounds.is_some_and(|b| b.maximized);
        match (&mut kept.bounds, place) {
            (Some(bounds), _) if maximized => bounds.maximized = true,
            (bounds, Some((at, size))) => {
                *bounds = Some(Bounds { x: at.x, y: at.y, width: size.width, height: size.height, maximized });
            }
            _ => {}
        }
        before != maximized
    };
    if changed && eve.page_ready.load(SeqCst) {
        tell(app, json!({ "kind": "maximized", "on": maximized }));
    }
}

/// While nobody sees the page it draws nothing and gives back what memory it can.
fn rest(window: &WebviewWindow, on: bool) {
    let _ = window.with_webview(move |view| unsafe {
        let controller = view.controller();
        let _ = controller.SetIsVisible(!on);
        if let Ok(page) = controller.CoreWebView2().and_then(|page| page.cast::<ICoreWebView2_19>()) {
            let level = if on { COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW } else { COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL };
            let _ = page.SetMemoryUsageTargetLevel(level);
        }
    });
}

pub fn show(app: &AppHandle) {
    let Some(window) = get(app) else { return };
    let eve = app.state::<Eve>();
    eve.hidden_start.store(false, SeqCst);
    eve.asked.store(false, SeqCst);
    rest(&window, false);
    let _ = window.unminimize();
    let _ = window.show();
    let _ = window.set_focus();
    win::come_back_after_update(false);
}

/// Hide the window and write down where it was.
pub fn put_away(app: &AppHandle) {
    let Some(window) = get(app) else { return };
    let _ = window.hide();
    rest(&window, true);
    let eve = app.state::<Eve>();
    let kept = eve.kept.lock().unwrap().clone();
    kept.save(&eve.home);
}

pub fn minimize(app: &AppHandle) {
    if let Some(window) = get(app) {
        let _ = window.minimize();
    }
}

pub fn maximize(app: &AppHandle) {
    if let Some(window) = get(app) {
        let _ = if window.is_maximized().unwrap_or(false) { window.unmaximize() } else { window.maximize() };
    }
}

/// The X, Alt+F4 or the page's own close button.
pub fn close(app: &AppHandle) {
    let eve = app.state::<Eve>();
    if eve.failed.load(SeqCst) {
        return quit(app);
    }
    match kept::settings(&eve.home).0 {
        Close::Quit => quit(app),
        Close::Ask if eve.page_ready.load(SeqCst) && !eve.asked.swap(true, SeqCst) => {
            tell(app, json!({ "kind": "close" }));
        }
        Close::Ask | Close::Tray => {
            put_away(app);
            win::come_back_after_update(true);
        }
    }
}

/// The user looks at Eve right now: its own page shows what is new.
pub fn in_front(app: &AppHandle) -> bool {
    get(app).and_then(|w| w.hwnd().ok()).is_some_and(|mine| unsafe { GetForegroundWindow() } == mine)
}

pub fn go(app: &AppHandle, address: &str) {
    if let (Some(window), Ok(url)) = (get(app), address.parse()) {
        let _ = window.navigate(url);
    }
}

/// The waiting page, or the one that says why Eve did not start.
pub fn go_here(app: &AppHandle, failed: bool) {
    app.state::<Eve>().failed.store(failed, SeqCst);
    go(app, &format!("{HERE}{}", if failed { "loi.html" } else { "index.html" }));
}

/// Put the words into our own page. It has no script of its own.
pub fn fill(app: &AppHandle) {
    let (Some(window), eve) = (get(app), app.state::<Eve>()) else { return };
    let (english, state) = (eve.english(), kept::start_state(&eve.home));
    let line = if eve.failed.load(SeqCst) {
        text::reason(english, &state)
    } else {
        text::phase(english, state["phase"].as_str().unwrap_or("")).to_owned()
    };
    let _ = window.eval(format!(
        "if (location.origin === 'http://tauri.localhost') {{ \
           document.documentElement.lang = '{}'; \
           const line = document.getElementById('line'); \
           if (line) line.textContent = {}; \
         }}",
        if english { "en" } else { "vi" },
        json!(line)
    ));
}
