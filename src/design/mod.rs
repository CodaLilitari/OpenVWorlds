// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
// Versioned artwork documents. Independent of the world server and Windows COM.
mod mesh;


use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::{json, Value};
use std::{
    ffi::OsStr,
    fs::File,
    io::{self, Error, Read, Result},
};

const KEYS: [&str; 7] = ["cloak", "tunic", "trim", "hair", "skin", "glow", "eyes"];
const PLACEMENT: [&str; 10] = [
    "x", "y", "z", "turn", "scale", "pitch", "roll", "width", "height", "depth",
];
pub const LIMIT: usize = 12 * (768 * 1024 * 2 + 70000) + 4096;
const BMP_HEADER: [u8; 54] = [
    66, 77, 54, 192, 0, 0, 0, 0, 0, 0, 54, 0, 0, 0, 40, 0, 0, 0, 128, 0, 0, 0, 128, 0, 0, 0, 1, 0,
    24, 0, 0, 0, 0, 0, 0, 192, 0, 0, 19, 11, 0, 0, 19, 11, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
];

fn require(ok: bool, message: &str) -> Result<()> {
    if ok { Ok(()) } else { Err(Error::other(message.to_owned())) }
}

fn invalid() -> Error {
    Error::other("Invalid Lab design")
}

fn identifier(name: &str) -> Result<()> {
    let upper = name.to_ascii_uppercase();
    let device = matches!(upper.as_str(), "CON" | "PRN" | "AUX" | "NUL")
        || (upper.len() == 4
            && (upper.starts_with("COM") || upper.starts_with("LPT"))
            && matches!(upper.as_bytes()[3], b'1'..=b'9'));
    require(
        (1..=48).contains(&name.len())
            && !device
            && !name.starts_with('-')
            && !name.contains("--")
            && name
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-'),
        "Invalid object or texture name",
    )
}

fn palettes(colors: &Value) -> Result<()> {
    require(
        colors.as_object().is_some_and(|c| c.len() == 2),
        "Expected two avatar palettes",
    )?;
    for who in ["Alice", "Bob"] {
        let palette = colors[who].as_object().ok_or_else(invalid)?;
        require(palette.len() == KEYS.len(), "Unexpected palette size")?;
        for key in KEYS {
            let rgb = palette
                .get(key)
                .and_then(Value::as_str)
                .and_then(|s| s.strip_prefix('#'))
                .ok_or_else(invalid)?;
            require(
                rgb.len() == 6 && rgb.bytes().all(|v| v.is_ascii_hexdigit()),
                "Unexpected palette color",
            )?;
        }
    }
    Ok(())
}

// Decimal digit blocks from Python unicodedata 15.1.0.
// Python float() accepts these in quoted placement fields.
fn decimal_digit(c: char) -> char {
    const ZERO: &[u32] = &[
        0x30, 0x660, 0x6F0, 0x7C0, 0x966, 0x9E6, 0xA66, 0xAE6, 0xB66, 0xBE6, 0xC66, 0xCE6, 0xD66,
        0xDE6, 0xE50, 0xED0, 0xF20, 0x1040, 0x1090, 0x17E0, 0x1810, 0x1946, 0x19D0, 0x1A80, 0x1A90,
        0x1B50, 0x1BB0, 0x1C40, 0x1C50, 0xA620, 0xA8D0, 0xA900, 0xA9D0, 0xA9F0, 0xAA50, 0xABF0,
        0xFF10, 0x104A0, 0x10D30, 0x11066, 0x110F0, 0x11136, 0x111D0, 0x112F0, 0x11450, 0x114D0,
        0x11650, 0x116C0, 0x11730, 0x118E0, 0x11950, 0x11C50, 0x11D50, 0x11DA0, 0x11F50, 0x16A60,
        0x16AC0, 0x16B50, 0x1D7CE, 0x1D7D8, 0x1D7E2, 0x1D7EC, 0x1D7F6, 0x1E140, 0x1E2F0, 0x1E4F0,
        0x1E950, 0x1FBF0,
    ];
    if c.is_ascii() {
        return c;
    }
    let n = c as u32;
    let i = ZERO.partition_point(|&first| first <= n);
    if i != 0 && n - ZERO[i - 1] < 10 {
        return (b'0' + (n - ZERO[i - 1]) as u8) as char;
    }
    c
}

fn number(value: &Value) -> Result<f64> {
    // Historical Python loaders cast placement fields with float().
    let n = match value {
        Value::Bool(b) => u8::from(*b) as f64,
        Value::String(s) => {
            let normalized;
            let s = if s.is_ascii() {
                s.trim()
            } else {
                normalized = s.trim().chars().map(decimal_digit).collect::<String>();
                &normalized
            };
            if s.contains('_') {
                let bytes = s.as_bytes();
                for (i, c) in bytes.iter().enumerate() {
                    if *c == b'_' {
                        require(
                            i > 0
                                && bytes[i - 1].is_ascii_digit()
                                && bytes.get(i + 1).is_some_and(u8::is_ascii_digit),
                            "Invalid number",
                        )?;
                    }
                }
                s.replace('_', "").parse().map_err(|_| invalid())?
            } else {
                s.parse().map_err(|_| invalid())?
            }
        }
        _ => value.as_f64().ok_or_else(invalid)?,
    };
    require(n.is_finite(), "Expected finite placement")?;
    Ok(n)
}

fn placement(part: &Value, version: u64) -> Result<[f64; 10]> {
    let mut values = [0., 0., 0., 0., 1., 0., 0., 1., 1., 1.];
    for (i, key) in PLACEMENT.iter().enumerate() {
        if version == 1 && i >= 5 {
            require(
                part.get(*key).is_none(),
                "Version one cannot use extended placement",
            )?;
        } else {
            values[i] = number(&part[*key])?;
        }
    }
    let [x, y, z, _, scale, _, _, width, height, depth] = values;
    require(
        x.abs() <= 8.
            && z.abs() <= 8.
            && (0.0..=8.).contains(&y)
            && (0.05..=5.).contains(&scale)
            && [width, height, depth]
                .iter()
                .all(|v| (0.1..=4.).contains(v)),
        "Object placement outside limits",
    )?;
    for i in [3, 5, 6] {
        values[i] = values[i].rem_euclid(360.);
    }
    Ok(values)
}

// Match Part.points(). Tilt around the local midpoint, roll and then turn.
// Height is measured from the lowest transformed point.
fn transform(points: &mut [[f64; 3]], v: [f64; 10]) {
    let [tx, ty, tz, turn, scale, pitch, roll, width, height, depth] = v;
    let (sp, cp) = pitch.to_radians().sin_cos();
    let (sr, cr) = roll.to_radians().sin_cos();
    let (st, ct) = turn.to_radians().sin_cos();
    let mid = if pitch == 0. && roll == 0. {
        0.
    } else {
        (points.iter().map(|p| p[1]).fold(f64::INFINITY, f64::min)
            + points
                .iter()
                .map(|p| p[1])
                .fold(f64::NEG_INFINITY, f64::max))
            / 2.
    };
    let mut bottom = f64::INFINITY;
    for p in points.iter_mut() {
        let (x, y, z) = (p[0] * width, (p[1] - mid) * height, p[2] * depth);
        let (y, z) = (y * cp - z * sp, y * sp + z * cp);
        let (x, y) = (x * cr - y * sr, x * sr + y * cr);
        bottom = bottom.min(y);
        *p = [x * ct + z * st, y, z * ct - x * st];
    }
    for p in points {
        *p = [
            tx + p[0] * scale,
            ty + (p[1] - bottom) * scale,
            tz + p[2] * scale,
        ];
    }
}

// The writer emits ASCII JSON. json.loads(bytes) also accepts Unicode
// encodings with a BOM and JSON text with UTF-16/32 byte patterns.
fn decode(data: &[u8]) -> Result<Value> {
    let (le, unit, skip) = match data {
        [0, 0, 0xfe, 0xff, ..] => (false, 4, 4),
        [0xff, 0xfe, 0, 0, ..] => (true, 4, 4),
        [0, 0, 0, _, ..] => (false, 4, 0),
        [_, 0, 0, 0, ..] => (true, 4, 0),
        [0xfe, 0xff, ..] => (false, 2, 2),
        [0xff, 0xfe, ..] => (true, 2, 2),
        [0, _, ..] => (false, 2, 0),
        [_, 0, ..] => (true, 2, 0),
        _ => {
            return serde_json::from_slice(data.strip_prefix(b"\xef\xbb\xbf").unwrap_or(data))
                .map_err(|_| invalid())
        }
    };
    let bytes = &data[skip..];
    require(bytes.len() % unit == 0, "Incomplete design text")?;
    let text = if unit == 2 {
        let units = bytes.chunks_exact(2).map(|b| {
            if le {
                u16::from_le_bytes([b[0], b[1]])
            } else {
                u16::from_be_bytes([b[0], b[1]])
            }
        });
        char::decode_utf16(units)
            .collect::<std::result::Result<String, _>>()
            .map_err(|_| invalid())?
    } else {
        bytes
            .chunks_exact(4)
            .map(|b| {
                let bytes = [b[0], b[1], b[2], b[3]];
                char::from_u32(if le {
                    u32::from_le_bytes(bytes)
                } else {
                    u32::from_be_bytes(bytes)
                })
            })
            .collect::<Option<String>>()
            .ok_or_else(invalid)?
    };
    serde_json::from_str(&text).map_err(|_| invalid())
}

#[derive(Clone, Copy, PartialEq)]
pub enum Output {
    Summary,
    Preview,
    Document,
}

/// A validated, transformed object for local viewers. Texture data comes
/// entirely from the document, never from filenames in a mesh.
pub struct Surface {
    pub name: String,
    pub room: String,
    pub points: Vec<[f64; 3]>,
    pub faces: Vec<Vec<usize>>,
    /// A solid RGB face replaces the shared bitmap for untextured materials.
    pub face_colors: Vec<Option<u32>>,
    pub uv: Vec<[f64; 2]>,
    /// Top-down, 128 by 128, packed as 0x00RRGGBB.
    pub texture: Vec<u32>,
}

pub fn load_surfaces(path: &std::path::Path) -> Result<Vec<Surface>> {
    let input = File::open(path)?;
    require(input.metadata()?.is_file(), "Expected a design file")?;
    let mut data = Vec::new();
    input.take((LIMIT + 1) as u64).read_to_end(&mut data)?;
    Ok(load_art(&data)?.0)
}

/// Use the same validation for stand-alone artwork and embedded tour artwork.
pub fn load_art(data: &[u8]) -> Result<(Vec<Surface>, Value)> {
    let mut result = Vec::new();
    let mut summary = parse(data, Output::Preview, Some(&mut result))?;
    Ok((result, summary["colors"].take()))
}

fn read(data: &[u8], output: Output) -> Result<Value> {
    parse(data, output, None)
}

fn parse(data: &[u8], output: Output, mut surfaces: Option<&mut Vec<Surface>>) -> Result<Value> {
    require(data.len() <= LIMIT, "Design exceeds size limit")?;
    let doc = decode(data)?;
    let version = doc["version"]
        .as_u64()
        .filter(|&n| matches!(n, 1 | 2))
        .ok_or_else(invalid)?;
    palettes(&doc["colors"])?;
    let parts = doc["parts"].as_array().ok_or_else(invalid)?;
    require(parts.len() <= 12, "Too many objects")?;
    let mut result = Vec::new();
    let mut counts = [0, 0];
    for item in parts {
        let name = item["name"].as_str().ok_or_else(invalid)?.trim();
        identifier(name)?;
        let room = match item["room"].as_str() {
            Some("Lobby") => 0,
            Some("Gallery") => 1,
            _ => return Err(invalid()),
        };
        let v = placement(item, version)?;
        let bitmap = item["bmp"].as_str().ok_or_else(invalid)?;
        require(bitmap.len() == 65608, "Unexpected texture length")?;
        let decoded = STANDARD.decode(bitmap).map_err(|_| invalid())?;
        require(
            decoded.len() == 49206 && decoded.starts_with(&BMP_HEADER),
            "Expected exported 128 by 128 texture",
        )?;
        let mut m = mesh::parse(item["mesh"].as_str().ok_or_else(invalid)?)?;
        counts[room] += m.points.len();
        require(counts[room] < 65532, "Too many vertices in one room")?;
        let mut part = json!({"name":name,"room":item["room"]});
        if output == Output::Document {
            // Persist source geometry, never the projected or transformed points.
            // v1 documents carry no extended transform fields.
            part["mesh"] = item["mesh"].clone();
            part["bmp"] = item["bmp"].clone();
        } else {
            part["vertices"] = json!(m.points.len());
            part["faces"] = json!(m.faces.len());
        }
        let keys = if output == Output::Document && version == 1 { 5 } else { 10 };
        for (key, value) in PLACEMENT.into_iter().zip(v).take(keys) {
            part[key] = Value::from(value);
        }
        if output == Output::Preview {
            transform(&mut m.points, v);
            if let Some(out) = &mut surfaces {
                let texture = decoded[BMP_HEADER.len()..].chunks_exact(128 * 3).rev()
                    .flat_map(|row| row.chunks_exact(3))
                    .map(|bgr| u32::from_le_bytes([bgr[0], bgr[1], bgr[2], 0]))
                    .collect();
                out.push(Surface {
                    name: name.to_owned(),
                    room: ["Lobby", "Gallery"][room].to_owned(),
                    points: m.points,
                    faces: m.faces,
                    face_colors: m.face_colors,
                    uv: m.uv,
                    texture,
                });
                continue;
            }
            part["points"] = json!(m.points);
            part["polygons"] = json!(m.faces);
        }
        result.push(part);
    }
    Ok(json!({"version":version,"colors":doc["colors"],"parts":result}))
}

pub fn operation(mode: &OsStr) -> Option<Output> {
    match mode.to_str()? {
        "--inspect-design" => Some(Output::Summary),
        "--preview-design" => Some(Output::Preview),
        "--write-design" => Some(Output::Document),
        _ => None,
    }
}

pub fn process(path: &OsStr, output: Output) -> Result<()> {
    let mut data = Vec::new();
    if path == "-" {
        io::stdin()
            .lock()
            .take((LIMIT + 1) as u64)
            .read_to_end(&mut data)?;
    } else {
        let input = File::open(path)?;
        require(input.metadata()?.is_file(), "Expected a design file")?;
        input.take((LIMIT + 1) as u64).read_to_end(&mut data)?;
    }
    let result = read(&data, output)?;
    if output == Output::Document {
        let bytes = serde_json::to_vec(&result).map_err(Error::other)?;
        require(bytes.len() <= LIMIT, "Serialized design exceeds size limit")?;
        return io::Write::write_all(&mut io::stdout().lock(), &bytes);
    }
    serde_json::to_writer(io::stdout().lock(), &result).map_err(Error::other)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn document_round_trip() {
        let mut colors = json!({});
        for k in KEYS { colors[k] = json!("#fe8a73"); }
        for v in [1,2] {
            let data = json!({"version":v, "parts":[], "colors":{"Alice":colors,"Bob":colors}, "unknown":1});
            let encoded = read(data.to_string().as_bytes(), Output::Document).unwrap();
            assert_eq!(encoded["version"], v);
            assert_eq!(encoded["colors"], data["colors"]);
            assert!(encoded.get("unknown").is_none());
            assert_eq!(read(encoded.to_string().as_bytes(), Output::Document).unwrap(), encoded);
        }
        assert!(read(b"{}", Output::Document).is_err());
        assert!(read(&vec![b' '; LIMIT+1], Output::Document).is_err());
    }
    #[test]
    fn numeric_compatibility() {
        assert_eq!(number(&json!("  ٢.٥ ")).unwrap(), 2.5);
        assert_eq!(number(&json!("1_0.2e-1")).unwrap(), 1.02);
        assert_eq!(number(&json!(true)).unwrap(), 1.0);
        for s in ["NaN", "inf", "9e400", "2_", "_5", "1__0", "3_.5", "二"] {
            assert!(number(&json!(s)).is_err());
        }
    }
    #[test]
    fn unicode_design_bytes() {
        for bytes in [
            b"{}".as_slice(),
            b"\xef\xbb\xbf{}",
            b"{\0}\0",
            b"\0{\0}",
            b"\xff\xfe{\0}\0",
            b"\0\0\0{\0\0\0}",
            b"{\0\0\0}\0\0\0",
            b"\0\0\xfe\xff\0\0\0{\0\0\0}",
        ] {
            assert_eq!(decode(bytes).unwrap(), json!({}));
        }
        assert!(decode(b"\xff\xfe{\0}").is_err());
    }
    #[test]
    fn placement_versions_and_transform() {
        let mut obj = json!({"x":-3,"y":2,"z":7,"turn":-270,"scale":1});
        let pos = placement(&obj, 1).unwrap();
        assert_eq!(pos, [-3., 2., 7., 90., 1., 0., 0., 1., 1., 1.]);
        assert!(placement(&obj, 2).is_err());
        obj["pitch"] = json!(30);
        assert!(placement(&obj, 1).is_err());
        let mut points = [[0., -4., 0.], [1., -2., 0.]];
        transform(&mut points, pos);
        assert_eq!(points, [[-3., 2., 7.], [-3., 4., 6.]]);
    }
    #[test]
    fn device_and_export_names() {
        for name in ["COM5", "aux", "prn", "a--b", "../escape", "-object", "Lpt1"] {
            assert!(identifier(name).is_err());
        }
        for name in ["Com0", "a_b", "Floor-1", "_"] {
            assert!(identifier(name).is_ok());
        }
    }
}
