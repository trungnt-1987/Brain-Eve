// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! Folders for the setup of EveBrain (bo-cai/bo-cai.nsi) and its window. NSIS follows links when
//! it deletes a folder and cannot say who may change one. That matters outside the user's own
//! folder: on a second disk every account of the computer may usually write.
//!
//! look <folder>     may other accounts take this place away or put their own there?
//! make <folder>     a new folder that only this account, Windows and administrators open
//! close <folder>    the same for a folder that may be there already, with what is in it
//! remove <folder>   delete it; a link goes away, what it points to stays
//! mark <shortcut>   write into it whose it is: Windows pins only such a program to the taskbar
//! unpin <shortcut>  take what it starts off the taskbar, before the shortcut is deleted
//!
//! Exit codes: 0 fine, 1 it did not work, 2 a folder above it is open to other accounts,
//! 3 the folder, or for "close" something in it, belongs to another account, or it is a link.
#![cfg(windows)]

use std::io;
use std::os::windows::ffi::OsStrExt;
use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
use std::os::windows::io::AsRawHandle;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;
use windows::core::{h, Interface, HSTRING, PCWSTR, PWSTR};
use windows::Win32::Foundation::{CloseHandle, LocalFree, HANDLE, HLOCAL};
use windows::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, GetSecurityInfo, SetNamedSecurityInfoW,
    SDDL_REVISION_1, SE_FILE_OBJECT,
};
use windows::Win32::Security::{
    GetAce, GetSecurityDescriptorControl, GetSecurityDescriptorDacl, GetTokenInformation, TokenUser, ACCESS_ALLOWED_ACE, ACL,
    DACL_SECURITY_INFORMATION, INHERIT_ONLY_ACE, OWNER_SECURITY_INFORMATION, PROTECTED_DACL_SECURITY_INFORMATION,
    PSECURITY_DESCRIPTOR, PSID, SECURITY_ATTRIBUTES, SE_DACL_PROTECTED, TOKEN_QUERY, TOKEN_USER,
};
use windows::Win32::Storage::FileSystem::{
    CreateDirectoryW, DELETE, FILE_ATTRIBUTE_REPARSE_POINT, FILE_DELETE_CHILD, FILE_FLAG_BACKUP_SEMANTICS,
    FILE_FLAG_OPEN_REPARSE_POINT, READ_CONTROL, WRITE_DAC, WRITE_OWNER,
};
use windows::Win32::Storage::EnhancedStorage::PKEY_AppUserModel_ID;
use windows::Win32::System::Com::{
    CoCreateInstance, CoInitializeEx, IPersistFile, StructuredStorage::PROPVARIANT, CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED,
    STGM_READWRITE,
};
use windows::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};
use windows::Win32::UI::Shell::PropertiesSystem::IPropertyStore;
use windows::Win32::UI::Shell::{IShellItem, IStartMenuPinnedList, SHCreateItemFromParsingName, ShellLink, StartMenuPin};

/// What Windows knows EveBrain by: its window, its shortcuts and its notices (bo-cai.nsi).
pub const APP_ID: &HSTRING = h!("EveOne.EveBrain");

pub const FINE: i32 = 0;
const FAILED: i32 = 1;
const OPEN_ABOVE: i32 = 2;
const NOT_OURS: i32 = 3;

const SYSTEM: &str = "S-1-5-18";
const ADMINISTRATORS: &str = "S-1-5-32-544";
/// "TrustedInstaller": owns C:\ and the folders of Windows.
const INSTALLER: &str = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464";
const GENERIC_ALL: u32 = 0x1000_0000;
const ACE_DENIED: u8 = 1;
const NO_WINDOW: u32 = 0x0800_0000;

pub fn run(word: &str, folder: &Path) -> i32 {
    if !folder.is_absolute() {
        return FAILED;
    }
    let done = match word {
        "look" => look(folder),
        "make" => make(folder).map(|()| FINE),
        "close" => close(folder),
        "remove" => remove(folder).map(|()| FINE),
        "mark" => mark(folder).map(|()| FINE),
        "unpin" => unpin(folder).map(|()| FINE),
        _ => return FAILED,
    };
    done.unwrap_or(FAILED)
}

/// Memory Windows made for us.
struct Local(HLOCAL);
impl Drop for Local {
    fn drop(&mut self) {
        unsafe { LocalFree(Some(self.0)) };
    }
}

fn wide(path: &Path) -> HSTRING {
    HSTRING::from_wide(&path.as_os_str().encode_wide().collect::<Vec<_>>())
}

fn sid_text(sid: PSID) -> io::Result<String> {
    let mut text = PWSTR::null();
    unsafe { ConvertSidToStringSidW(sid, &mut text) }?;
    let _free = Local(HLOCAL(text.0.cast()));
    unsafe { text.to_string() }.map_err(io::Error::other)
}

/// The account that runs this program.
fn me() -> io::Result<String> {
    let mut token = HANDLE::default();
    unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) }?;
    let mut room = [0u64; 32]; // a SID has 68 bytes at most
    let mut used = 0;
    let done = unsafe { GetTokenInformation(token, TokenUser, Some(room.as_mut_ptr().cast()), size_of_val(&room) as u32, &mut used) };
    let _ = unsafe { CloseHandle(token) };
    done?;
    sid_text(unsafe { (*room.as_ptr().cast::<TOKEN_USER>()).User.Sid })
}

/// Who owns a folder and who may do what in it.
struct Rights {
    owner: String,
    /// Nothing comes from the folder above.
    protected: bool,
    /// (account, what it may do here); an entry only for what is inside does not count.
    allowed: Vec<(String, u32)>,
}

/// Of the folder or file itself: when it is a link, of the link and not of where it leads.
fn rights(folder: &Path) -> io::Result<Rights> {
    let (mut owner, mut list, mut all) = (PSID::default(), std::ptr::null_mut::<ACL>(), PSECURITY_DESCRIPTOR::default());
    let what = OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION;
    let itself = std::fs::OpenOptions::new()
        .access_mode(READ_CONTROL.0)
        .custom_flags((FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT).0)
        .open(folder)?;
    let handle = HANDLE(itself.as_raw_handle());
    unsafe { GetSecurityInfo(handle, SE_FILE_OBJECT, what, Some(&mut owner), None, Some(&mut list), None, Some(&mut all)) }.ok()?;
    let _free = Local(HLOCAL(all.0));
    let (mut control, mut revision) = (0u16, 0u32);
    unsafe { GetSecurityDescriptorControl(all, &mut control, &mut revision) }?;
    let mut allowed = Vec::new();
    if list.is_null() {
        allowed.push(("S-1-1-0".into(), GENERIC_ALL)); // no list at all: everybody may do everything
    } else {
        for at in 0..u32::from(unsafe { (*list).AceCount }) {
            let mut entry = std::ptr::null_mut();
            unsafe { GetAce(list, at, &mut entry) }?;
            let entry = entry.cast::<ACCESS_ALLOWED_ACE>();
            let head = unsafe { (*entry).Header };
            if head.AceType == ACE_DENIED || u32::from(head.AceFlags) & INHERIT_ONLY_ACE.0 != 0 {
                continue;
            }
            // Entries with a condition have the same shape; others do not occur on folders.
            let sid = PSID(unsafe { std::ptr::addr_of_mut!((*entry).SidStart) }.cast());
            allowed.push((sid_text(sid).unwrap_or_default(), unsafe { (*entry).Mask }));
        }
    }
    Ok(Rights { owner: sid_text(owner)?, protected: control & SE_DACL_PROTECTED.0 != 0, allowed })
}

/// This account and those that may do everything anyway.
fn trusted(sid: &str, me: &str) -> bool {
    [me, SYSTEM, ADMINISTRATORS, INSTALLER].contains(&sid)
}

fn is_link(folder: &Path) -> io::Result<bool> {
    Ok(std::fs::symlink_metadata(folder)?.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT.0 != 0)
}

fn there(folder: &Path) -> bool {
    std::fs::symlink_metadata(folder).is_ok()
}

fn ours(folder: &Path, me: &str) -> io::Result<bool> {
    Ok(!is_link(folder)? && trusted(&rights(folder)?.owner, me))
}

/// Whether other accounts can take away or replace what is in `folder`.
fn is_open(folder: &Path, me: &str) -> io::Result<bool> {
    let found = rights(folder)?;
    let mut dangerous = FILE_DELETE_CHILD.0 | WRITE_DAC.0 | WRITE_OWNER.0 | GENERIC_ALL;
    if folder.parent().is_some() {
        dangerous |= DELETE.0; // to rename the folder itself; nobody renames a whole disk
        if is_link(folder)? {
            return Ok(true);
        }
    }
    Ok(!trusted(&found.owner, me) || found.allowed.iter().any(|(sid, mask)| !trusted(sid, me) && mask & dangerous != 0))
}

fn look(folder: &Path) -> io::Result<i32> {
    let me = me()?;
    if there(folder) && !ours(folder, &me).unwrap_or(false) {
        return Ok(NOT_OURS);
    }
    for above in folder.ancestors().skip(1).filter(|above| there(above)) {
        if is_open(above, &me).unwrap_or(true) {
            return Ok(OPEN_ABOVE);
        }
    }
    Ok(FINE)
}

/// Rights for this account, Windows and administrators, for the folder and all that comes into it.
fn private(me: &str, administrators: bool) -> io::Result<(PSECURITY_DESCRIPTOR, Local)> {
    let third = if administrators { "(A;OICI;FA;;;BA)" } else { "" };
    let text = HSTRING::from(format!("D:P(A;OICI;FA;;;{me})(A;OICI;FA;;;SY){third}"));
    let mut made = PSECURITY_DESCRIPTOR::default();
    unsafe { ConvertStringSecurityDescriptorToSecurityDescriptorW(&text, SDDL_REVISION_1, &mut made, None) }?;
    Ok((made, Local(HLOCAL(made.0))))
}

/// The folder and those missing above it. An error when it is there already: whoever made it
/// may have kept rights to it.
fn make(folder: &Path) -> io::Result<()> {
    let (rights, _free) = private(&me()?, true)?;
    let how = SECURITY_ATTRIBUTES {
        nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
        lpSecurityDescriptor: rights.0,
        bInheritHandle: false.into(),
    };
    let mut missing: Vec<PathBuf> = folder.ancestors().skip(1).take_while(|above| !there(above)).map(Path::to_owned).collect();
    missing.reverse();
    for one in missing.iter().map(PathBuf::as_path).chain([folder]) {
        unsafe { CreateDirectoryW(PCWSTR(wide(one).as_ptr()), Some(&how)) }?;
    }
    Ok(())
}

/// Whether something inside belongs to another account: who owns a file may always change who
/// opens it. Does not follow links.
fn holds_others(folder: &Path, me: &str) -> io::Result<bool> {
    let mut waiting = vec![folder.to_owned()];
    while let Some(next) = waiting.pop() {
        for entry in std::fs::read_dir(next)? {
            let entry = entry?;
            if !trusted(&rights(&entry.path())?.owner, me) {
                return Ok(true);
            }
            let about = entry.metadata()?; // of a link itself
            if about.is_dir() && about.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT.0 == 0 {
                waiting.push(entry.path());
            }
        }
    }
    Ok(false)
}

/// Give the folder its rights and pass them on to what is inside.
fn protect(folder: &Path, me: &str, administrators: bool) -> io::Result<()> {
    let (rights, _free) = private(me, administrators)?;
    let (mut present, mut list, mut default) = (false.into(), std::ptr::null_mut::<ACL>(), false.into());
    unsafe { GetSecurityDescriptorDacl(rights, &mut present, &mut list, &mut default) }?;
    let what = DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION;
    Ok(unsafe { SetNamedSecurityInfoW(&wide(folder), SE_FILE_OBJECT, what, None, None, Some(list), None) }.ok()?)
}

/// Quick when the folder is closed already, so the window asks at every start: a folder that was
/// moved to another disk is open to whom that disk is open.
pub fn close(folder: &Path) -> io::Result<i32> {
    if !there(folder) {
        return make(folder).map(|()| FINE);
    }
    let me = me()?;
    if !ours(folder, &me)? {
        return Ok(NOT_OURS);
    }
    let now = rights(folder)?;
    let whole = now.allowed.iter().any(|(sid, _)| sid == ADMINISTRATORS);
    if now.protected && whole && now.allowed.iter().all(|(sid, _)| trusted(sid, &me)) {
        return Ok(FINE);
    }
    // Without the administrators first: they stand for "all of it is done", also when this
    // program is cut short.
    protect(folder, &me, false)?;
    // Nobody else can put anything in it from here on.
    if holds_others(folder, &me)? {
        return Ok(NOT_OURS);
    }
    // What is inside loses the rights of its own. /L: links themselves, not where they lead.
    if std::fs::read_dir(folder)?.next().is_some() {
        let system = std::env::var_os("SYSTEMROOT").unwrap_or_else(|| r"C:\Windows".into());
        let done = Command::new(Path::new(&system).join(r"System32\icacls.exe"))
            .arg(folder.join("*"))
            .args(["/reset", "/T", "/L", "/Q"])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(NO_WINDOW)
            .status()?;
        if !done.success() {
            return Ok(FAILED);
        }
    }
    protect(folder, &me, true)?;
    Ok(FINE)
}

/// A virus scanner may hold one of the files for a moment: tried for ten seconds.
fn remove(folder: &Path) -> io::Result<()> {
    let mut last = Ok(());
    for again in 0..20 {
        if !there(folder) {
            return Ok(());
        }
        if again > 0 {
            std::thread::sleep(Duration::from_millis(500));
        }
        // Neither follows a link, whether the folder is one or holds some.
        last = if is_link(folder).unwrap_or(false) { std::fs::remove_dir(folder) } else { std::fs::remove_dir_all(folder) };
    }
    if there(folder) {
        return last.and_then(|()| Err(io::Error::other("still there")));
    }
    Ok(())
}

fn mark(shortcut: &Path) -> io::Result<()> {
    unsafe {
        CoInitializeEx(None, COINIT_APARTMENTTHREADED).ok()?;
        let link: IPersistFile = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER)?;
        link.Load(&wide(shortcut), STGM_READWRITE)?;
        let properties: IPropertyStore = link.cast()?;
        properties.SetValue(&PKEY_AppUserModel_ID, &PROPVARIANT::from(APP_ID.to_string().as_str()))?;
        properties.Commit()?;
        link.Save(PCWSTR::null(), true)?;
    }
    Ok(())
}

fn unpin(shortcut: &Path) -> io::Result<()> {
    unsafe {
        CoInitializeEx(None, COINIT_APARTMENTTHREADED).ok()?;
        let item: IShellItem = SHCreateItemFromParsingName(&wide(shortcut), None)?;
        let pinned: IStartMenuPinnedList = CoCreateInstance(&StartMenuPin, None, CLSCTX_INPROC_SERVER)?;
        pinned.RemoveFromList(&item)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_shortcut_says_whose_it_is_and_still_starts_the_same() {
        let place = place("lối tắt");
        make(&place).unwrap();
        let shortcut = place.join("Eve.lnk");
        // WScript.Shell cannot write to this folder: it knows only the letters of the machine's language.
        let draft = std::env::temp_dir().join(format!("eve-mark-{}.lnk", std::process::id()));
        let text = draft.display().to_string();
        let shell = |what: &str| {
            let done = Command::new("powershell").args(["-NoProfile", "-Command", what]).output().unwrap();
            String::from_utf8_lossy(&done.stdout).trim().to_owned()
        };
        shell(&format!("$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{text}'); $s.TargetPath = 'C:\\Windows\\notepad.exe'; $s.Save()"));
        std::fs::rename(&draft, &shortcut).unwrap();
        assert_eq!(run("mark", &shortcut), FINE);
        let found = shell(&format!(
            "$f = (New-Object -ComObject Shell.Application).NameSpace('{}').ParseName('Eve.lnk'); $f.ExtendedProperty('System.AppUserModel.ID'); $f.GetLink.Path",
            place.display()
        ));
        assert_eq!(found.lines().map(str::trim).collect::<Vec<_>>(), ["EveOne.EveBrain", "C:\\Windows\\notepad.exe"]);
        assert_eq!(run("mark", &place.join("không có.lnk")), FAILED);
        remove(&place).unwrap();
    }

    fn place(name: &str) -> PathBuf {
        let place = std::env::temp_dir().join(format!("thu-muc {name} {}", std::process::id()));
        let _ = remove(&place);
        place
    }
    fn icacls(folder: &Path, how: &[&str]) {
        assert!(Command::new("icacls").arg(folder).args(how).stdout(Stdio::null()).status().unwrap().success(), "{how:?}");
    }
    const EVERYBODY: &str = "*S-1-5-11:(OI)(CI)M"; // as on a second disk

    #[test]
    fn a_new_folder_is_private_with_those_above_it() {
        let top = place("mới");
        let leaf = top.join("Phần mềm").join("EveBrain");
        make(&leaf).unwrap();
        for one in [&top, &leaf] {
            let found = rights(one).unwrap();
            assert!(found.protected && found.allowed.len() == 3, "{:?}", found.allowed);
            assert!(found.allowed.iter().all(|(sid, _)| trusted(sid, &me().unwrap())));
        }
        assert_eq!(look(&leaf).unwrap(), FINE);
        assert!(make(&leaf).is_err(), "never one that is there already");
        remove(&top).unwrap();
    }

    #[test]
    fn a_folder_others_may_rename_is_noticed() {
        let top = place("chung");
        make(&top).unwrap();
        icacls(&top, &["/grant", EVERYBODY]);
        assert_eq!(look(&top.join("EveBrain")).unwrap(), OPEN_ABOVE);
        icacls(&top, &["/remove", "*S-1-5-11", "/grant", "*S-1-5-11:(OI)(CI)RX"]);
        assert_eq!(look(&top.join("EveBrain")).unwrap(), FINE, "reading is no danger");
        remove(&top).unwrap();
    }

    #[test]
    fn data_that_was_moved_is_closed_again_with_all_in_it() {
        let top = place("dữ liệu");
        std::fs::create_dir_all(top.join("keys")).unwrap();
        std::fs::write(top.join("keys").join("master.key"), "x").unwrap();
        icacls(&top, &["/grant", EVERYBODY]);
        icacls(&top.join("keys").join("master.key"), &["/grant", "*S-1-5-11:F"]);
        assert_eq!(close(&top).unwrap(), FINE);
        for one in [top.clone(), top.join("keys"), top.join("keys").join("master.key")] {
            let found = rights(&one).unwrap();
            assert!(found.allowed.iter().all(|(sid, _)| trusted(sid, &me().unwrap())), "{one:?}: {:?}", found.allowed);
        }
        assert_eq!(std::fs::read_to_string(top.join("keys").join("master.key")).unwrap(), "x");
        remove(&top).unwrap();
    }

    #[test]
    fn a_file_of_another_account_inside_is_not_accepted() {
        let top = place("người khác");
        std::fs::create_dir_all(top.join("keys")).unwrap();
        std::fs::write(top.join("keys").join("master.key"), "x").unwrap();
        icacls(&top.join("keys").join("master.key"), &["/setowner", "*S-1-5-32-545"]);
        for _ in 0..2 {
            assert_eq!(close(&top).unwrap(), NOT_OURS, "also when it is asked again");
        }
        icacls(&top.join("keys").join("master.key"), &["/setowner", "*S-1-5-32-544"]);
        assert_eq!(close(&top).unwrap(), FINE);
        remove(&top).unwrap();
    }

    #[test]
    fn a_link_goes_and_what_it_points_to_stays() {
        let (target, top) = (place("đích"), place("liên kết"));
        std::fs::create_dir_all(&target).unwrap();
        std::fs::write(target.join("quan trọng.txt"), "x").unwrap();
        std::fs::create_dir_all(&top).unwrap();
        for link in [top.join("trong"), place("là liên kết")] {
            let made = Command::new("cmd").args(["/c", "mklink", "/J"]).arg(&link).arg(&target).stdout(Stdio::null()).status().unwrap();
            assert!(made.success());
            if link.parent() != Some(&top) {
                assert_eq!(look(&link).unwrap(), NOT_OURS);
                assert_eq!(close(&link).unwrap(), NOT_OURS);
                remove(&link).unwrap();
                assert!(!there(&link));
            }
        }
        remove(&top).unwrap();
        assert!(target.join("quan trọng.txt").exists());
        remove(&target).unwrap();
    }
}
