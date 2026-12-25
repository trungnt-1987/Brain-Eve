// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! The small setup of EveBrain. It fetches `EveBrain-Setup.exe` of the same version from the
//! release, checks its size and SHA-256, which are part of this program, and starts it. All the
//! rest, terms and folders too, is the work of that one, so nothing is there twice.
//!
//! It hands the words it is started with on. With `/S` it shows nothing itself either.
#![cfg_attr(windows, windows_subsystem = "windows")]

#[cfg(windows)]
mod fetch;
#[cfg(windows)]
mod show;

#[cfg(windows)]
fn main() {
    std::process::exit(show::run());
}

#[cfg(not(windows))]
fn main() {}
