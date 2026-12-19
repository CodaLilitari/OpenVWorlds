// OpenVWorlds Lab supervisor experiment, Coda and Andrei, December 2026.
// Based on tools/localworld/{lab.pyw,worker.py} in VWorlds Revival.
// Derived from the Workshop manager experiment. Microsoft Research Source
// License, see ../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).

use std::{
    env, fs::{self, File}, io::{self, Error, Result}, net::TcpListener,
    os::windows::{fs::MetadataExt, process::CommandExt},
    path::{Path, PathBuf}, process::{self, Child, Command, Stdio},
    thread::sleep, time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const CHECKPOINT: &str = "worlds/runtimecheck.vwc";
const NO_WINDOW: u32 = 0x08000000;
const REPARSE_POINT: u32 = 0x400;

fn require(ok: bool, detail: &str) -> Result<()> {
    if ok { Ok(()) } else { Err(Error::other(detail.to_owned())) }
}

// Only copy the launcher payload. Never import a profile or follow a junction.
fn stage(source: &Path, root: &Path, top_level: bool) -> Result<()> {
    fs::create_dir(root)?;
    for entry in fs::read_dir(source)? {
        let item = entry?;
        let dest = root.join(item.file_name());
        let meta = fs::symlink_metadata(item.path())?;
        require(meta.file_attributes() & REPARSE_POINT == 0, "Unexpected link in runtime")?;
        if meta.is_dir() {
            require(!top_level || item.file_name() == "_internal", "Unexpected runtime directory")?;
            stage(&item.path(), &dest, false)?;
        } else {
            fs::copy(item.path(), dest)?;
        }
    }
    Ok(())
}

fn touch(root: &Path, name: &str) -> Result<()> {
    File::create(root.join(name))?.set_modified(SystemTime::now())
}

fn wait(root: &Path, seconds: u64, label: &str, mut ready: impl FnMut() -> Result<bool>) -> Result<()> {
    let deadline = Instant::now() + Duration::from_secs(seconds);
    loop {
        touch(root, "heartbeat")?;
        if ready()? { return Ok(()); }
        if Instant::now() >= deadline {
            return Err(Error::other(format!("Timeout waiting for {label}")));
        }
        sleep(Duration::from_millis(60));
    }
}

struct Worker {
    child: Child,
    role: &'static str,
    log: PathBuf,
}

impl Worker {
    fn launch(root: &Path, role: &'static str, port: u16) -> Result<Self> {
        touch(root, "heartbeat")?;
        let log = root.join(format!("{role}.log"));
        let output = File::create_new(&log)?;
        let mut cmd = Command::new(root.join("runtime.exe"));
        cmd.current_dir(root).arg(role).arg(port.to_string())
            .creation_flags(NO_WINDOW).stdin(Stdio::null())
            .stdout(output.try_clone()?).stderr(output)
            .env("VWORLDS_NET_MODE", "modern").env("VWORLDS_NET_BIND", "127.0.0.1")
            .env("TEMP", root).env("TMP", root).env("TMPDIR", root)
            .env("PYINSTALLER_RESET_ENVIRONMENT", "1").env("PYTHONUTF8", "1")
            .env("PYTHONDONTWRITEBYTECODE", "1");
        for (key, _) in env::vars_os() {
            if key.to_string_lossy().starts_with("_PYI_") { cmd.env_remove(key); }
        }
        let child = cmd.spawn()?;
        println!("{role} pid={} port={port}", child.id());
        Ok(Self { child, role, log })
    }

    fn alive(&mut self) -> Result<()> {
        if let Some(status) = self.child.try_wait()? {
            return Err(Error::other(format!("{} exited early ({status})", self.role)));
        }
        Ok(())
    }

    fn finish(mut self, root: &Path, signal: Option<&str>) -> Result<()> {
        if let Some(name) = signal {
            self.alive()?;
            touch(root, name)?;
        }
        wait(root, if signal.is_some() { 6 } else { 35 }, self.role, || {
            let Some(status) = self.child.try_wait()? else { return Ok(false) };
            println!("{} {status}", self.role);
            require(status.success(), "Worker failed")?;
            Ok(true)
        })
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        // Emergency fallback only. Normal play and serve exit on leave, then stop.
        if !matches!(self.child.try_wait(), Ok(Some(_))) {
            eprintln!("Terminating own {} worker pid={}", self.role, self.child.id());
            let _ = self.child.kill();
            for _ in 0..100 {
                if matches!(self.child.try_wait(), Ok(Some(_))) { return; }
                sleep(Duration::from_millis(50));
            }
            eprintln!("Could not confirm worker exit");
        }
    }
}

fn submit(root: &Path, seq: u32, json: &str) -> Result<PathBuf> {
    let tmp = root.join("pending");
    fs::write(&tmp, json)?;
    let path = root.join(format!("action-{seq:012}.json"));
    fs::rename(tmp, &path)?;
    Ok(path.with_extension("done"))
}

// Check exact replies for one known sample. No user text is interpolated.
// The two coordinates are binary fractions to avoid float round-off.
#[derive(Clone, Copy, PartialEq)]
enum Stage { New, Chat, Gallery, Restored }

fn expected(marker: &str, stage: Stage) -> String {
    let description = |name| if stage == Stage::New {
        String::new()
    } else {
        format!("{name}-{marker}")
    };
    let bob = match stage {
        Stage::Gallery | Stage::Restored => ("Gallery", 1.25, 2.0, "ToLobby"),
        _ => ("Lobby", 1.5, 3.0, "ToGallery"),
    };
    let chat = match stage {
        Stage::Chat | Stage::Gallery => format!(
            r#"{{"who": "Alice", "text": "chat-{marker}", "room": "Lobby"}}"#),
        _ => String::new(),
    };
    format!(concat!(
        r#"{{"status": "ready", "message": "Connected on this PC", "players": ["#,
        r#"{{"name": "Alice", "room": "Lobby", "x": -1.5, "z": 3.0, "description": "{}", "portals": ["ToGallery"]}}, "#,
        r#"{{"name": "Bob", "room": "{}", "x": {:?}, "z": {:?}, "description": "{}", "portals": ["{}"]}}], "chat": [{}]}}"#
    ), description("Alice"), bob.0, bob.1, bob.2, description("Bob"), bob.3, chat)
}

fn interact(root: &Path, server: &mut Worker, play: &mut Worker,
            marker: &str, resumed: bool) -> Result<()> {
    let mut observe = |label, stage, barrier: Option<PathBuf>| {
        let reply = expected(marker, stage);
        wait(root, 20, label, || {
            server.alive()?;
            play.alive()?;
            if let Some(path) = &barrier {
                if !path.try_exists()? { return Ok(false); }
            }
            // File-backed stdout avoids a full pipe. Inspect complete records only.
            let log = fs::read_to_string(&play.log)?;
            if let Some((complete, _)) = log.rsplit_once('\n') {
                let line = complete.lines().next_back().unwrap_or("").trim_end();
                if line == reply {
                    println!("{label}: {line}");
                    return Ok(true);
                }
            }
            Ok(false)
        })
    };
    if resumed {
        observe("restored", Stage::Restored, None)?;
        let done = submit(root, 1, r#"{"op":"flush"}"#)?;
        observe("restore flush", Stage::Restored, Some(done))
    } else {
        observe("logged in", Stage::New, None)?;
        submit(root, 1, &format!(r#"{{"op":"say","name":"Alice","text":"chat-{marker}"}}"#))?;
        for (seq, name) in [(2, "Alice"), (3, "Bob")] {
            submit(root, seq, &format!(
                r#"{{"op":"profile","name":"{name}","text":"{name}-{marker}"}}"#
            ))?;
        }
        let done = submit(root, 4, r#"{"op":"flush"}"#)?;
        observe("edits flushed", Stage::Chat, Some(done))?;
        submit(root, 5, r#"{"op":"portal","name":"Bob","door":"ToGallery"}"#)?;
        submit(root, 6, r#"{"op":"walk","name":"Bob","x":1.25,"z":2.0}"#)?;
        let done = submit(root, 7, r#"{"op":"flush"}"#)?;
        observe("Gallery walk flushed", Stage::Gallery, Some(done))
    }
}

fn session(source: &Path, root: &Path, marker: &str, saved: Option<&Path>) -> Result<()> {
    println!("Private runtime at {}", root.display());
    stage(source, root, true)?;
    fs::create_dir(root.join("worlds"))?;
    fs::create_dir_all(root.join("content/Avatar Graphics"))?;
    let checkpoint = root.join(CHECKPOINT);
    let role = if let Some(original) = saved {
        for name in ["runtimecheck.vwc", "gallery.json"] {
            let source = original.with_file_name(name);
            let dest = checkpoint.with_file_name(name);
            let mut output = File::create_new(&dest)?;
            let bytes = io::copy(&mut File::open(&source)?, &mut output)?;
            output.sync_all()?;
            require(bytes > 0 && fs::read(source)? == fs::read(dest)?, "Checkpoint copy differs")?;
            println!("Verified byte-identical relocated {name} ({bytes} bytes)");
        }
        touch(root, "resume")?;
        "restore"
    } else { "create" };
    Worker::launch(root, role, 0)?.finish(root, None)?;
    require(checkpoint.metadata()?.len() > 0, "Empty checkpoint")?;
    let port = TcpListener::bind(("127.0.0.1", 0))?.local_addr()?.port();
    let mut server = Worker::launch(root, "serve", port)?;
    let result = (|| {
        wait(root, 16, "ready", || {
            server.alive()?;
            root.join("ready").try_exists()
        })?;
        let mut play = Worker::launch(root, "play", port)?;
        let outcome = interact(root, &mut server, &mut play, marker, saved.is_some());
        let leave = play.finish(root, Some("leave"));
        outcome.and(leave)
    })();
    let stop = server.finish(root, Some("stop"));
    result.and(stop)?;
    let bytes = checkpoint.metadata()?.len();
    require(bytes > 0, "No checkpoint after shutdown")?;
    println!("Clean shutdown, {bytes} checkpoint bytes");
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args_os().collect();
    require(args.len() == 3, "openvworlds-lab-check.exe <Lab runtime> <external temporary parent>")?;
    let source = std::path::absolute(&args[1])?;
    let parent = std::path::absolute(&args[2])?;
    require(!parent.canonicalize()?.starts_with(source.canonicalize()?), "Use separate scratch")?;
    for name in ["runtime.exe", "runtime.manifest", "vwsystem.dll", "openvworlds_view.exe"] {
        require(source.join(name).is_file(), "Incomplete 3D Lab runtime")?;
    }
    let marker = format!("rust-{}-{}", process::id(), SystemTime::now()
        .duration_since(UNIX_EPOCH).map_err(Error::other)?.as_millis());
    let run = parent.join(&marker);
    fs::create_dir(&run)?;
    let original = run.join("vwcheck-create");
    let restored = run.join("vwcheck-restore");
    let started = Instant::now();
    println!("Modern TCP 127.0.0.1 only, isolated Lab workers, no viewer");
    session(&source, &original, &marker, None)?;
    let checkpoint = original.join(CHECKPOINT);
    session(&source, &restored, &marker, Some(&checkpoint))?;
    println!("PASS two logins twice, speech, Gallery walk, both profiles and rooms restored, chat cleared, {:.2}s",
             started.elapsed().as_secs_f32());
    Ok(())
}

#[test]
fn restore_keeps_the_gallery_and_clears_chat() {
    let resumed = expected("run-42", Stage::Restored);
    assert!(resumed.contains(r#""room": "Gallery", "x": 1.25, "z": 2.0"#));
    assert_eq!(resumed, expected("run-42", Stage::Gallery).replace(
        r#"{"who": "Alice", "text": "chat-run-42", "room": "Lobby"}"#, ""));
    assert_ne!(resumed, expected("run-42", Stage::New));
    assert_ne!(resumed, expected("run-43", Stage::Restored));
}
