// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Small files in the "Eve Brain" folder: what the window remembers for itself (`window.json`)
//! and what the server wrote for it (`windows.json`, `start.json`). A missing or damaged file
//! counts as the defaults.

use serde_json::{json, Value};
use std::io;
use std::net::{Ipv4Addr, TcpListener};
use std::path::{Path, PathBuf};

/// Eve's folder sits in the user's own, outside the package: Windows deletes a package's own
/// data folder when the app is removed.
pub fn home() -> io::Result<PathBuf> {
    std::env::var_os("USERPROFILE")
        .map(|user| Path::new(&user).join("Eve Brain"))
        .ok_or_else(|| io::Error::other("no user folder"))
}

fn read(path: &Path) -> Value {
    std::fs::read(path)
        .ok()
        .and_then(|text| serde_json::from_slice(&text).ok())
        .unwrap_or(Value::Null)
}

/// Position in physical pixels, and whether the window filled the screen.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Bounds {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
    pub maximized: bool,
}

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Kept {
    /// The same port every time: the page's own storage belongs to its address.
    pub port: Option<u16>,
    pub bounds: Option<Bounds>,
    pub english: bool,
}

impl Kept {
    pub fn load(home: &Path) -> Self {
        let value = read(&home.join("window.json"));
        let number = |name: &str| value["bounds"][name].as_i64();
        let bounds = (|| {
            Some(Bounds {
                x: i32::try_from(number("x")?).ok()?,
                y: i32::try_from(number("y")?).ok()?,
                width: u32::try_from(number("width")?).ok()?,
                height: u32::try_from(number("height")?).ok()?,
                maximized: value["bounds"]["maximized"].as_bool()?,
            })
        })();
        Self {
            port: value["port"].as_u64().and_then(|p| u16::try_from(p).ok()).filter(|p| *p >= 1024),
            bounds,
            english: value["language"] == "en",
        }
    }

    /// Only into a folder that exists: the server makes it, for this Windows account alone.
    pub fn save(&self, home: &Path) {
        let bounds = self.bounds.map(|b| {
            json!({"x": b.x, "y": b.y, "width": b.width, "height": b.height, "maximized": b.maximized})
        });
        let value = json!({
            "port": self.port,
            "bounds": bounds,
            "language": if self.english { "en" } else { "vi" },
        });
        let draft = home.join(".window.json.tmp");
        if std::fs::write(&draft, value.to_string()).is_ok() {
            let _ = std::fs::rename(draft, home.join("window.json"));
        }
    }
}

/// The remembered port when nobody else took it, or a free one.
pub fn port(wanted: Option<u16>) -> io::Result<u16> {
    if let Some(port) = wanted {
        if TcpListener::bind((Ipv4Addr::LOCALHOST, port)).is_ok() {
            return Ok(port);
        }
    }
    Ok(TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?.local_addr()?.port())
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Close {
    Ask,
    Tray,
    Quit,
}

/// How much of the computer Eve may use ("Mức dùng máy").
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Level {
    Save,
    Balanced,
    Strong,
}

impl Level {
    /// Most memory Eve and everything it starts may use together. Same numbers as the server's.
    pub fn memory(self) -> usize {
        1024 * 1024
            * match self {
                Self::Save => 1024,
                Self::Balanced => 2048,
                Self::Strong => 4096,
            }
    }
}

pub fn settings(home: &Path) -> (Close, Level) {
    let value = read(&home.join("windows.json"));
    let close = match value["close"].as_str() {
        Some("tray") => Close::Tray,
        Some("quit") => Close::Quit,
        _ => Close::Ask,
    };
    let level = match value["level"].as_str() {
        Some("save") => Level::Save,
        Some("strong") => Level::Strong,
        _ => Level::Balanced,
    };
    (close, level)
}

/// How far the server's start came, and why it ended.
pub fn start_state(home: &Path) -> Value {
    read(&home.join("start.json"))
}

pub fn forget_start(home: &Path) {
    let _ = std::fs::remove_file(home.join("start.json"));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_is_kept_comes_back() {
        let home = std::env::temp_dir().join(format!("eve-kept-{}", std::process::id()));
        std::fs::create_dir_all(&home).unwrap();
        assert_eq!(Kept::load(&home), Kept::default());
        assert_eq!(settings(&home), (Close::Ask, Level::Balanced));
        let kept = Kept {
            port: Some(50123),
            bounds: Some(Bounds { x: -8, y: 20, width: 1200, height: 800, maximized: true }),
            english: true,
        };
        kept.save(&home);
        assert_eq!(Kept::load(&home), kept);
        std::fs::write(home.join("window.json"), "{\"port\": 80, \"bounds\": 5").unwrap();
        assert_eq!(Kept::load(&home), Kept::default());
        std::fs::write(home.join("windows.json"), r#"{"close": "quit", "level": "save"}"#).unwrap();
        assert_eq!(settings(&home), (Close::Quit, Level::Save));
        std::fs::remove_dir_all(&home).unwrap();
    }

    #[test]
    fn a_taken_port_is_left_alone() {
        let taken = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).unwrap();
        let number = taken.local_addr().unwrap().port();
        assert_ne!(port(Some(number)).unwrap(), number);
        drop(taken);
        assert_eq!(port(Some(number)).unwrap(), number);
    }
}
