// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! The few values Eve keeps in the registry, all of them under this user's own key.

use windows::core::HSTRING;
use windows::Win32::Foundation::ERROR_SUCCESS;
use windows::Win32::System::Registry::{
    RegDeleteKeyValueW, RegGetValueW, RegSetKeyValueW, HKEY_CURRENT_USER, REG_ROUTINE_FLAGS, REG_SZ, RRF_RT_REG_BINARY, RRF_RT_REG_SZ,
};

/// Written by the setup: where the program and the data are.
pub const EVE: &str = r"Software\EveBrain";

fn read(key: &str, name: &str, kind: REG_ROUTINE_FLAGS) -> Option<Vec<u8>> {
    let (key, name) = (HSTRING::from(key), HSTRING::from(name));
    let mut data = vec![0u8; 4096];
    let mut size = data.len() as u32;
    let done = unsafe { RegGetValueW(HKEY_CURRENT_USER, &key, &name, kind, None, Some(data.as_mut_ptr().cast()), Some(&mut size)) };
    data.truncate(size as usize);
    (done == ERROR_SUCCESS).then_some(data)
}

pub fn text(key: &str, name: &str) -> Option<String> {
    let units: Vec<u16> = read(key, name, RRF_RT_REG_SZ)?.chunks_exact(2).map(|pair| u16::from_le_bytes([pair[0], pair[1]])).collect();
    let end = units.iter().position(|unit| *unit == 0).unwrap_or(units.len());
    String::from_utf16(&units[..end]).ok().filter(|text| !text.is_empty())
}

pub fn bytes(key: &str, name: &str) -> Option<Vec<u8>> {
    read(key, name, RRF_RT_REG_BINARY)
}

pub fn set_text(key: &str, name: &str, value: &str) -> bool {
    let units: Vec<u8> = value.encode_utf16().chain([0]).flat_map(u16::to_le_bytes).collect();
    let (key, name) = (HSTRING::from(key), HSTRING::from(name));
    let done = unsafe { RegSetKeyValueW(HKEY_CURRENT_USER, &key, &name, REG_SZ.0, Some(units.as_ptr().cast()), units.len() as u32) };
    done == ERROR_SUCCESS
}

pub fn remove(key: &str, name: &str) {
    let _ = unsafe { RegDeleteKeyValueW(HKEY_CURRENT_USER, &HSTRING::from(key), &HSTRING::from(name)) };
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_value_comes_back_and_goes() {
        let (key, name) = (r"Software\EveBrain Test", format!("thu-{}", std::process::id()));
        assert_eq!(text(key, &name), None);
        assert!(set_text(key, &name, r"D:\Dữ liệu\EveBrain"));
        assert_eq!(text(key, &name).as_deref(), Some(r"D:\Dữ liệu\EveBrain"));
        assert_eq!(bytes(key, &name), None);
        remove(key, &name);
        assert_eq!(text(key, &name), None);
    }
}
