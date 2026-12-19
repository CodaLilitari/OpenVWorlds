// OpenVWorlds Lab. Microsoft Research Source License, see ../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
use super::{require, world, Server, NO_WINDOW};
use std::{
    fs,
    io::{self, BufRead, BufReader, Error, Result, Write},
    os::windows::process::CommandExt,
    path::Path,
    process::{Command, Stdio},
    sync::mpsc::{self, Receiver, RecvTimeoutError, SyncSender},
    thread,
    time::{Duration, Instant},
};

const STEP: Duration = Duration::from_millis(35);

enum Event {
    Input(String),
    Player(String),
    Closed,
    PlayerClosed,
    Fault(Error),
}

// Neither a waiting GUI nor an idle player pipe should block the watchdog.
// Only the two fixed pipes can produce control messages.
fn pump(reader: impl io::Read + Send + 'static, events: SyncSender<Event>, gui: bool) {
    thread::spawn(move || {
        let mut input = BufReader::new(reader);
        loop {
            let mut line = String::new();
            let item = match input.read_line(&mut line) {
                Ok(0) if gui => Event::Closed,
                Ok(0) => Event::PlayerClosed,
                Ok(_) if !line.ends_with('\n') => Event::Fault(Error::other("Incomplete record")),
                Ok(_) => {
                    line.pop();
                    if line.ends_with('\r') { line.pop(); }
                    if gui { Event::Input(line) } else { Event::Player(line) }
                }
                Err(e) => Event::Fault(e),
            };
            let end = matches!(item, Event::Closed | Event::PlayerClosed | Event::Fault(_));
            // Read trailing worker updates until EOF during a normal close.
            if (events.send(item).is_err() && gui) || end { return; }
        }
    });
}

#[derive(Default)]
struct Batch {
    positions: Option<world::Positions>,
    count: u64,
    flushing: bool,
    confirmed: bool,
}

impl Batch {
    fn command(&mut self, line: &str, mut pipe: impl Write) -> Result<()> {
        require(!self.flushing, "Command after flush")?;
        if let Some(action) = line.strip_prefix("OVW/2 ACT ") {
            require(self.positions.is_some(), "World command not enabled")?;
            world::send(action, &mut pipe)?;
            self.count += 1;
        } else if let Some(action) = line.strip_prefix("OVW/2 DO ") {
            require(self.positions.is_none(), "Expected a typed action")?;
            require(action.starts_with('{') && action.ends_with('}') && !action.contains(['\r','\n']),
                    "Expected one action record")?;
            writeln!(pipe, "{action}")?;
            self.count += 1;
        } else {
            require(line == format!("OVW/2 FLUSH {}", self.count), "Unexpected command count")?;
            if self.positions.is_some() {
                writeln!(pipe, r#"{{"op":"flush","count":{},"positions":true}}"#, self.count)?;
            } else {
                writeln!(pipe, r#"{{"op":"flush","count":{}}}"#, self.count)?;
            }
            self.flushing = true;
        }
        pipe.flush()
    }

    fn reply(&mut self, line: &str, mut output: impl Write) -> Result<()> {
        if line.starts_with('{') && line.ends_with('}') {
            writeln!(output, "OVW/2 STATE {line}")?;
        } else if let Some(point) = line.strip_prefix("OVW/2 POINT ") {
            require(self.flushing && !self.confirmed, "Unexpected return point")?;
            self.positions.as_mut().ok_or_else(|| Error::other("Unexpected position record"))?
                .observe(point)?;
        } else {
            require(self.flushing && !self.confirmed &&
                    line == format!("OVW/2 APPLIED {}", self.count),
                    "Missing or stale player receipt")?;
            if let Some(positions) = &self.positions {
                require(positions.complete(), "Missing player position")?;
            }
            self.confirmed = true;
            writeln!(output, "OVW/2 FLUSHED {}", self.count)?;
        }
        output.flush()
    }
}

fn wait_for(child: &mut Server, seconds: u64, name: &str) -> Result<()> {
    let start = Instant::now();
    loop {
        if let Some(status) = child.0.try_wait()? {
            return require(status.success(), &format!("{name} failed on shutdown ({status})"));
        }
        require(start.elapsed().as_secs() < seconds, &format!("{name} did not shut down"))?;
        thread::sleep(STEP);
    }
}

fn start_players(root: &Path, port: u16, events: SyncSender<Event>) -> Result<Server> {
    let mut players = Server(Command::new(root.join("runtime.exe"))
        .current_dir(root)
        .arg("play-stream").arg(port.to_string())
        .env("VWORLDS_NET_MODE", "modern").env("VWORLDS_NET_BIND", "127.0.0.1")
        .env("PYINSTALLER_RESET_ENVIRONMENT", "1")
        .stdin(Stdio::piped()).stdout(Stdio::piped())
        .stderr(fs::File::create(root.join("players.log"))?)
        .creation_flags(NO_WINDOW).spawn()?);
    pump(players.0.stdout.take().unwrap(), events, false);
    Ok(players)
}

// The native 3D viewer belongs to the GUI. Keep the server alive while
// that process disconnects, even when the two map users have left already.
fn wait_for_viewer(rx: &Receiver<Event>) -> Result<()> {
    let deadline = Instant::now() + Duration::from_secs(9);
    loop {
        let remaining = deadline.saturating_duration_since(Instant::now());
        require(!remaining.is_zero(), "Viewer shutdown timed out")?;
        match rx.recv_timeout(remaining) {
            Ok(Event::Input(line)) if line == "OVW/2 VIEW-CLOSED" => return Ok(()),
            Ok(Event::PlayerClosed) => continue,
            Ok(Event::Player(line)) if line.starts_with('{') && line.ends_with('}') => continue,
            Ok(Event::Fault(error)) => return Err(error),
            _ => return Err(Error::other("Viewer shutdown was not confirmed")),
        }
    }
}

pub(super) fn run(root: &Path, port: u16, server: &mut Server) -> Result<()> {
    let (tx, rx) = mpsc::sync_channel(32);
    pump(io::stdin(), tx.clone(), true);
    let mut players: Option<Server> = None;
    let mut batch = Batch::default();
    if root.join("world-state").is_file() {
        batch.positions = Some(world::Positions::default());
    }
    let start = Instant::now();
    let mut out = io::stdout().lock();
    let result = (|| -> Result<()> {
        loop {
            require(server.0.try_wait()?.is_none(), "Local server exited unexpectedly")?;
            if let Some(p) = &mut players {
                require(p.0.try_wait()?.is_none(), "Local players disconnected")?;
            } else {
                require(start.elapsed().as_secs() < 16, "Server startup timed out")?;
                if root.join("ready").is_file() {
                    players = Some(start_players(root, port, tx.clone())?);
                    writeln!(out, "OVW/2 READY {port}")?;
                    out.flush()?;
                }
            }
            match rx.recv_timeout(STEP) {
                Ok(Event::PlayerClosed) => {
                    return Err(Error::other("Player stream closed unexpectedly"));
                }
                Ok(Event::Input(line)) if line == "OVW/2 CLOSE-VIEW" => {
                    fs::write(root.join("leave"), [])?;
                    return wait_for_viewer(&rx);
                }
                Ok(Event::Input(line)) if line == "OVW/2 CLOSE" => return Ok(()),
                Ok(Event::Input(line)) => {
                    let p = players.as_mut().ok_or_else(|| Error::other("Players not started"))?;
                    batch.command(&line, p.0.stdin.as_mut().unwrap())?;
                }
                Ok(Event::Player(line)) => batch.reply(&line, &mut out)?,
                Ok(Event::Fault(e)) => return Err(e),
                Ok(Event::Closed) | Err(RecvTimeoutError::Disconnected) =>
                    return Err(Error::other("Controller disappeared")),
                Err(RecvTimeoutError::Timeout) => {}
            }
        }
    })();

    // Drain both sides even on a protocol error. No failed run publishes a
    // commit receipt. The per-process guards reap stalled children on return.
    drop(rx);
    let leave = fs::write(root.join("leave"), []);
    let left = if let Some(p) = &mut players {
        drop(p.0.stdin.take());
        wait_for(p, 6, "Players")
    } else { Ok(()) };
    fs::write(root.join("stop"), [])?;
    let stopped = wait_for(server, 6, "Server");
    result?;
    leave?;
    left?;
    stopped?;
    if batch.confirmed {
        if let Some(positions) = &batch.positions {
            positions.persist(root)?;
        }
        writeln!(out, "OVW/2 STOPPED {}", batch.count)?;
    } else {
        require(!batch.flushing, "Closed before flush confirmation")?;
        writeln!(out, "OVW/2 CLOSED")?;
    }
    out.flush()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn viewer_needs_separate_confirmation() {
        let (tx, rx) = mpsc::sync_channel(4);
        tx.send(Event::PlayerClosed).unwrap();
        tx.send(Event::Input("OVW/2 CLOSE".into())).unwrap();
        assert!(wait_for_viewer(&rx).is_err());
        tx.send(Event::PlayerClosed).unwrap();
        tx.send(Event::Input("OVW/2 VIEW-CLOSED".into())).unwrap();
        assert!(wait_for_viewer(&rx).is_ok());
        drop(tx);
        assert!(wait_for_viewer(&rx).is_err());
    }

    #[test]
    fn typed_flush_requires_both_return_points() {
        let mut b = Batch { positions: Some(world::Positions::default()), ..Batch::default() };
        let mut worker = vec![];
        let mut reply = vec![];
        assert!(b.command("OVW/2 DO {}", &mut worker).is_err());
        b.command("OVW/2 ACT Alice STEP Down", &mut worker).unwrap();
        b.command("OVW/2 FLUSH 1", &mut worker).unwrap();
        assert!(String::from_utf8(worker).unwrap().contains("\"positions\":true"));
        b.reply("OVW/2 POINT Alice Lobby", &mut reply).unwrap();
        assert!(b.reply("OVW/2 APPLIED 1", &mut reply).is_err());
        assert!(reply.is_empty());
        b.reply("OVW/2 POINT Bob Gallery 1 2 0 -1", &mut reply).unwrap();
        b.reply("OVW/2 APPLIED 1", &mut reply).unwrap();
        assert_eq!(reply, b"OVW/2 FLUSHED 1\n");
    }

    #[test]
    fn exactly_one_receipt_per_batch() {
        let mut b = Batch::default();
        let mut player = Vec::new();
        let mut gui = Vec::new();
        assert!(b.reply("OVW/2 APPLIED 0", &mut gui).is_err());
        b.command(r#"OVW/2 DO {"op":"walk","x":1}"#, &mut player).unwrap();
        assert!(b.command("OVW/2 FLUSH 0", &mut player).is_err());
        b.command("OVW/2 FLUSH 1", &mut player).unwrap();
        assert!(b.command("OVW/2 DO {}", &mut player).is_err());
        assert!(b.reply("OVW/2 APPLIED 2", &mut gui).is_err());
        b.reply("OVW/2 APPLIED 1", &mut gui).unwrap();
        assert!(b.reply("OVW/2 APPLIED 1", &mut gui).is_err());
        assert_eq!(gui, b"OVW/2 FLUSHED 1\n");
        assert_eq!(player, b"{\"op\":\"walk\",\"x\":1}\n{\"op\":\"flush\",\"count\":1}\n");
    }

    #[test]
    fn malformed_records_cannot_acknowledge_commands() {
        let mut b = Batch::default();
        for wrong in ["OVW/1 CLOSE", "OVW/2 DO {}\n{}", "OVW/2 FLUSH -1"] {
            assert!(b.command(wrong, io::sink()).is_err());
        }
        b.command("OVW/2 FLUSH 0", io::sink()).unwrap();
        let mut reply = Vec::new();
        b.reply(r#"{"flushed":true}"#, &mut reply).unwrap();
        assert!(!b.confirmed);
        assert!(b.reply("OVW/1 STOPPED", &mut reply).is_err());
        assert!(b.reply("OVW/2 APPLIED 0x", &mut reply).is_err());
        b.reply("OVW/2 APPLIED 0", &mut reply).unwrap();
        assert!(b.confirmed);
    }
}
