// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
//! Read-only Lab movement snapshots. No world, profile or server state.
use openvworlds_design::{load_art, Surface, LIMIT};
use serde_json::Value;
use std::{
    fs::File,
    io::{Error, Read, Result},
    path::Path,
};

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Actor {
    pub room: &'static str,
    pub x: f32,
    pub z: f32,
    pub dx: f32,
    pub dz: f32,
}

fn invalid() -> Error {
    Error::other("Invalid Lab tour. Open a .vwtour saved by OpenVWorlds Lab.")
}

impl Actor {
    pub(super) fn read(data: &Value) -> Result<Self> {
        let [room, x, z, dx, dz] = data.as_array().ok_or_else(invalid)?.as_slice() else {
            return Err(invalid());
        };
        let coord = |v: &Value| v.as_f64().filter(|n| n.abs() <= 8.).ok_or_else(invalid);
        let (dx, dz) = (coord(dx)?, coord(dz)?);
        if (dx.hypot(dz) - 1.).abs() > 0.001 {
            return Err(invalid());
        }
        Ok(Self {
            room: match room.as_str() {
                Some("Lobby") => "Lobby",
                Some("Gallery") => "Gallery",
                _ => return Err(invalid()),
            },
            x: coord(x)? as f32,
            z: coord(z)? as f32,
            dx: dx as f32,
            dz: dz as f32,
        })
    }
}

#[derive(Clone, Copy)]
pub struct Frame {
    pub ms: u64,
    pub actors: [Actor; 2],
}
impl Default for Frame {
    fn default() -> Self {
        let actors = [-1.5, 1.5].map(|x| Actor {
            room: "Lobby",
            x,
            z: 3.,
            dx: 0.,
            dz: -1.,
        });
        Self { ms: 0, actors }
    }
}

fn frames(data: &Value) -> Result<Vec<Frame>> {
    let seq = data
        .as_array()
        .filter(|v| (1..=512).contains(&v.len()))
        .ok_or_else(invalid)?;
    let mut list = Vec::with_capacity(seq.len());
    let mut prev = None;
    for row in seq {
        let [ms, a, b] = row.as_array().ok_or_else(invalid)?.as_slice() else {
            return Err(invalid());
        };
        let ms = ms.as_u64().ok_or_else(invalid)?;
        if prev.map_or(ms != 0, |t| ms <= t) {
            return Err(invalid());
        }
        list.push(Frame {
            ms,
            actors: [Actor::read(a)?, Actor::read(b)?],
        });
        prev = Some(ms);
    }
    Ok(list)
}

pub struct Visit {
    pub objects: Vec<Surface>,
    pub colors: Value,
    pub steps: Vec<Frame>,
}
impl Visit {
    pub fn open(path: &Path) -> Result<Self> {
        let ext = path.extension().unwrap_or_default();
        let tour = ext.eq_ignore_ascii_case("vwtour");
        if !tour && !ext.eq_ignore_ascii_case("vwdesign") {
            return Err(Error::other("Choose a .vwdesign or .vwtour file."));
        }
        let input = File::open(path)?;
        if !input.metadata()?.is_file() {
            return Err(invalid());
        }
        let mut data = Vec::new();
        let limit = LIMIT + if tour { 128 * 1024 } else { 0 };
        input.take((limit + 1) as u64).read_to_end(&mut data)?;
        if data.len() > limit {
            return Err(Error::other("Document exceeds size limit"));
        }
        Self::parse(&data, tour)
    }
    pub(super) fn parse(data: &[u8], tour: bool) -> Result<Self> {
        let (art, steps) = if tour {
            let doc: Value = serde_json::from_slice(data)?;
            if doc["version"].as_u64() != Some(1) {
                return Err(invalid());
            }
            (
                load_art(&serde_json::to_vec(&doc["design"])?)?,
                frames(&doc["frames"])?,
            )
        } else {
            (load_art(data)?, vec![])
        };
        Ok(Self {
            objects: art.0,
            colors: art.1,
            steps,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn validate_order_count_and_poses() {
        let a = json!(["Lobby", 0, 2, 0, -1]);
        let b = json!(["Gallery", -1, 2, 0.6, 0.8]);
        let valid = json!([[0, a, b], [4100, b, a]]);
        let v = frames(&valid).unwrap();
        assert_eq!(v[0].actors[1].room, "Gallery");
        assert_eq!(v[1].ms, 4100);
        for bad in [
            json!([]),
            json!([[1, a, b]]),
            json!([[0, a, b], [0, b, a]]),
            json!([[0, a]]),
            json!([[0, a, b], [3, b, a], [1, b, a]]),
        ] {
            assert!(frames(&bad).is_err());
        }
        for bad in [
            json!(["Room", 1, 2, 1, 0]),
            json!(["Lobby", 1, 2, 0, 0]),
            json!(["Lobby", 1, 2, 0, 1, 2]),
            json!(["Lobby", 1, 9, 1, 0]),
            json!(["Lobby", true, 2, 1, 0]),
        ] {
            assert!(frames(&json!([[0, bad, b]])).is_err())
        }
        let mut many: Vec<Value> = (0..513).map(|i| json!([i, a, b])).collect();
        assert!(frames(&json!(many)).is_err());
        many.pop();
        assert_eq!(frames(&json!(many)).unwrap().len(), 512);
    }
    #[test]
    fn embedded_art_is_validated_too() {
        let a = json!(["Lobby", 0, 2, 0, -1]);
        let mut doc = json!({"version":1,"design":{"version":2,"parts":[]},"frames":[[0,a,a]]});
        let read = |v: &Value| Visit::parse(&serde_json::to_vec(v).unwrap(), true);
        assert!(read(&doc).is_err());
        let colors = json!({"cloak":"#008800","tunic":"#212121","hair":"#539531","skin":"#aabbcc",
            "glow":"#ccaabb","eyes":"#aa88dd","trim":"#cbac76"});
        doc["design"]["colors"] = json!({"Alice":colors,"Bob":colors});
        assert_eq!(read(&doc).unwrap().colors["Alice"], colors);
        doc["version"] = json!(2);
        assert!(read(&doc).is_err());
    }
}
