// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
//! OpenVWorlds Walk. Native design viewer with optional Lab controls. No engine, registration,
//! browser, shell associations, profile, or network connection required.
#![cfg_attr(all(windows, not(test)), windows_subsystem = "windows")]
#![cfg_attr(not(windows), allow(dead_code))] // elsewhere only pictures are made

mod live;
mod picture;
mod render;
mod sprites;
mod tour;
#[cfg(windows)]
mod windows;

/// True when the command was for a picture, which needs no window.
fn picture() -> bool {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if args.first().is_none_or(|first| first != "--picture") {
        return false;
    }
    if let Err(e) = picture::run(&args[1..]) {
        eprintln!("{e}");
        std::process::exit(1);
    }
    true
}

#[cfg(windows)]
fn main() {
    if picture() {
        return;
    }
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
    if !picture() {
        eprintln!("Walk's window needs Windows. Elsewhere it can make pictures:\n{}", picture::USAGE);
        std::process::exit(1);
    }
}
