// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Microsoft's WebView2 Runtime, which draws the window. Windows 11 has it, and so has Windows 10
//! with its updates; a fresh or shut-off Windows 10 may not. Then Microsoft's small installer is
//! fetched from Microsoft and started, only when the signature says that it is Microsoft's.
use crate::win;
use std::ffi::c_void;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::os::windows::fs::OpenOptionsExt;
use std::os::windows::io::AsRawHandle;
use std::path::Path;
use std::process::Command;
use std::time::{Duration, Instant};
use windows::core::{w, HSTRING, PCWSTR};
use windows::Win32::Foundation::{HANDLE, HWND};
use windows::Win32::Networking::WinHttp::*;
use windows::Win32::Security::Cryptography::{CertGetNameStringW, CERT_NAME_SIMPLE_DISPLAY_TYPE};
use windows::Win32::Security::WinTrust::*;

/// Microsoft's own address for the "Evergreen Bootstrapper". It always leads to the newest one, so
/// there is no fixed SHA-256 to compare with.
pub const ADDRESS: &str = "https://go.microsoft.com/fwlink/p/?LinkId=2124703";
/// It has about 2 MB.
const LARGEST: usize = 20 * 1024 * 1024;
/// For the 2 MB.
const FETCHING: Duration = Duration::from_secs(3 * 60);
/// Microsoft's installer fetches some 200 MB itself. After that nobody waits for it any more.
const INSTALLING: Duration = Duration::from_secs(12 * 60);
/// Others may read the file, nobody may change it (FILE_SHARE_READ).
const READ_ONLY: u32 = 1;

pub fn there() -> bool {
    tauri::webview_version().is_ok()
}

/// Fetch and install it for this user; without `quiet` Microsoft's window shows how far it is.
pub fn install(quiet: bool) -> bool {
    let Ok(key) = win::random_key() else { return false };
    // A new folder: nobody has put a DLL next to the program that runs from it.
    let folder = std::env::temp_dir().join(format!("EveBrain-WebView2-{key}"));
    let _ = fs::create_dir(&folder).and_then(|()| run(&folder.join("MicrosoftEdgeWebview2Setup.exe"), quiet));
    let _ = fs::remove_dir_all(&folder);
    there() // that alone counts: another one may have installed it meanwhile
}

fn run(program: &Path, quiet: bool) -> io::Result<()> {
    let bytes = fetch()?;
    File::create_new(program)?.write_all(&bytes)?;
    // Held until it has ended: what was checked is what runs.
    let held = OpenOptions::new().read(true).share_mode(READ_ONLY).open(program)?;
    if signer(&held, program).as_deref() != Some("Microsoft Corporation") {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "not signed by Microsoft"));
    }
    let mut command = Command::new(program);
    if quiet {
        command.arg("/silent");
    }
    // Not in Eve's own folder: a program that stays would hold it when Eve is updated.
    let mut child = command.arg("/install").current_dir(std::env::temp_dir()).spawn()?;
    let begun = Instant::now();
    while child.try_wait()?.is_none() {
        if begun.elapsed() > INSTALLING {
            return Err(io::ErrorKind::TimedOut.into()); // it may still finish by itself
        }
        std::thread::sleep(Duration::from_millis(300));
    }
    Ok(())
}

struct Handle(*mut c_void);
impl Handle {
    fn new(raw: *mut c_void) -> io::Result<Self> {
        if raw.is_null() {
            return Err(io::Error::last_os_error());
        }
        Ok(Self(raw))
    }
}
impl Drop for Handle {
    fn drop(&mut self) {
        // SAFETY: made by WinHTTP and closed once.
        let _ = unsafe { WinHttpCloseHandle(self.0) };
    }
}

/// With the proxy settings of Windows. WinHTTP follows Microsoft's redirects, never to plain HTTP.
fn fetch() -> io::Result<Vec<u8>> {
    let (host, path) = ADDRESS.strip_prefix("https://").and_then(|rest| rest.split_once('/')).ok_or(io::ErrorKind::InvalidInput)?;
    let mut all = Vec::new();
    // SAFETY: every handle is checked and closed by `Handle`; the buffers outlive the calls.
    unsafe {
        let session = Handle::new(WinHttpOpen(w!("Eve Brain"), WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, PCWSTR::null(), PCWSTR::null(), 0))?;
        WinHttpSetTimeouts(session.0, 15_000, 15_000, 30_000, 30_000)?;
        let server = Handle::new(WinHttpConnect(session.0, &HSTRING::from(host), 443, 0))?;
        let path = HSTRING::from(format!("/{path}"));
        let request = Handle::new(WinHttpOpenRequest(server.0, w!("GET"), &path, PCWSTR::null(), PCWSTR::null(), std::ptr::null(), WINHTTP_FLAG_SECURE))?;
        WinHttpSendRequest(request.0, None, None, 0, 0, 0)?;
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
        if status != 200 {
            return Err(io::Error::other(format!("HTTP {status}")));
        }
        let (mut piece, begun) = (vec![0u8; 64 * 1024], Instant::now());
        loop {
            let mut got = 0u32;
            WinHttpReadData(request.0, piece.as_mut_ptr().cast(), piece.len() as u32, &mut got)?;
            if got == 0 {
                return Ok(all);
            }
            all.extend_from_slice(&piece[..got as usize]);
            if all.len() > LARGEST {
                return Err(io::ErrorKind::FileTooLarge.into());
            }
            if begun.elapsed() > FETCHING {
                return Err(io::ErrorKind::TimedOut.into());
            }
        }
    }
}

/// Whose valid signature a program carries, one that Windows itself trusts; or nothing.
fn signer(file: &File, path: &Path) -> Option<String> {
    let path = HSTRING::from(path.as_os_str());
    let mut about = WINTRUST_FILE_INFO {
        cbStruct: size_of::<WINTRUST_FILE_INFO>() as u32,
        pcwszFilePath: PCWSTR(path.as_ptr()),
        hFile: HANDLE(file.as_raw_handle()),
        ..Default::default()
    };
    let mut asked = WINTRUST_DATA {
        cbStruct: size_of::<WINTRUST_DATA>() as u32,
        dwUIChoice: WTD_UI_NONE,
        fdwRevocationChecks: WTD_REVOKE_NONE,
        dwUnionChoice: WTD_CHOICE_FILE,
        Anonymous: WINTRUST_DATA_0 { pFile: &mut about },
        dwStateAction: WTD_STATEACTION_VERIFY,
        ..Default::default()
    };
    let mut action = WINTRUST_ACTION_GENERIC_VERIFY_V2;
    // SAFETY: `path`, `about` and `asked` outlive the calls; what Windows hands out is only read
    // between the two calls that open and close its state.
    unsafe {
        let trusted = WinVerifyTrust(HWND::default(), &mut action, (&raw mut asked).cast()) == 0;
        let name = if trusted { subject(asked.hWVTStateData) } else { None };
        asked.dwStateAction = WTD_STATEACTION_CLOSE;
        WinVerifyTrust(HWND::default(), &mut action, (&raw mut asked).cast());
        name
    }
}

/// The name in the certificate of the first signature.
unsafe fn subject(state: HANDLE) -> Option<String> {
    let about = WTHelperProvDataFromStateData(state);
    if about.is_null() {
        return None;
    }
    let signer = WTHelperGetProvSignerFromChain(about, 0, false, 0).as_ref()?;
    if signer.csCertChain == 0 {
        return None;
    }
    let certificate = signer.pasCertChain.as_ref()?.pCert;
    let mut name = [0u16; 256];
    let length = CertGetNameStringW(certificate, CERT_NAME_SIMPLE_DISPLAY_TYPE, 0, None, Some(&mut name)) as usize;
    String::from_utf16(name.get(..length.checked_sub(1)?)?).ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_whole_signed_program_has_a_signer() {
        let own = std::env::current_exe().unwrap();
        assert_eq!(signer(&File::open(&own).unwrap(), &own), None);

        let Ok(bytes) = fetch() else {
            return eprintln!("Microsoft was not reached: the rest was not tried"); // no reason to stop a release
        };
        let path = std::env::temp_dir().join(format!("eve-webview2-{}.exe", std::process::id()));
        fs::write(&path, &bytes).unwrap();
        assert_eq!(signer(&File::open(&path).unwrap(), &path).as_deref(), Some("Microsoft Corporation"));

        let mut changed = bytes;
        changed[5000] ^= 1;
        fs::write(&path, &changed).unwrap();
        assert_eq!(signer(&File::open(&path).unwrap(), &path), None);
        fs::remove_file(&path).unwrap();
    }
}
