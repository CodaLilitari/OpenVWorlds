// Local server supervisor for OpenVWorlds Lab.
// Microsoft Research Source License, see ../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
use std::{
    env, fs,
    io::{Error, Result},
    net::{Ipv4Addr, TcpListener},
    os::windows::process::CommandExt,
    path::Path,
    process::{Child, Command, Stdio},
    thread::sleep,
    time::{Duration, Instant},
};

use openvworlds_design as design;
mod session;
mod world;

const NO_WINDOW: u32 = 0x08000000;

fn require(ok: bool, message: &str) -> Result<()> {
    if ok { Ok(()) } else { Err(Error::other(message.to_owned())) }
}

fn check_session(root: &Path) -> Result<()> {
    require(root.file_name().is_some_and(|s| s.to_string_lossy().starts_with("vwcheck-")),
            "Use a private Lab session")?;
    for file in ["runtime.exe", "runtime.manifest", "vwsystem.dll", "heartbeat",
                 "worlds/runtimecheck.vwc"] {
        require(root.join(file).is_file(), "Incomplete private session")?;
    }
    for marker in ["ready", "host-ready", "host-pending", "stop"] {
        require(!root.join(marker).try_exists()?, "Stale server marker")?;
    }
    Ok(())
}

struct Server(Child);

impl Drop for Server {
    fn drop(&mut self) {
        // Normally monitor has already reaped the process. Only clean up
        // the child we launched if a control-file or timeout error occurs.
        if !matches!(self.0.try_wait(), Ok(Some(_))) {
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }
}

fn monitor(root: &Path, port: u16, server: &mut Server) -> Result<()> {
    let started = Instant::now();
    let mut connected = false;
    let mut stopping = None;
    loop {
        if let Some(status) = server.0.try_wait()? {
            require(status.success(), "Server failed to close cleanly")?;
            require(root.join("stop").is_file(), "Server exited unexpectedly")?;
            println!("OVW/1 STOPPED");
            return Ok(());
        }
        if root.join("stop").is_file() {
            let since = stopping.get_or_insert_with(Instant::now);
            require(since.elapsed() < Duration::from_secs(6), "Server shutdown timed out")?;
        } else if !connected {
            require(started.elapsed() < Duration::from_secs(16), "Server startup timed out")?;
            if root.join("ready").is_file() {
                let pending = root.join("host-pending");
                fs::write(&pending, format!("OVW/1 READY {port}\n"))?;
                fs::rename(pending, root.join("host-ready"))?;
                connected = true;
            }
        }
        // The GUI alone updates the heartbeat. If it goes away, the existing
        // server watchdog exits and this supervisor observes the same exit.
        sleep(Duration::from_millis(35));
    }
}

fn server_binary(args: &[std::ffi::OsString]) -> Result<&'static str> {
    match args {
        [mode] if mode == "--serve-v1" => Ok("runtime.exe"),
        [mode] if mode == "--manager-v1" => Ok("openvworlds_server.exe"),
        [mode] if mode == "--session-v2" => Ok("runtime.exe"),
        [mode] if mode == "--session-manager-v2" => Ok("openvworlds_server.exe"),
        _ => Err(Error::other("Expected --serve-v1, --manager-v1, --session-v2 or --session-manager-v2")),
    }
}

fn run() -> Result<()> {
    let args = env::args_os().skip(1).collect::<Vec<_>>();
    if args == ["--protocol"] {
        println!("OVW/2");
        return Ok(());
    }
    if args == ["--walk-origin-version"] {
        println!("OVW-MOVE/2");
        return Ok(());
    }
    if args == ["--world-version"] {
        println!("OVW-WORLD/1");
        return Ok(());
    }
    if args == ["--design-version"] {
        println!("OVW-DESIGN/1");
        return Ok(());
    }
    if let [mode, path] = &args[..] {
        if let Some(output) = design::operation(mode) {
            return design::process(path, output);
        }
    }
    let executable = server_binary(&args)?;
    let session = args[0] == "--session-v2" || args[0] == "--session-manager-v2";
    let root = env::current_dir()?;
    require(env::current_exe()?.parent().is_some_and(|p| p == root),
            "Run the supervisor from the session folder")?;
    check_session(&root)?;
    if session {
        require(!root.join("leave").try_exists()?, "Stale player marker")?;
    }
    require(root.join(executable).is_file(), "Selected server is missing from the Lab")?;
    let port = TcpListener::bind((Ipv4Addr::LOCALHOST, 0))?.local_addr()?.port();
    let log = fs::File::create(root.join("server.log"))?;
    let mut server = Server(Command::new(root.join(executable))
        .current_dir(&root)
        .arg("serve").arg(port.to_string())
        .env("VWORLDS_NET_MODE", "modern")
        .env("VWORLDS_NET_BIND", "127.0.0.1")
        .env("PYINSTALLER_RESET_ENVIRONMENT", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::from(log.try_clone()?))
        .stderr(Stdio::from(log))
        .creation_flags(NO_WINDOW)
        .spawn()?);
    if session {
        session::run(&root, port, &mut server)
    } else {
        monitor(&root, port, &mut server)
    }
}

fn main() {
    if let Err(error) = run() {
        let version = match env::args_os().nth(1).and_then(|a| a.into_string().ok()).as_deref() {
            Some("--session-v2" | "--session-manager-v2") => 2,
            _ => 1,
        };
        eprintln!("OVW/{version} ERROR {error}");
        std::process::exit(1);
    }
}

#[test]
fn rejects_an_unprepared_session() {
    assert!(check_session(Path::new("runtime")).is_err());
    assert!(check_session(Path::new("vwcheck-unprepared")).is_err());
}

#[test]
fn only_shipped_server_roles_are_allowed() {
    assert_eq!(server_binary(&["--serve-v1".into()]).unwrap(), "runtime.exe");
    assert_eq!(server_binary(&["--manager-v1".into()]).unwrap(), "openvworlds_server.exe");
    assert_eq!(server_binary(&["--session-v2".into()]).unwrap(), "runtime.exe");
    assert_eq!(server_binary(&["--session-manager-v2".into()]).unwrap(), "openvworlds_server.exe");
    assert!(server_binary(&[]).is_err());
    assert!(server_binary(&["--manager-v1".into(), "extra".into()]).is_err());
    assert!(server_binary(&["serverV2.exe".into()]).is_err());
}
