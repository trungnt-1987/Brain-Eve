// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Eve's server as a child process, inside a Job Object: whatever way this program ends, even
//! killed from Task Manager, Windows ends the server and everything it started.

use crate::job::Job;
use crate::kept::Level;
use std::io::{self, PipeReader, Read, Write};
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::time::{Duration, Instant};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
/// How long the server gets to end its work (it waits 3 seconds for open requests).
const POLITE: Duration = Duration::from_secs(8);
const LOG_SIZE: u64 = 5 * 1024 * 1024;

pub struct Core {
    child: Child,
    /// Holds the server's life: closed, the server stops by itself.
    pipe: Option<ChildStdin>,
    pub job: Job,
}

impl Core {
    /// Start `eve desktop` and hand it the key. `port`: the one it had last time, or 0; the
    /// server takes its address itself and writes the number to `start.json`.
    /// `restore`: put the newest backup in place first.
    pub fn start(home: &Path, key: &str, port: u16, level: Level, restore: bool) -> io::Result<Self> {
        let exe = std::env::current_exe()?;
        let root = exe.parent().ok_or_else(|| io::Error::other("no folder"))?;
        let job = Job::new(level)?;
        let (output, input) = io::pipe()?;
        let mut command = Command::new(root.join("python").join("python.exe"));
        command
            .args(["-X", "utf8", "-I", "-m", "eve", "desktop", "--home"])
            .arg(home)
            .arg("--app")
            .arg(root)
            .args(["--port", &port.to_string()])
            .current_dir(root)
            .stdin(Stdio::piped())
            .stdout(input.try_clone()?)
            .stderr(input)
            .creation_flags(CREATE_NO_WINDOW);
        if restore {
            command.arg("--restore-latest");
        }
        let mut child = command.spawn()?;
        drop(command); // and with it our end of the output pipe
        keep_log(output, home.join("logs"));
        // The server does nothing before it has the key: all it starts lands in the job.
        let ready = job.add(&child).and_then(|()| {
            let mut pipe = child.stdin.take().ok_or_else(|| io::Error::other("no input"))?;
            writeln!(pipe, "{key}")?;
            Ok(pipe)
        });
        match ready {
            Ok(pipe) => Ok(Self { child, pipe: Some(pipe), job }),
            Err(error) => {
                let _ = child.kill();
                Err(error)
            }
        }
    }

    /// `None` while the server runs, then its exit code.
    pub fn ended(&mut self) -> Option<i32> {
        match self.child.try_wait() {
            Ok(None) => None,
            Ok(Some(status)) => Some(status.code().unwrap_or(-1)),
            Err(_) => Some(-1),
        }
    }

    /// Ask the server to end, and end it when it does not.
    pub fn stop(mut self) {
        self.pipe.take();
        let until = Instant::now() + POLITE;
        while self.ended().is_none() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(50));
        }
        // Closing the job then ends whatever is left.
    }
}

/// Write what the server prints to `logs\eve.log`, two files of at most 5 MB. The folder is
/// the server's to make, so the first lines wait for it.
fn keep_log(mut output: PipeReader, folder: PathBuf) {
    std::thread::spawn(move || {
        let path = folder.join("eve.log");
        let mut waiting: Vec<u8> = Vec::new();
        let mut file: Option<(std::fs::File, u64)> = None;
        let mut piece = [0u8; 8192];
        while let Ok(size @ 1..) = output.read(&mut piece) {
            waiting.extend_from_slice(&piece[..size]);
            if file.as_ref().is_some_and(|(_, written)| *written > LOG_SIZE) {
                file = None;
            }
            if file.is_none() && folder.is_dir() {
                if std::fs::metadata(&path).is_ok_and(|m| m.len() > LOG_SIZE) {
                    let _ = std::fs::rename(&path, folder.join("eve.1.log"));
                }
                let opened = std::fs::OpenOptions::new().create(true).append(true).open(&path);
                file = opened.ok().map(|f| {
                    let written = f.metadata().map_or(0, |m| m.len());
                    (f, written)
                });
            }
            if let Some((out, written)) = &mut file {
                if out.write_all(&waiting).is_ok() {
                    *written += waiting.len() as u64;
                }
                waiting.clear();
            } else if waiting.len() > 256 * 1024 {
                waiting.clear();
            }
        }
    });
}
