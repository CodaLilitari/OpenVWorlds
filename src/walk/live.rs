// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
//! Private Lab feed and optional movement requests. Nothing is written to disk by this viewer.
//! One version tag and one bounded design line, then two validated poses per line.
use super::tour::{Actor, Frame, Visit};
use openvworlds_design::LIMIT;
use serde_json::Value;
use std::io::{self, BufRead, Error, Read, Result};
use std::sync::mpsc::{sync_channel, Receiver, TryRecvError};

fn line(reader: &mut impl BufRead, limit: usize) -> Result<Vec<u8>> {
    let mut data = Vec::new();
    reader.take(limit as u64 + 1).read_until(b'\n', &mut data)?;
    if data.pop() != Some(b'\n') {
        return Err(Error::other("Incomplete or oversized Lab update"));
    }
    Ok(data)
}
fn header(reader: &mut impl BufRead) -> Result<Visit> {
    if line(reader, 32)? != b"OVW-LIVE/1" {
        return Err(Error::other("Expected a live Lab session"));
    }
    Visit::parse(&line(reader, LIMIT)?, false)
}
fn pose(reader: &mut impl BufRead) -> Result<Frame> {
    let pair: Value = serde_json::from_slice(&line(reader, 1024)?)?;
    if pair.as_array().is_none_or(|a| a.len() != 2) {
        return Err(Error::other("Expected two players"));
    }
    Ok(Frame {
        ms: 0,
        actors: [Actor::read(&pair[0])?, Actor::read(&pair[1])?],
    })
}
// The optional return pipe carries fixed movement requests only. Incoming
// frames remain authoritative, even when the user holds a key down.
use std::io::Write;
use std::sync::mpsc::SyncSender;
use std::time::{Duration, Instant};

#[derive(Clone, Copy)]
pub enum Motion {
    Left, Right, Up, Down, Portal,
}
impl Motion {
    pub fn key(k: usize) -> Option<Self> {
        Some(match k {
            0x41 | 0x25 => Self::Left,
            0x44 | 0x27 => Self::Right,
            0x57 | 0x26 => Self::Up,
            0x53 | 0x28 => Self::Down,
            0x0d => Self::Portal,
            _ => return None,
        })
    }
}

#[derive(Clone, Copy, PartialEq)]
pub enum MoveMode {
    Legacy,
    Guarded,
}

pub struct Controls {
    mode: MoveMode,
    sender: SyncSender<String>,
    pub enabled: bool,
    waiting: Option<(usize, Actor, Instant)>,
    note: &'static str,
}

impl Controls {
    fn new(sender: SyncSender<String>, mode: MoveMode) -> Self {
        Self { sender, mode, enabled: false, waiting: None, note: "" }
    }
    fn start(mode: MoveMode) -> Result<Self> {
        let (tx, rx) = sync_channel::<String>(1);
        std::thread::Builder::new().name("Lab input".into()).spawn(move || {
            let mut output = io::stdout().lock();
            for request in rx {
                if output.write_all(request.as_bytes()).and_then(|_| output.flush()).is_err() {
                    break;
                }
            }
        })?;
        Ok(Self::new(tx, mode))
    }
    pub fn set(&mut self, active: bool) {
        self.enabled = active;
        self.note = "";
    }
    pub fn status(&self) -> &'static str {
        if self.waiting.is_some() { "Waiting for Lab" } else { self.note }
    }
    fn update(&mut self, frame: Frame, now: Instant) -> bool {
        let Some((index, origin, sent)) = self.waiting else { return false };
        let current = frame.actors[index];
        let moved = (current.room, current.x, current.z) != (origin.room, origin.x, origin.z);
        if moved || (self.mode == MoveMode::Guarded && current != origin) {
            self.note = "";
        } else if now.duration_since(sent) >= Duration::from_secs(2) {
            self.note = "No movement observed";
        } else {
            return false;
        }
        self.waiting = None;
        true
    }
    pub fn request(&mut self, index: usize, origin: Actor, motion: Motion) {
        if !self.enabled || self.waiting.is_some() { return; }
        let name = ["Alice", "Bob"][index];
        let (verb, edge) = match motion {
            Motion::Left => ("Left", origin.x <= -4.),
            Motion::Right => ("Right", origin.x >= 4.),
            Motion::Down => ("Down", origin.z <= -3.),
            Motion::Up => ("Up", origin.z >= 3.),
            Motion::Portal => ("Portal", false),
        };
        if edge {
            self.note = "Edge of map";
            return;
        }
        let line = match self.mode {
            MoveMode::Legacy => format!("OVW-MOVE/1 {name} {} {} {} {verb}\n",
                                        origin.room, origin.x, origin.z),
            MoveMode::Guarded => format!("OVW-MOVE/2 {name} {} {} {} {} {} {verb}\n",
                                         origin.room, origin.x, origin.z, origin.dx, origin.dz),
        };
        if self.sender.try_send(line).is_ok() {
            self.waiting = Some((index, origin, Instant::now()));
            self.note = "";
        } else {
            self.note = "Movement link unavailable";
        }
    }
}

pub struct Feed {
    pub current: Frame,
    pub follow: bool,
    pub controls: Option<Controls>,
    updates: Receiver<Frame>,
}
impl Feed {
    pub fn start(mode: Option<MoveMode>) -> Result<(Visit, Self)> {
        let input = io::stdin();
        let visit = header(&mut input.lock())?;
        let current = pose(&mut input.lock())?;
        let (tx, updates) = sync_channel(1);
        std::thread::Builder::new()
            .name("Lab feed".into())
            .spawn(move || {
                let mut reader = input.lock();
                while let Ok(frame) = pose(&mut reader) {
                    if tx.send(frame).is_err() {
                        break;
                    }
                }
            })?;
        Ok((
            visit,
            Self {
                current,
                follow: true,
                controls: mode.map(Controls::start).transpose()?,
                updates,
            },
        ))
    }
    pub fn poll(&mut self) -> Change {
        let change = match self.updates.try_recv() {
            Ok(next) => {
                self.current = next;
                Change::Update
            }
            Err(TryRecvError::Empty) => Change::Idle,
            Err(TryRecvError::Disconnected) => Change::End,
        };
        if let Some(ctrl) = &mut self.controls {
            if ctrl.update(self.current, Instant::now()) && change == Change::Idle {
                return Change::Update;
            }
        }
        change
    }
}
#[derive(Debug, PartialEq)]
pub enum Change {
    Idle,
    Update,
    End,
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn controls_must_be_enabled_and_wait_for_player() {
        let (tx, rx) = sync_channel(1);
        let mut c = Controls::new(tx, MoveMode::Legacy);
        let mut f = Frame::default();
        c.request(1, f.actors[1], Motion::Down);
        assert!(rx.try_recv().is_err());
        c.set(true);
        c.request(1, f.actors[1], Motion::Down);
        assert_eq!(rx.try_recv().unwrap(), "OVW-MOVE/1 Bob Lobby 1.5 3 Down\n");
        f.actors[0].z -= 0.5;
        f.actors[1].dx = 1.;
        assert!(!c.update(f,Instant::now()));
        c.request(1, f.actors[1], Motion::Portal);
        assert!(rx.try_recv().is_err());
        f.actors[1].z -= 0.5;
        assert!(c.update(f, Instant::now()));
        c.request(1, f.actors[1], Motion::Portal);
        assert_eq!(rx.try_recv().unwrap(), "OVW-MOVE/1 Bob Lobby 1.5 2.5 Portal\n");
        f.actors[1].room = "Gallery";
        assert!(c.update(f, Instant::now()));
        assert_eq!(c.status(), "");
    }

    #[test]
    fn guarded_moves_capture_and_release_on_a_turn() {
        let (tx, rx) = sync_channel(1);
        let mut c = Controls::new(tx, MoveMode::Guarded);
        c.set(true);
        let mut f = Frame::default();
        c.request(1, f.actors[1], Motion::Right);
        assert_eq!(rx.try_recv().unwrap(), "OVW-MOVE/2 Bob Lobby 1.5 3 0 -1 Right\n");
        assert!(!c.update(f, Instant::now()));
        f.actors[1].dx = 1.;
        f.actors[1].dz = 0.;
        assert!(c.update(f, Instant::now()));
        c.request(1, f.actors[1], Motion::Portal);
        assert_eq!(rx.try_recv().unwrap(), "OVW-MOVE/2 Bob Lobby 1.5 3 1 0 Portal\n");
    }

    #[test]
    fn edge_and_timeout_do_not_invent_motion_or_retry() {
        let (tx, rx) = sync_channel(1);
        let mut c = Controls::new(tx, MoveMode::Legacy);
        c.set(true);
        let f = Frame::default();
        c.request(0, f.actors[0], Motion::Up);
        assert_eq!(c.status(), "Edge of map");
        c.request(0, f.actors[0], Motion::Left);
        assert_eq!(rx.try_recv().unwrap(), "OVW-MOVE/1 Alice Lobby -1.5 3 Left\n");
        assert!(c.update(f, Instant::now() + Duration::from_secs(3)));
        assert_eq!(c.status(), "No movement observed");
        assert!(rx.try_recv().is_err());
        drop(rx);
        c.request(0, f.actors[0], Motion::Right);
        assert_eq!(c.status(), "Movement link unavailable");
    }
    #[test]
    fn limit_requires_line_terminator() {
        assert_eq!(line(&mut &b"abcd\n"[..], 4).unwrap(), b"abcd");
        assert!(line(&mut &b"abcde\n"[..], 4).is_err());
        assert!(line(&mut &b"abc"[..], 4).is_err());
        assert!(header(&mut &b"OVW-LIVE/2\n{}\n"[..]).is_err());
        assert!(header(&mut &b"OVW-LIVE/1\n{}\n"[..]).is_err());
    }
    #[test]
    fn two_players_only() {
        let data = b"[[\"Lobby\",1,0,1,0],[\"Gallery\",-2,3,0,-1]]\n";
        let f = pose(&mut &data[..]).unwrap();
        assert_eq!(f.actors[1].room, "Gallery");
        for msg in [
            "[]",
            "[{},{}]",
            r#"[["Lobby",1,0,1,0],["Gallery",-2,3,0,-1],{}]"#,
            r#"[["Lobby",1,0,1,0],["Gallery",-2,3,0,0]]"#,
        ] {
            assert!(pose(&mut format!("{msg}\n").as_bytes()).is_err());
        }
    }
    #[test]
    fn close_is_distinct_from_idle() {
        let (tx, updates) = sync_channel(1);
        let mut feed = Feed {
            current: Frame::default(),
            follow: true,
            controls: None,
            updates,
        };
        assert_eq!(feed.poll(), Change::Idle);
        let mut f = Frame::default();
        f.actors[1].room = "Gallery";
        tx.send(f).unwrap();
        drop(tx);
        assert_eq!(feed.poll(), Change::Update);
        assert_eq!(feed.current.actors[1].room, "Gallery");
        assert_eq!(feed.poll(), Change::End);
    }
}
