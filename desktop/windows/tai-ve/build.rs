// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Which setup this one fetches is fixed when it is built: bo-cai-web.ps1 says so.
use std::env::var;

fn main() {
    println!("cargo:rerun-if-changed=cua-so.manifest");
    for (name, usual) in [
        ("EVE_SETUP_VERSION", "0.0.0"),
        ("EVE_SETUP_URL", "https://localhost/EveBrain-Setup.exe"),
        ("EVE_SETUP_SIZE", "1"),
        ("EVE_SETUP_SHA256", ""),
    ] {
        println!("cargo:rerun-if-env-changed={name}");
        println!("cargo:rustc-env={name}={}", var(name).unwrap_or_else(|_| usual.into()));
    }
    if var("CARGO_CFG_WINDOWS").is_err() {
        return;
    }
    // This program lies in Downloads, where any website may have put a winhttp.dll before: Windows
    // takes its own files from its own folder only, already before main().
    if var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("msvc") {
        println!("cargo:rustc-link-arg-bins=/DEPENDENTLOADFLAG:0x800");
    }
    let version = var("EVE_SETUP_VERSION").unwrap_or_else(|_| "0.0.0".into());
    let parts: Vec<u64> = version.split('.').map(|part| part.parse().expect("a version like 0.1.33")).collect();
    let number = parts[0] << 48 | parts[1] << 32 | parts[2] << 16;
    let mut about = tauri_winres::WindowsResource::new();
    about
        .set_icon("../vo/icons/icon.ico")
        // By its path: written into the resource as text it would lose its UTF-8.
        .set_manifest_file(concat!(env!("CARGO_MANIFEST_DIR"), "/cua-so.manifest"))
        .set("ProductName", "EveBrain")
        .set("FileDescription", "EveBrain Setup")
        .set("CompanyName", "Ngô Thành Trung")
        .set("LegalCopyright", "© 2026 Ngô Thành Trung. info@eveone.vn, https://eveone.vn")
        .set("OriginalFilename", "EveBrain-Setup-Web.exe")
        .set("ProductVersion", &version)
        .set("FileVersion", &version)
        .set_version_info(tauri_winres::VersionInfo::PRODUCTVERSION, number)
        .set_version_info(tauri_winres::VersionInfo::FILEVERSION, number);
    about.compile().expect("the icon and the version");
}
