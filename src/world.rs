// OpenVWorlds Lab. Microsoft Research Source License, see ../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
use super::require;
use std::{fs, io::{Error, Result, Write}, path::Path};

#[derive(Debug, Clone, Copy, PartialEq)]
enum Player { Alice, Bob }

impl Player {
    fn read(word: &str) -> Result<Self> {
        match word {
            "Alice" => Ok(Self::Alice),
            "Bob" => Ok(Self::Bob),
            _ => Err(Error::other("Unknown map player")),
        }
    }

    fn name(self) -> &'static str {
        match self {
            Self::Alice => "Alice",
            Self::Bob => "Bob",
        }
    }
}

fn coordinate(word: &str) -> Result<f64> {
    let value = word.parse::<f64>().map_err(|_| Error::other("Expected a coordinate"))?;
    require((-8.0..=8.0).contains(&value), "Position outside world")?;
    Ok(value)
}

#[derive(Debug, PartialEq)]
enum Edit {
    Walk(f64, f64),
    Step(i8, i8),
    Portal(&'static str),
    Say(String),
    Profile(String),
}

// Text enters as one hex-encoded UTF-8 field. Preserve leading spaces, CR,
// LF and Unicode without interpreting either message text or JSON as commands.
fn payload(word: &str) -> Result<String> {
    require(word.len() <= 3200 && word.len() % 2 == 0, "Invalid text length")?;
    require(word.bytes().all(|b| b.is_ascii_hexdigit()), "Invalid text field")?;
    let bytes = (0..word.len()).step_by(2)
        .map(|i| u8::from_str_radix(&word[i..i + 2], 16))
        .collect::<std::result::Result<Vec<_>, _>>()
        .map_err(|_| Error::other("Invalid text field"))?;
    let text = String::from_utf8(bytes).map_err(|_| Error::other("Expected UTF-8"))?;
    require(text.chars().count() <= 400 && !text.contains('\0'), "Invalid chat or profile text")?;
    Ok(text)
}

fn quoted(s: &str) -> String {
    let mut out = String::from("\"");
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\0'..='\x1f' => out.push_str(&format!("\\u{:04x}", ch as u32)),
            _ => out.push(ch),
        }
    }
    out.push('"');
    out
}

pub fn send(record: &str, mut pipe: impl Write) -> Result<()> {
    let (name, command) = record.split_once(' ').ok_or_else(|| Error::other("Missing action"))?;
    let who = Player::read(name)?;
    // The map still uses ordinary actions. Only the live viewer supplies a
    // pose precondition. Keep it in the same record all the way to execution.
    let fields = command.split(' ').collect::<Vec<_>>();
    let (action, guard) = match fields.as_slice() {
        ["STEP" | "PORTAL", _, "IF", room @ ("Lobby" | "Gallery"), x, z, dx, dz] => {
            let (x, z) = (coordinate(x)?, coordinate(z)?);
            let (dx, dz) = (coordinate(dx)?, coordinate(dz)?);
            require((dx.hypot(dz) - 1.0).abs() <= 0.001, "Invalid Walk direction")?;
            let guard = format!(r#","origin":["{room}",{x},{z},{dx},{dz}]"#);
            (&fields[..2], guard)
        }
        _ => (fields.as_slice(), String::new()),
    };
    let edit = match action {
        ["WALK", x, z] => Edit::Walk(coordinate(x)?, coordinate(z)?),
        ["STEP", "Left"] => Edit::Step(-1, 0),
        ["STEP", "Right"] => Edit::Step(1, 0),
        ["STEP", "Up"] => Edit::Step(0, 1),
        ["STEP", "Down"] => Edit::Step(0, -1),
        ["PORTAL", "ToGallery"] => Edit::Portal("ToGallery"),
        ["PORTAL", "ToLobby"] => Edit::Portal("ToLobby"),
        ["SAY", text] => Edit::Say(payload(text)?),
        ["PROFILE", text] => Edit::Profile(payload(text)?),
        _ => return Err(Error::other("Invalid world action")),
    };
    let body = match edit {
        Edit::Walk(x, z) => format!(r#""op":"walk","x":{x},"z":{z}"#),
        Edit::Step(dx, dz) => format!(r#""op":"step","dx":{dx},"dz":{dz}"#),
        Edit::Portal(door) => format!(r#""op":"portal","door":"{door}""#),
        Edit::Say(text) => format!(r#""op":"say","text":{}"#, quoted(&text)),
        Edit::Profile(text) => format!(r#""op":"profile","text":{}"#, quoted(&text)),
    };
    writeln!(pipe, r#"{{"name":"{}",{body}{guard}}}"#, who.name())
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum ReturnPoint {
    Lobby,  // Native VWC persistence already restores this room.
    Gallery([f64; 4]),
}

#[derive(Default)]
pub struct Positions {
    alice: Option<ReturnPoint>,
    bob: Option<ReturnPoint>,
}

impl Positions {
    pub fn observe(&mut self, record: &str) -> Result<()> {
        let (name, pose) = record.split_once(' ').ok_or_else(|| Error::other("Missing room"))?;
        let slot = match Player::read(name)? {
            Player::Alice => &mut self.alice,
            Player::Bob => &mut self.bob,
        };
        require(slot.is_none(), "Duplicate player position")?;
        *slot = Some(match pose.split(' ').collect::<Vec<_>>().as_slice() {
            ["Lobby"] => ReturnPoint::Lobby,
            ["Gallery", x, z, dx, dz] => {
                let (dx, dz) = (coordinate(dx)?, coordinate(dz)?);
                require((dx.hypot(dz) - 1.0).abs() <= 0.001, "Invalid Gallery direction")?;
                ReturnPoint::Gallery([coordinate(x)?, coordinate(z)?, dx, dz])
            }
            _ => return Err(Error::other("Invalid return point")),
        });
        Ok(())
    }

    pub fn complete(&self) -> bool {
        self.alice.is_some() && self.bob.is_some()
    }

    fn gallery(&self) -> Result<Option<String>> {
        require(self.complete(), "Missing player position")?;
        let mut rows = Vec::new();
        for (player, point) in [(Player::Alice, self.alice), (Player::Bob, self.bob)] {
            if let Some(ReturnPoint::Gallery([x,z,dx,dz])) = point {
                rows.push(format!(r#""{}":[{x},{z},{dx},{dz}]"#, player.name()));
            }
        }
        Ok((!rows.is_empty()).then(|| format!("{{{}}}", rows.join(","))))
    }

    // Only the disposable session directory is writable here. The desktop
    // publishes a new user-visible copy only after receiving STOPPED.
    pub fn persist(&self, root: &Path) -> Result<()> {
        let target = root.join("worlds/gallery.json");
        match self.gallery()? {
            Some(text) => {
                let stage = target.with_extension("pending");
                fs::write(&stage, text)?;
                fs::rename(stage, target)
            }
            None => match fs::remove_file(target) {
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
                outcome => outcome,
            },
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_map_players_and_known_actions() {
        for s in ["Visitor WALK 0 0", "Alice STEP Back", "Bob WALK NaN 0",
                  "Bob WALK 0 -8.01", "Alice PORTAL ToSecret", "Alice SAY 00",
                  "Alice SAY +1", "Alice SAY ff", "Bob SAY f", "Bob PROFILE abcd0", "Alice FLUSH 1"] {
            let mut bytes = vec![];
            assert!(send(s, &mut bytes).is_err(), "{s}");
            assert!(bytes.is_empty());
        }
        assert!(send(&format!("Alice SAY {}", "61".repeat(401)),std::io::sink()).is_err());
    }

    #[test]
    fn walk_conditions_stay_with_the_action() {
        let mut bytes = vec![];
        send("Alice STEP Down IF Lobby -1.5 3 0 -1", &mut bytes).unwrap();
        send("Bob PORTAL ToLobby IF Gallery 0.01 2 0.6 0.8", &mut bytes).unwrap();
        let rows = String::from_utf8(bytes).unwrap();
        let actual: Vec<serde_json::Value> = rows.lines()
            .map(|line| serde_json::from_str(line).unwrap()).collect();
        assert_eq!(actual, vec![
            serde_json::json!({"name":"Alice","op":"step","dx":0,"dz":-1,"origin":["Lobby",-1.5,3,0,-1]}),
            serde_json::json!({"name":"Bob","op":"portal","door":"ToLobby","origin":["Gallery",0.01,2,0.6,0.8]}),
        ]);
        for s in ["Bob STEP Right IF Lobby 0 0 0", "Bob STEP Right IF Gallery 0 0 1 1",
                  "Bob STEP Right IF Lobby 9 0 0 -1", "Bob STEP Down IF Guest 0 0 1 0",
                  "Bob SAY 61 IF Lobby 0 0 1 0", "Alice WALK 0 0 IF Lobby 0 0 1 0",
                  "Alice PORTAL ToGallery IF Lobby NaN 2 0 1", "Alice STEP Up IF Lobby 0 0 1 0 extra"] {
            let mut sink = vec![];
            assert!(send(s, &mut sink).is_err() && sink.is_empty(), "{s}");
        }
    }

    #[test]
    fn preserves_user_text_in_one_worker_record() {
        let mut data = vec![];
        send("Alice SAY 22f09f8c855c0a", &mut data).unwrap();
        assert_eq!(String::from_utf8(data).unwrap(),
                   "{\"name\":\"Alice\",\"op\":\"say\",\"text\":\"\\\"🌅\\\\\\u000a\"}\n");
        assert_eq!(payload("").unwrap(), "");
    }

    #[test]
    fn compound_positions_only_publish_when_complete() {
        let mut pos = Positions::default();
        assert!(pos.observe("Alice Gallery 1 1 0 0").is_err());
        assert!(pos.observe("Alice Gallery 9 1 1 0").is_err());
        pos.observe("Bob Gallery 1.25 2.5 0 -1").unwrap();
        assert!(pos.observe("Bob Lobby").is_err());
        assert!(pos.gallery().is_err());
        pos.observe("Alice Lobby").unwrap();
        assert_eq!(pos.gallery().unwrap().as_deref(), Some(r#"{"Bob":[1.25,2.5,0,-1]}"#));
        let mut clear = Positions::default();
        clear.observe("Alice Lobby").unwrap();
        clear.observe("Bob Lobby").unwrap();
        assert_eq!(clear.gallery().unwrap(), None);
    }
}
