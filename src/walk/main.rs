// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
//! OpenVWorlds Walk. Native design viewer with optional Lab controls. No engine, registration,
//! browser, shell associations, profile, or network connection required.
#![cfg_attr(all(windows, not(test)), windows_subsystem = "windows")]

mod live;
mod render;
mod sprites;
mod tour;
#[cfg(windows)]
mod windows;

#[cfg(windows)]
fn main() {
    if std::env::args_os().skip(1).eq([std::ffi::OsString::from("--walk-origin-version")]) {
        println!("OVW-MOVE/2");
        return;
    }
    if let Err(e) = windows::run() {
        if std::env::args_os().nth(1).as_deref() == Some(std::ffi::OsStr::new("--live")) {
            std::process::exit(1);
        }
        windows::error(0, &e.to_string());
    }
}

#[cfg(not(windows))]
fn main() {
    eprintln!("OpenVWorlds Walk requires Windows.");
}
