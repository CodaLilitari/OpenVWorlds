// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
//! A room as a PNG file, without a window and on every system: for tests, documents and agents.
use super::render::{Camera, Image, Shadow};
use super::sprites::{facing, Sprite};
use super::tour::{Frame, Visit};
use std::{
    ffi::OsString,
    fs,
    io::{Error, Result},
    path::Path,
};

const WIDTH: usize = 1280;
const HEIGHT: usize = 800;

pub const USAGE: &str = "openvworlds-walk --picture <new.png> <file.vwdesign or file.vwtour> [view]
A view is Lobby, Gallery, Lobby-above, Gallery-above, or the number of a step in a tour.";

struct View {
    room: &'static str,
    camera: Camera,
    players: Option<Frame>,
}

fn view(visit: &Visit, wanted: Option<&str>) -> Result<View> {
    let step = |number: usize| {
        let frame = number.checked_sub(1).and_then(|i| visit.steps.get(i)).copied();
        let frame = frame.ok_or_else(|| {
            Error::other(format!("There are {} steps, counted from 1.", visit.steps.len()))
        })?;
        let [alice, bob] = frame.actors;
        Ok(View { room: alice.room, camera: Camera::follow_both(alice, bob), players: Some(frame) })
    };
    let room = |room, above| View {
        room,
        camera: Camera::frame(&visit.objects, room, above),
        players: visit.steps.first().copied(),
    };
    Ok(match wanted {
        Some("Lobby") => room("Lobby", false),
        Some("Lobby-above") => room("Lobby", true),
        Some("Gallery") => room("Gallery", false),
        Some("Gallery-above") => room("Gallery", true),
        Some(number) => return step(number.parse().map_err(|_| Error::other(USAGE))?),
        None if !visit.steps.is_empty() => return step(1),
        // As in the window: the Gallery, if there is anything in it.
        None if visit.objects.iter().any(|part| part.room == "Gallery") => room("Gallery", false),
        None => room("Lobby", false),
    })
}

fn draw(visit: &Visit, view: &View, width: usize, height: usize) -> Image {
    let mut image = Image::new(width, height);
    image.render(view.camera, &visit.objects, view.room, &Shadow::new(&visit.objects, view.room));
    if let Some(frame) = view.players {
        let [alice, bob] = frame.actors;
        let together = (alice.room, alice.x, alice.z) == (bob.room, bob.x, bob.z);
        for (who, actor) in ["Alice", "Bob"].into_iter().zip(frame.actors) {
            if actor.room == view.room && !(together && who == "Bob") {
                let pose = facing(actor, view.camera.x - actor.x, view.camera.z - actor.z);
                image.avatar(view.camera, actor, Sprite::new(&visit.colors[who]).pose(pose));
            }
        }
    }
    image
}

fn crc(data: &[u8]) -> u32 {
    !data.iter().fold(!0u32, |crc, &byte| {
        (0..8).fold(crc ^ u32::from(byte), |c, _| (c >> 1) ^ if c & 1 == 1 { 0xedb8_8320 } else { 0 })
    })
}

fn png(image: &Image) -> Vec<u8> {
    let mut rows = Vec::with_capacity(image.height * (image.width * 3 + 1));
    for row in image.rgb.chunks_exact(image.width) {
        rows.push(0);
        rows.extend(row.iter().flat_map(|rgb| [(rgb >> 16) as u8, (rgb >> 8) as u8, *rgb as u8]));
    }
    let mut header = [(image.width as u32).to_be_bytes(), (image.height as u32).to_be_bytes()].concat();
    header.extend([8, 2, 0, 0, 0]); // eight bits each of red, green and blue
    let mut file = b"\x89PNG\r\n\x1a\n".to_vec();
    for (kind, data) in [
        (b"IHDR", header),
        (b"IDAT", miniz_oxide::deflate::compress_to_vec_zlib(&rows, 6)),
        (b"IEND", vec![]),
    ] {
        let named = [&kind[..], &data].concat();
        file.extend((data.len() as u32).to_be_bytes());
        file.extend(&named);
        file.extend(crc(&named).to_be_bytes());
    }
    file
}

pub fn run(args: &[OsString]) -> Result<()> {
    let (out, source, wanted) = match args {
        [out, source] => (out, source, None),
        [out, source, wanted] => (out, source, wanted.to_str()),
        _ => return Err(Error::other(USAGE)),
    };
    let visit = Visit::open(Path::new(source))?;
    let image = draw(&visit, &view(&visit, wanted)?, WIDTH, HEIGHT);
    if Path::new(out).try_exists()? {
        return Err(Error::other("That picture exists already. Choose a new name."));
    }
    fs::write(out, png(&image))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn example(name: &str) -> Visit {
        Visit::open(&Path::new(env!("CARGO_MANIFEST_DIR")).join("examples").join(name)).unwrap()
    }

    #[test]
    fn examples_can_be_opened_and_drawn() {
        for name in ["Kestrel court.vwdesign", "Sunlit arcade.vwdesign", "Lantern visit.vwtour"] {
            let visit = example(name);
            let whole = view(&visit, None).unwrap();
            let image = draw(&visit, &whole, 160, 100);
            let empty = Visit { objects: vec![], colors: visit.colors.clone(), steps: vec![] };
            let bare = draw(&empty, &View { players: None, ..whole }, 160, 100);
            let changed = image.rgb.iter().zip(&bare.rgb).filter(|(a, b)| a != b).count();
            assert!(changed > 1000, "{name}: only {changed} pixels are more than floor and sky");
        }
    }

    #[test]
    fn views_are_chosen_by_name_or_step() {
        let visit = example("Lantern visit.vwtour");
        assert_eq!(view(&visit, Some("Lobby")).unwrap().room, "Lobby");
        assert_eq!(view(&visit, Some("Gallery-above")).unwrap().room, "Gallery");
        let last = visit.steps.len();
        assert!(view(&visit, Some(&last.to_string())).is_ok());
        for wrong in ["0", &(last + 1).to_string(), "Attic", "-1", ""] {
            assert!(view(&visit, Some(wrong)).is_err(), "{wrong}");
        }
    }

    #[test]
    fn png_holds_the_pixels() {
        assert_eq!(crc(b"IEND"), 0xae42_6082);
        let mut image = Image::new(2, 2);
        image.rgb = vec![0x010203, 0xff0000, 0x00ff00, 0x0000ff];
        let file = png(&image);
        assert_eq!(&file[..8], b"\x89PNG\r\n\x1a\n");
        let at = file.windows(4).position(|w| w == b"IDAT").unwrap();
        let length = u32::from_be_bytes(file[at - 4..at].try_into().unwrap()) as usize;
        let rows = miniz_oxide::inflate::decompress_to_vec_zlib(&file[at + 4..at + 4 + length]).unwrap();
        assert_eq!(rows, [0, 1, 2, 3, 255, 0, 0, 0, 0, 255, 0, 0, 0, 255]);
    }
}
