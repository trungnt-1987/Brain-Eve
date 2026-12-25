// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! One known file over HTTPS, with the proxy settings of Windows. A cut download goes on.
use std::ffi::c_void;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::windows::fs::OpenOptionsExt;
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::time::Duration;

use windows::core::{w, HSTRING, PCWSTR};
use windows::Win32::Networking::WinHttp::*;
use windows::Win32::Security::Cryptography::*;

const TRIES: u32 = 6;
/// ERROR_HANDLE_DISK_FULL and ERROR_DISK_FULL.
const FULL: [i32; 2] = [39, 112];
/// Others may read the file, nobody may change it (FILE_SHARE_READ).
const READ_ONLY: u32 = 1;

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Problem {
    Network,
    Damaged,
    Full,
    Blocked,
    /// The server answers, but not with the file: a version that was taken back, say.
    Gone,
    Stopped,
}

impl From<io::Error> for Problem {
    fn from(error: io::Error) -> Self {
        match error.raw_os_error() {
            Some(code) if FULL.contains(&code) => Problem::Full,
            _ => Problem::Blocked,
        }
    }
}
impl From<windows::core::Error> for Problem {
    fn from(_: windows::core::Error) -> Self {
        Problem::Network
    }
}

pub struct Wanted {
    pub url: &'static str,
    pub size: u64,
    pub sha256: &'static str,
}

/// Bytes so far, and whether the user wants to stop.
#[derive(Default)]
pub struct Progress {
    pub done: AtomicU64,
    pub stop: AtomicBool,
}

/// The checked file. While it is held nobody can change it.
pub fn fetch(wanted: &Wanted, to: &Path, progress: &Progress) -> Result<File, Problem> {
    // Further than ever counts, not further than last time: a proxy may start from 0 each time.
    let (mut failures, mut furthest) = (0, to.metadata().map_or(0, |about| about.len()));
    loop {
        match more(wanted, to, progress) {
            Ok(()) => break,
            Err(Problem::Network) => {
                let now = to.metadata().map_or(0, |about| about.len());
                failures = if now > furthest { 1 } else { failures + 1 };
                furthest = furthest.max(now);
                if failures >= TRIES {
                    return Err(Problem::Network);
                }
                for _ in 0..failures * 10 {
                    if progress.stop.load(Relaxed) {
                        return Err(Problem::Stopped);
                    }
                    std::thread::sleep(Duration::from_millis(200));
                }
            }
            Err(other) => return Err(other),
        }
    }
    let mut file = OpenOptions::new().read(true).share_mode(READ_ONLY).open(to)?;
    if file.metadata()?.len() == wanted.size && sha256(&mut file)?.eq_ignore_ascii_case(wanted.sha256) {
        return Ok(file);
    }
    drop(file);
    let _ = fs::remove_file(to);
    Err(Problem::Damaged)
}

/// What is still missing, in one go.
fn more(wanted: &Wanted, to: &Path, progress: &Progress) -> Result<(), Problem> {
    let mut have = to.metadata().map_or(0, |about| about.len());
    if have > wanted.size {
        fs::remove_file(to)?;
        have = 0;
    }
    progress.done.store(have, Relaxed);
    if have == wanted.size {
        return Ok(());
    }
    let (secure, host, port, path) = parts(wanted.url).ok_or(Problem::Network)?;
    // SAFETY: every handle is checked and closed by `Handle`; the buffers outlive the calls.
    unsafe {
        let session = Handle::new(WinHttpOpen(w!("Eve Brain"), WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, PCWSTR::null(), PCWSTR::null(), 0))?;
        WinHttpSetTimeouts(session.0, 15_000, 15_000, 30_000, 30_000)?;
        let server = Handle::new(WinHttpConnect(session.0, &HSTRING::from(host), port, 0))?;
        let flags = if secure { WINHTTP_FLAG_SECURE } else { WINHTTP_OPEN_REQUEST_FLAGS(0) };
        let request = Handle::new(WinHttpOpenRequest(server.0, w!("GET"), &HSTRING::from(path), PCWSTR::null(), PCWSTR::null(), std::ptr::null(), flags))?;
        let range: Vec<u16> = format!("Range: bytes={have}-").encode_utf16().collect();
        WinHttpSendRequest(request.0, (have > 0).then_some(&range[..]), None, 0, 0, 0)?;
        WinHttpReceiveResponse(request.0, std::ptr::null_mut())?;
        let (mut status, mut length) = (0u32, 4u32);
        WinHttpQueryHeaders(
            request.0,
            WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
            PCWSTR::null(),
            Some((&raw mut status).cast()),
            &mut length,
            std::ptr::null_mut(),
        )?;
        let mut file = match status {
            206 if have > 0 => OpenOptions::new().append(true).open(to)?,
            200 => {
                have = 0;
                File::create(to)?
            }
            403 | 404 | 410 => return Err(Problem::Gone),
            _ => return Err(Problem::Network),
        };
        let mut piece = vec![0u8; 256 * 1024];
        while have < wanted.size {
            if progress.stop.load(Relaxed) {
                return Err(Problem::Stopped);
            }
            let mut got = 0u32;
            WinHttpReadData(request.0, piece.as_mut_ptr().cast(), piece.len() as u32, &mut got)?;
            if got == 0 {
                return Err(Problem::Network);
            }
            file.write_all(&piece[..got as usize])?;
            have += u64::from(got);
            progress.done.store(have.min(wanted.size), Relaxed);
        }
    }
    Ok(())
}

/// `https://host/path`; `http://host:port/path` is for the trial only and as safe, because the
/// file is known.
fn parts(url: &str) -> Option<(bool, &str, u16, &str)> {
    let (secure, rest) = match url.strip_prefix("https://") {
        Some(rest) => (true, rest),
        None => (false, url.strip_prefix("http://")?),
    };
    let (host, path) = rest.split_at(rest.find('/')?);
    let (host, port) = match host.split_once(':') {
        Some((host, port)) => (host, port.parse().ok()?),
        None => (host, if secure { 443 } else { 80 }),
    };
    Some((secure, host, port, path))
}

struct Handle(*mut c_void);
impl Handle {
    fn new(raw: *mut c_void) -> Result<Self, Problem> {
        if raw.is_null() {
            Err(Problem::Network)
        } else {
            Ok(Self(raw))
        }
    }
}
impl Drop for Handle {
    fn drop(&mut self) {
        // SAFETY: made by WinHTTP and closed once.
        let _ = unsafe { WinHttpCloseHandle(self.0) };
    }
}

fn sha256(file: &mut File) -> io::Result<String> {
    let mut hash = BCRYPT_HASH_HANDLE::default();
    let mut out = [0u8; 32];
    let mut piece = vec![0u8; 1 << 20];
    // SAFETY: the buffers outlive the calls and the handle is given back.
    unsafe {
        BCryptCreateHash(BCRYPT_SHA256_ALG_HANDLE, &mut hash, None, None, 0).ok().map_err(io::Error::from)?;
        let done = loop {
            match file.read(&mut piece) {
                Ok(0) => break BCryptFinishHash(hash, &mut out, 0).ok().map_err(io::Error::from),
                Ok(n) => {
                    if let Err(error) = BCryptHashData(hash, &piece[..n], 0).ok() {
                        break Err(error.into());
                    }
                }
                Err(error) => break Err(error),
            }
        };
        let _ = BCryptDestroyHash(hash);
        done?;
    }
    Ok(out.iter().map(|byte| format!("{byte:02x}")).collect())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn addresses() {
        assert_eq!(parts("https://github.com/a/b.exe"), Some((true, "github.com", 443, "/a/b.exe")));
        assert_eq!(parts("http://127.0.0.1:81/b"), Some((false, "127.0.0.1", 81, "/b")));
        assert_eq!(parts("ftp://a/b"), None);
    }

    /// A server that hangs up after 100,000 bytes each time. It goes on where it is asked to, or
    /// not when it does not know how.
    fn serve(data: &'static [u8], goes_on: bool) -> &'static str {
        let server = TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}/a", server.local_addr().unwrap());
        std::thread::spawn(move || {
            for mut client in server.incoming().flatten() {
                let mut asked = vec![0u8; 4096];
                let n = client.read(&mut asked).unwrap_or(0);
                let asked = String::from_utf8_lossy(&asked[..n]).to_lowercase();
                let from: usize = asked.split("bytes=").nth(1).and_then(|rest| rest.split('-').next()?.parse().ok()).filter(|_| goes_on).unwrap_or(0);
                let word = if from > 0 { "206 Partial Content" } else { "200 OK" };
                let _ = write!(client, "HTTP/1.1 {word}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", data.len() - from);
                let _ = client.write_all(&data[from..data.len().min(from + 100_000)]);
            }
        });
        url.leak()
    }

    #[test]
    fn a_cut_download_goes_on_and_only_the_known_file_is_taken() {
        let data: &'static [u8] = vec![7u8; 250_000].leak();
        let url = serve(data, true);
        let to = std::env::temp_dir().join(format!("eve-tai-ve-{}", std::process::id()));
        let _ = fs::remove_file(&to);
        fs::write(&to, data).unwrap();
        let sum = sha256(&mut File::open(&to).unwrap()).unwrap();
        fs::remove_file(&to).unwrap();

        let progress = Progress::default();
        let wanted = Wanted { url, size: 250_000, sha256: sum.leak() };
        let held = fetch(&wanted, &to, &progress).unwrap();
        assert_eq!((held.metadata().unwrap().len(), progress.done.load(Relaxed)), (250_000, 250_000));
        assert!(OpenOptions::new().write(true).open(&to).is_err(), "it can be changed while it is held");
        drop(held);

        let other = Wanted { sha256: "00", ..wanted };
        assert_eq!(fetch(&other, &to, &progress).unwrap_err(), Problem::Damaged);
        assert!(!to.exists());
        progress.stop.store(true, Relaxed);
        assert_eq!(fetch(&other, &to, &progress).unwrap_err(), Problem::Stopped);
        let _ = fs::remove_file(&to);
    }

    #[test]
    fn a_server_that_never_comes_further_is_given_up() {
        let data: &'static [u8] = vec![7u8; 250_000].leak();
        let to = std::env::temp_dir().join(format!("eve-tai-ve-mai-{}", std::process::id()));
        let _ = fs::remove_file(&to);
        let wanted = Wanted { url: serve(data, false), size: 250_000, sha256: "" };
        assert_eq!(fetch(&wanted, &to, &Progress::default()).unwrap_err(), Problem::Network);
        fs::remove_file(&to).unwrap();
    }
}
