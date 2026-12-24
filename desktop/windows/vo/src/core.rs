// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Eve's server as a child process, inside a Job Object: whatever way this program ends, even
//! killed from Task Manager, Windows ends the server and everything it started.

use std::io::{self, Read, Write};
use std::net::{Ipv4Addr, SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

pub struct Core {
    child: Child,
    #[cfg(windows)]
    _job: job::Job,
}

/// Eve's folder sits in the user's own, outside the package: Windows deletes a package's own
/// data folder when the app is removed. Data goes in `data`, keys next to it in `keys`.
fn home_dir() -> io::Result<PathBuf> {
    let home = std::env::var_os("USERPROFILE")
        .or_else(|| std::env::var_os("HOME"))
        .ok_or_else(|| io::Error::other("no user folder"))?;
    Ok(Path::new(&home).join("Eve Brain"))
}

pub fn free_port() -> io::Result<u16> {
    Ok(TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?.local_addr()?.port())
}

fn eve(root: &Path, data: &Path, args: &[&str]) -> io::Result<Command> {
    let log = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(data.join("eve.log"))?;
    let mut command = Command::new(root.join("python").join("python.exe"));
    command
        .args(["-X", "utf8", "-m", "eve"])
        .args(args)
        .current_dir(data)
        .env("PYTHONNOUSERSITE", "1")
        .env("PYTHONDONTWRITEBYTECODE", "1") // the package folder is read-only
        .env("EVE_DATA_DIR", data)
        .env("EVE_WEB_DIR", root.join("web"))
        .stdin(Stdio::null())
        .stdout(log.try_clone()?)
        .stderr(log);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    Ok(command)
}

impl Core {
    pub fn start(port: u16) -> io::Result<Self> {
        let exe = std::env::current_exe()?;
        let root = exe.parent().ok_or_else(|| io::Error::other("no folder"))?;
        let home = home_dir()?;
        let data = home.join("data");
        std::fs::create_dir_all(&data)?;
        #[cfg(windows)]
        let job = job::Job::new()?;
        if !home.join("keys").join("master.key").exists() {
            eve(root, &data, &["keys", "init"])?.status()?;
        }
        eve(root, &data, &["db", "upgrade"])?.status()?;
        let child = eve(root, &data, &["serve", "--host", "127.0.0.1", "--port", &port.to_string()])?
            .spawn()?;
        #[cfg(windows)]
        job.add(&child)?;
        Ok(Self {
            child,
            #[cfg(windows)]
            _job: job,
        })
    }
}

impl Drop for Core {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        // Closing the job then ends whatever the server had started.
    }
}

fn healthy(port: u16) -> io::Result<bool> {
    let address = SocketAddr::from((Ipv4Addr::LOCALHOST, port));
    let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(500))?;
    stream.set_read_timeout(Some(Duration::from_secs(2)))?;
    write!(stream, "GET /api/health HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n")?;
    let mut head = [0u8; 12];
    stream.read_exact(&mut head)?;
    Ok(head.ends_with(b"200"))
}

pub fn wait_ready(port: u16, limit: Duration) -> bool {
    let until = Instant::now() + limit;
    while Instant::now() < until {
        if healthy(port).unwrap_or(false) {
            return true;
        }
        std::thread::sleep(Duration::from_millis(150));
    }
    false
}

#[cfg(windows)]
mod job {
    use std::io;
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use windows_sys::Win32::Foundation::{CloseHandle, HANDLE};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_JOB_MEMORY,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    /// Most memory Eve and everything it starts may use together (trial value).
    const MEMORY: usize = 4 * 1024 * 1024 * 1024;

    pub struct Job(HANDLE);

    // The handle is only closed, once, by whoever owns the Job.
    unsafe impl Send for Job {}

    impl Job {
        pub fn new() -> io::Result<Self> {
            unsafe {
                let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
                if handle.is_null() {
                    return Err(io::Error::last_os_error());
                }
                let job = Self(handle);
                let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
                limits.BasicLimitInformation.LimitFlags =
                    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_JOB_MEMORY;
                limits.JobMemoryLimit = MEMORY;
                let set = SetInformationJobObject(
                    handle,
                    JobObjectExtendedLimitInformation,
                    (&raw const limits).cast(),
                    size_of_val(&limits) as u32,
                );
                if set == 0 {
                    return Err(io::Error::last_os_error());
                }
                Ok(job)
            }
        }

        pub fn add(&self, child: &Child) -> io::Result<()> {
            let done = unsafe { AssignProcessToJobObject(self.0, child.as_raw_handle() as HANDLE) };
            if done == 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(())
        }
    }

    impl Drop for Job {
        fn drop(&mut self) {
            unsafe { CloseHandle(self.0) };
        }
    }
}
