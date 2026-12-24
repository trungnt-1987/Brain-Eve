// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! `thu-muc <word> <folder>` for the setup; see the library for the words and the exit codes.

#[cfg(windows)]
fn main() {
    let given: Vec<std::ffi::OsString> = std::env::args_os().skip(1).collect();
    let [word, folder] = given.as_slice() else { std::process::exit(1) };
    std::process::exit(thu_muc::run(&word.to_string_lossy(), std::path::Path::new(folder)));
}

#[cfg(not(windows))]
fn main() {}
