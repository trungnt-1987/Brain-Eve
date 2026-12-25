// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! The one window: what it may show, how it opens, closes and rests.

use crate::kept::{self, Bounds, Close};
use crate::{leave, open, order, quit, tell, text, win, Eve};
use serde_json::json;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering::SeqCst};
use std::sync::Arc;
use std::time::Duration;
use tauri::webview::{DownloadEvent, NewWindowResponse, PageLoadEvent};
use tauri::window::Color;
use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, Theme, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};
use webview2_com::Microsoft::Web::WebView2::Win32::{
    ICoreWebView2_19, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL,
};
use windows::core::Interface;
use windows::Win32::UI::WindowsAndMessaging::GetForegroundWindow;

const WORD: &str = "eve-window";
/// Labels of the windows that show one file.
const VIEW: &str = "xem-";
/// Eve's own waiting and error pages, inside the program.
const HERE: &str = "http://tauri.localhost/";

pub fn get(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

/// An address of the server that runs now.
fn own(app: &AppHandle, url: &Url) -> bool {
    let port = app.state::<Eve>().address.lock().unwrap().as_ref().map(|a| a.port);
    url.scheme() == "http" && url.host_str() == Some("127.0.0.1") && port.is_some() && url.port() == port
}

/// Whether the address stays in the window; everything else goes to the user's browser.
fn stays(app: &AppHandle, url: &Url) -> bool {
    if url.scheme() == WORD {
        order(app, url.path());
        return false;
    }
    if own(app, url) || url.as_str().starts_with(HERE) || url.as_str() == "about:blank" {
        return true;
    }
    win::open_address(url);
    false
}

pub fn make(app: &AppHandle) -> tauri::Result<()> {
    let (going, opening) = (app.clone(), app.clone());
    // Until the user picks a language on the page: the one of the setup.
    let language = if app.state::<Eve>().english() { "en" } else { "vi" };
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("EveBrain")
        .inner_size(1200.0, 800.0)
        .min_inner_size(400.0, 560.0)
        .center()
        .visible(false)
        .decorations(false) // Eve's top bar is the title bar
        .shadow(true)
        .zoom_hotkeys_enabled(true)
        .general_autofill_enabled(false)
        .devtools(false)
        .disable_drag_drop_handler() // files are dropped on the page itself
        .initialization_script(format!("window.__EVE_DESKTOP__ = true; window.__EVE_LANG__ = '{language}';"))
        .on_navigation(move |url| stays(&going, url))
        .on_new_window(move |url, _| {
            if url.scheme() == WORD {
                order(&opening, url.path());
            } else if !own(&opening, &url) {
                win::open_address(&url);
            } else if url.path().starts_with("/api/") {
                view(&opening, url);
            } else {
                let query = url.query().map_or(String::new(), |q| format!("?{q}"));
                open(&opening, &format!("{}{query}", url.path()));
            }
            NewWindowResponse::Deny
        })
        .on_page_load(|window, load| {
            let app = window.app_handle();
            let own_page = load.url().as_str().starts_with(HERE);
            match load.event() {
                PageLoadEvent::Started => app.state::<Eve>().page_ready.store(false, SeqCst),
                PageLoadEvent::Finished => {
                    if own_page {
                        fill(app);
                    }
                    if !app.state::<Eve>().shown.swap(true, SeqCst) {
                        show(app);
                    }
                }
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
    Ok(())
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

/// A file or a picture of Eve in a window of its own, like a browser's new tab. The user's
/// browser could not show it: it has no session, and must not get one.
fn view(app: &AppHandle, url: Url) {
    static NUMBER: AtomicU32 = AtomicU32::new(0);
    let app = app.clone();
    // Not on the window's own thread: making a window there while it handles this one hangs.
    std::thread::spawn(move || {
        let label = format!("{VIEW}{}", NUMBER.fetch_add(1, SeqCst));
        let (inside, main) = (app.clone(), app.clone());
        // Something is on show here. A file that is only to be saved never gets that far.
        let shows = Arc::new(AtomicBool::new(false));
        let showing = shows.clone();
        let made = WebviewWindowBuilder::new(&app, &label, WebviewUrl::External(url))
            .title("EveBrain")
            .inner_size(980.0, 720.0)
            .center()
            .general_autofill_enabled(false)
            .devtools(false)
            .on_navigation(move |url| {
                let stays = own(&inside, url) && url.path().starts_with("/api/");
                if !stays && !own(&inside, url) {
                    win::open_address(url);
                }
                stays || url.as_str() == "about:blank"
            })
            .on_new_window(|url, _| {
                win::open_address(&url);
                NewWindowResponse::Deny
            })
            .on_page_load(move |_, load| {
                if load.url().scheme() != "about" {
                    showing.store(true, SeqCst);
                }
            })
            .on_download(move |view, event| {
                if shows.load(SeqCst) {
                    return true; // "Save picture as", or the save button of a PDF
                }
                // Not something to look at: the main window saves it, this one is not needed.
                if let DownloadEvent::Requested { url, .. } = event {
                    let (main, label) = (main.clone(), view.label().to_owned());
                    // Not in here: a window that closes before it has answered leaves this
                    // question open, and the main window then waits for it at its next page.
                    std::thread::spawn(move || {
                        std::thread::sleep(Duration::from_millis(300));
                        save(&main, &url);
                        if let Some(window) = main.get_webview_window(&label) {
                            let _ = window.close();
                        }
                    });
                }
                false
            })
            .build();
        if let Ok(window) = made {
            let _ = window.set_focus();
        }
    });
}

/// The main window saves this file of Eve, with the web view's own list of downloads. Not by
/// going there: the page would count as leaving until the file is complete.
fn save(app: &AppHandle, url: &Url) {
    let Some(window) = get(app).filter(|_| own(app, url)) else { return };
    let address = json!(url.as_str());
    let _ = window.eval(format!(
        "{{ const link = document.createElement('a'); link.href = {address}; link.download = ''; \
         document.body.append(link); link.click(); link.remove(); }}"
    ));
}

/// Eve is locked: what these windows show is part of what the lock covers.
pub fn close_views(app: &AppHandle) {
    for (label, window) in app.webview_windows() {
        if label.starts_with(VIEW) {
            let _ = window.close();
        }
    }
}

/// Remember the place; rest while minimized, and wake up when that ends: the taskbar and
/// Alt+Tab bring the window back without asking this program.
fn moved(app: &AppHandle) {
    let Some(window) = get(app) else { return };
    if window.is_minimized().unwrap_or(false) {
        return rest(&window, true);
    }
    if !window.is_visible().unwrap_or(false) {
        return;
    }
    rest(&window, false);
    let maximized = window.is_maximized().unwrap_or(false);
    let place = window.outer_position().ok().zip(window.inner_size().ok());
    let eve = app.state::<Eve>();
    let mut kept = eve.kept.lock().unwrap();
    match (&mut kept.bounds, place) {
        (Some(bounds), _) if maximized => bounds.maximized = true,
        (bounds, Some((at, size))) => {
            *bounds = Some(Bounds { x: at.x, y: at.y, width: size.width, height: size.height, maximized });
        }
        _ => {}
    }
}

/// While nobody sees the page it draws nothing and gives back what memory it can.
fn rest(window: &WebviewWindow, on: bool) {
    if window.state::<Eve>().resting.swap(on, SeqCst) == on {
        return;
    }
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
    eve.shown.store(true, SeqCst);
    eve.asked.store(false, SeqCst);
    rest(&window, false);
    let _ = window.unminimize();
    let _ = window.show();
    let _ = window.set_focus();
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

/// Close to the icon next to the clock.
pub fn to_tray(app: &AppHandle) {
    put_away(app);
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
        Close::Quit => leave(app),
        Close::Ask if eve.page_ready.load(SeqCst) && !eve.asked.swap(true, SeqCst) => {
            tell(app, json!({ "kind": "close" }));
        }
        Close::Ask | Close::Tray => to_tray(app),
    }
}

/// Whether the window is on the screen or in the taskbar, not only in the tray.
pub fn visible(app: &AppHandle) -> bool {
    get(app).is_some_and(|window| window.is_visible().unwrap_or(false))
}

/// The user looks at Eve right now: its own page shows what is new.
pub fn in_front(app: &AppHandle) -> bool {
    get(app).and_then(|w| w.hwnd().ok()).is_some_and(|mine| unsafe { GetForegroundWindow() } == mine)
}

pub fn go(app: &AppHandle, address: &str) {
    // The server may be ready before the window is made.
    for _ in 0..600 {
        if let (Some(window), Ok(url)) = (get(app), address.parse()) {
            let _ = window.navigate(url);
            return;
        }
        std::thread::sleep(Duration::from_millis(50));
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
    let refused = eve.refused.lock().unwrap().clone();
    let (english, state) = (eve.english(), if refused.is_null() { kept::start_state(&eve.home) } else { refused });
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
           if ({english}) for (const e of document.querySelectorAll('[data-en]')) {{ \
             e.title = e.dataset.en; e.setAttribute('aria-label', e.dataset.en); \
           }} \
         }}",
        if english { "en" } else { "vi" },
        json!(line)
    ));
}
