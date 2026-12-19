// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
//! Windows host for the software renderer. All window state lives on the
//! creating thread. Do not retain references across modal or dispatch calls.
use super::live::{Change, Feed, Motion, MoveMode};
use super::render::{Camera, Image, Shadow};
use super::{
    sprites::{facing, Sprite, POSES},
    tour::{Frame, Visit},
};
use openvworlds_design::Surface;
use std::{
    cell::RefCell,
    env,
    ffi::{c_void, OsStr, OsString},
    io::{self, Error},
    mem::{size_of, zeroed},
    os::windows::ffi::OsStringExt,
    path::{Path, PathBuf},
    ptr::{null, null_mut},
};
type Handle = isize;
type Text = *const u16;
type Proc = unsafe extern "system" fn(Handle, u32, usize, isize) -> isize;
#[repr(C)]
struct Class {
    style: u32,
    proc: Proc,
    cls_extra: i32,
    wnd_extra: i32,
    instance: Handle,
    icon: Handle,
    cursor: Handle,
    brush: Handle,
    menu: Text,
    name: Text,
}
#[repr(C)]
struct Message {
    window: Handle,
    msg: u32,
    w: usize,
    l: isize,
    time: u32,
    x: i32,
    y: i32,
    private: u32,
}
#[repr(C)]
struct Rect {
    left: i32,
    top: i32,
    right: i32,
    bottom: i32,
}
#[repr(C)]
struct Paint {
    dc: Handle,
    erase: i32,
    area: Rect,
    restore: i32,
    incremental: i32,
    reserved: [u8; 32],
}
#[repr(C)]
struct Bitmap {
    size: u32,
    width: i32,
    height: i32,
    planes: u16,
    bits: u16,
    compression: u32,
    bytes: u32,
    xppm: i32,
    yppm: i32,
    used: u32,
    important: u32,
}
#[repr(C)]
struct FileDialog {
    size: u32,
    owner: Handle,
    instance: Handle,
    filter: Text,
    custom: *mut u16,
    custom_len: u32,
    index: u32,
    file: *mut u16,
    len: u32,
    file_title: *mut u16,
    title_len: u32,
    folder: Text,
    title: Text,
    flags: u32,
    offset: u16,
    extension: u16,
    suffix: Text,
    data: isize,
    hook: usize,
    template: Text,
    reserved: *mut c_void,
    words: u32,
    extra: u32,
}
#[link(name = "kernel32")]
extern "system" {
    fn GetModuleHandleW(name: Text) -> Handle;
}
#[link(name = "comdlg32")]
extern "system" {
    fn GetOpenFileNameW(dialog: *mut FileDialog) -> i32;
}
#[link(name = "shell32")]
extern "system" {
    fn DragAcceptFiles(window: Handle, accept: i32);
    fn DragQueryFileW(drop: Handle, index: u32, path: *mut u16, n: u32) -> u32;
    fn DragFinish(drop: Handle);
}
#[link(name = "gdi32")]
extern "system" {
    fn StretchDIBits(
        dc: Handle,
        x: i32,
        y: i32,
        w: i32,
        h: i32,
        sx: i32,
        sy: i32,
        sw: i32,
        sh: i32,
        bits: *const u32,
        info: *const Bitmap,
        usage: u32,
        op: u32,
    ) -> i32;
    fn SetTextColor(dc: Handle, color: u32) -> u32;
    fn GdiFlush() -> i32;
    fn SetBkMode(dc: Handle, mode: i32) -> i32;
    fn GetStockObject(index: i32) -> Handle;
    fn SelectObject(dc: Handle, obj: Handle) -> Handle;
}
#[link(name = "user32")]
extern "system" {
    fn RegisterClassW(class: *const Class) -> u16;
    fn LoadCursorW(instance: Handle, id: Text) -> Handle;
    fn CreateWindowExW(
        ex: u32,
        class: Text,
        title: Text,
        style: u32,
        x: i32,
        y: i32,
        w: i32,
        h: i32,
        owner: Handle,
        menu: Handle,
        instance: Handle,
        data: *mut c_void,
    ) -> Handle;
    fn SetTimer(hwnd: Handle, id: usize, ms: u32, callback: usize) -> usize;
    fn KillTimer(hwnd: Handle, id: usize) -> i32;
    fn GetMenu(hwnd: Handle) -> Handle;
    fn CheckMenuItem(menu: Handle, id: u32, flags: u32) -> u32;
    fn EnableMenuItem(menu: Handle, id: u32, flags: u32) -> i32;
    fn DrawMenuBar(hwnd: Handle) -> i32;
    fn CreateMenu() -> Handle;
    fn CreatePopupMenu() -> Handle;
    fn AppendMenuW(menu: Handle, flags: u32, id: usize, text: Text) -> i32;
    fn DefWindowProcW(hwnd: Handle, msg: u32, w: usize, l: isize) -> isize;
    fn SetWindowTextW(hwnd: Handle, title: Text) -> i32;
    fn GetClientRect(hwnd: Handle, r: *mut Rect) -> i32;
    fn InvalidateRect(hwnd: Handle, r: *const Rect, erase: i32) -> i32;
    fn BeginPaint(hwnd: Handle, p: *mut Paint) -> Handle;
    fn EndPaint(hwnd: Handle, p: *const Paint) -> i32;
    fn DrawTextW(dc: Handle, text: Text, n: i32, rect: *mut Rect, flags: u32) -> i32;
    fn SetCapture(hwnd: Handle) -> Handle;
    fn ReleaseCapture() -> i32;
    fn GetKeyState(code: i32) -> i16;
    fn MessageBoxW(hwnd: Handle, text: Text, caption: Text, flags: u32) -> i32;
    fn GetMessageW(msg: *mut Message, hwnd: Handle, min: u32, max: u32) -> i32;
    fn TranslateMessage(msg: *const Message) -> i32;
    fn DispatchMessageW(msg: *const Message) -> isize;
    fn PostQuitMessage(code: i32);
    fn DestroyWindow(hwnd: Handle) -> i32;
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain([0]).collect()
}
pub fn error(h: Handle, s: &str) {
    unsafe {
        MessageBoxW(h, wide(s).as_ptr(), wide("OpenVWorlds Walk").as_ptr(), 0x30);
    }
}

struct State {
    objects: Vec<Surface>,
    shadows: [Shadow; 2],
    room: &'static str,
    title: String,
    camera: Camera,
    drag: Option<(i32, i32)>,
    sprites: Option<[Sprite; 2]>,
    steps: Vec<Frame>,
    cursor: usize,
    live: Option<Feed>,
    playing: bool,
    visible: bool,
    selected: usize,
    gesture: usize,
    tick: usize,
}
impl State {
    fn open(file: &Path) -> io::Result<Self> {
        let visit = Visit::open(file)?;
        let title = file
            .file_stem()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned();
        Ok(Self::document(visit, title))
    }
    fn document(visit: Visit, title: String) -> Self {
        let mut this = Self::new(visit.objects, title);
        this.sprites = Some(["Alice", "Bob"].map(|who| Sprite::new(&visit.colors[who])));
        this.steps = visit.steps;
        if !this.steps.is_empty() {
            this.focus();
        }
        this
    }
    fn from_lab(mode: Option<MoveMode>) -> io::Result<Self> {
        let (visit, stream) = Feed::start(mode)?;
        let mut this = Self::document(visit, "Live".into());
        this.live = Some(stream);
        this.focus();
        Ok(this)
    }
    fn update(&mut self) -> Change {
        let Some(feed) = &mut self.live else {
            return Change::Idle;
        };
        let change = feed.poll();
        if change == Change::Update && feed.follow && self.visible {
            self.focus();
        }
        change
    }
    fn controlling(&self) -> bool {
        self.live.as_ref().and_then(|f| f.controls.as_ref()).is_some_and(|c| c.enabled)
    }
    fn control(&mut self, enabled: bool) -> bool {
        if let Some(c) = self.live.as_mut().and_then(|f| f.controls.as_mut()) {
            c.set(enabled);
            if enabled {
                self.gesture = 0;
                self.tick = 0;
                self.focus();
            }
            return true;
        }
        false
    }
    fn release_camera(&mut self) {
        self.control(false);
        if let Some(feed) = &mut self.live {
            feed.follow = false;
        }
    }
    fn frame(&self) -> Frame {
        if let Some(feed) = &self.live {
            return feed.current;
        }
        self.steps.get(self.cursor).copied().unwrap_or_default()
    }
    // Coincident sprites have the same depth. Drawing both lets one player's
    // colours leak through the other's transparent pixels. Keep the real
    // positions and facing intact and let 3 / 4 choose which one to show.
    fn sharing_spot(&self) -> bool {
        let [a, b] = self.frame().actors;
        a.room == self.room && a.room == b.room && a.x == b.x && a.z == b.z
    }
    fn draw_player(&self, index: usize) -> bool {
        self.frame().actors[index].room == self.room &&
            (index == self.selected || !self.sharing_spot())
    }
    fn focus(&mut self) {
        if let Some(feed) = &mut self.live {
            feed.follow = true;
        }
        let a = self.frame().actors[self.selected];
        self.room = a.room;
        self.camera = Camera::follow(a.x, a.z);
        let b = self.frame().actors[1 - self.selected];
        let gap = (b.x - a.x).hypot(b.z - a.z);
        // Keep both players in view when they meet, without pulling a close-up
        // gesture away from the selected player or chasing a distant visitor.
        if a.room == b.room && gap <= 4. && self.gesture == 0 {
            self.camera.x += 0.42 * (b.x - a.x);
            self.camera.z = a.z.min(b.z) - 3.25 - 0.42 * gap;
        }
        self.visible = true;
    }
    fn advance(&mut self) {
        if self.cursor + 1 < self.steps.len() {
            self.cursor += 1;
            self.focus();
        }
        if self.cursor + 1 >= self.steps.len() {
            self.playing = false;
        }
    }
    fn pause(&mut self) {
        self.playing = false;
        self.gesture = 0;
        self.tick = 0;
    }
    fn delay(&self) -> Option<u32> {
        if self.playing {
            let gap = self.steps.get(self.cursor + 1)?.ms - self.frame().ms;
            Some(gap.clamp(300, 2000) as u32)
        } else {
            None
        }
    }
    fn new(objects: Vec<Surface>, title: String) -> Self {
        let room = if objects.iter().any(|s| s.room == "Gallery") {
            "Gallery"
        } else {
            "Lobby"
        };
        Self {
            shadows: ["Lobby", "Gallery"].map(|r| Shadow::new(&objects, r)),
            camera: Camera::frame(&objects, room, false),
            objects,
            room,
            title,
            drag: None,
            sprites: None,
            steps: vec![],
            cursor: 0,
            live: None,
            playing: false,
            visible: false,
            selected: 0,
            gesture: 0,
            tick: 0,
        }
    }
    fn caption(&self) -> String {
        let count = self.objects.iter().filter(|o| o.room == self.room).count();
        let noun = if count == 1 { "object" } else { "objects" };
        let mut caption = format!(
            "OpenVWorlds Walk   /   {}   /   {}   ({count} {noun})",
            self.title, self.room
        );
        if !self.steps.is_empty() {
            caption.push_str(&format!(
                "   ·   {}/{}   {}",
                self.cursor + 1,
                self.steps.len(),
                if self.playing { "Playing" } else { "Paused" }
            ));
        }
        if self.visible {
            let actor = self.frame().actors[self.selected];
            caption.push_str(&format!(
                "   ·   {} in {}   ·   {}",
                ["Alice", "Bob"][self.selected],
                actor.room,
                POSES[self.gesture].0
            ));
            if self.sharing_spot() {
                caption.push_str(if self.selected == 0 { "   ·   With Bob" } else { "   ·   With Alice" });
            }
            if let Some(feed) = &self.live {
                caption.push_str(&format!(
                    "   ({:.2}, {:.2})   {}",
                    actor.x,
                    actor.z,
                    if self.controlling() { "Controlling" } else if feed.follow {
                        "Following"
                    } else {
                        "Free camera"
                    }
                ));
                if let Some(c) = feed.controls.as_ref().filter(|c| c.enabled) {
                    if !c.status().is_empty() {
                        caption.push_str("  ·  ");
                        caption.push_str(c.status());
                    }
                }
            }
        }
        caption
    }
    fn key(&mut self, k: usize) -> bool {
        if k == 0x4d { return self.control(!self.controlling()); }
        if self.controlling() {
            if k == 0x1b { return self.control(false); }
            if let Some(motion) = Motion::key(k) {
                let actor = self.frame().actors[self.selected];
                if let Some(c) = self.live.as_mut().and_then(|f| f.controls.as_mut()) {
                    c.request(self.selected, actor, motion);
                }
                return true;
            }
        }
        match k {
            0x33 | 0x34 | 0x56 | 0x47 if self.sprites.is_none() => return false,
            0x52 | 0xbc | 0xbe | 0x50 if self.steps.len() < 2 => return false,
            0x33 | 0x34 => {
                self.control(false);
                self.selected = k - 0x33;
                self.focus();
            }
            0x56 => {
                self.visible = !self.visible;
                if !self.visible {
                    self.release_camera();
                }
                self.pause();
            }
            0x47 => {
                self.playing = false;
                self.gesture = (self.gesture + 1) % POSES.len();
                self.tick = 0;
                self.focus();
            }
            0x50 => {
                let resume = !self.playing;
                self.pause();
                if resume && self.steps.len() > 1 {
                    if self.cursor + 1 >= self.steps.len() {
                        self.cursor = 0;
                    }
                    self.focus();
                    self.playing = true;
                }
            }
            0x1b => self.pause(),
            0x52 | 0xbc | 0xbe => {
                self.pause();
                if !self.steps.is_empty() {
                    self.cursor = match k {
                        0xbc => self.cursor.saturating_sub(1),
                        0xbe => (self.cursor + 1).min(self.steps.len() - 1),
                        _ => 0,
                    };
                    self.focus();
                }
            }
            _ => {
                let c = &mut self.camera;
                match k {
                    0x31 | 0x32 => {
                        self.room = if k == 0x31 { "Lobby" } else { "Gallery" };
                        *c = Camera::frame(&self.objects, self.room, false);
                    }
                    0x57 | 0x26 => c.walk(0., 0.34, 0.),
                    0x53 | 0x28 => c.walk(0., -0.34, 0.),
                    0x41 => c.walk(-0.34, 0., 0.),
                    0x44 => c.walk(0.34, 0., 0.),
                    0x25 => c.look(-0.075, 0.),
                    0x27 => c.look(0.075, 0.),
                    0x21 => c.walk(0., 0., 0.3),
                    0x22 => c.walk(0., 0., -0.3),
                    0x45 => c.look(0., 0.06),
                    0x51 => c.look(0., -0.06),
                    0x24 => *c = Camera::frame(&self.objects, self.room, false),
                    0x20 => *c = Camera::frame(&self.objects, self.room, true),
                    0x30 => *c = Camera::whole_floor(&self.objects, self.room),
                    _ => return false,
                }
                self.playing = false;
                self.release_camera();
            }
        }
        true
    }
    unsafe fn draw(&self, h: Handle, dc: Handle) {
        let mut area: Rect = zeroed();
        GetClientRect(h, &mut area);
        let (w, full) = (area.right, area.bottom);
        if w <= 0 || full <= 0 {
            return;
        }
        let bar = if full > 120 { 36 } else { 0 };
        let scale = (w as f32 / 1600.).max(full as f32 / 1000.).max(1.);
        let (iw, ih) = (
            ((w as f32 / scale) as usize).max(1),
            (((full - bar) as f32 / scale) as usize).max(1),
        );
        let mut image = Image::new(iw, ih);
        image.render(
            self.camera,
            &self.objects,
            self.room,
            &self.shadows[usize::from(self.room == "Gallery")],
        );
        if let Some(avatars) = self.sprites.as_ref().filter(|_| self.visible) {
            for (i, a) in self.frame().actors.into_iter().enumerate() {
                if !self.draw_player(i) {
                    continue;
                }
                let pose = if i == self.selected && self.gesture != 0 {
                    POSES[self.gesture].1 + self.tick
                } else {
                    facing(a, self.camera.x - a.x, self.camera.z - a.z)
                };
                image.avatar(self.camera, a, avatars[i].pose(pose));
            }
        }
        let mut info = Bitmap {
            size: size_of::<Bitmap>() as u32,
            width: iw as i32,
            height: -(ih as i32),
            planes: 1,
            bits: 32,
            ..zeroed()
        };
        StretchDIBits(
            dc,
            0,
            0,
            w,
            full - bar,
            0,
            0,
            iw as i32,
            ih as i32,
            image.rgb.as_ptr(),
            &info,
            0,
            0x00cc0020,
        );
        if bar > 0 {
            let footer = if self.controlling() {
                match (self.selected, w > 525) {
                    (0, true) => "Move Alice    ·    WASD or arrows   Step    ·    Enter   Portal    ·    Esc   Stop controlling",
                    (1, true) => "Move Bob    ·    WASD or arrows   Step    ·    Enter   Portal    ·    Esc   Stop controlling",
                    (0, _) => "Alice  ·  WASD  ·  Enter portal  ·  Esc stop",
                    _ => "Bob  ·  WASD  ·  Enter portal  ·  Esc stop",
                }
            } else if self.live.as_ref().is_some_and(|f| f.controls.is_some()) {
                if w > 635 {
                    "Live     ·     3 / 4   Follow Alice / Bob     M   Control player     G   Gesture     WASD or drag   Camera"
                } else {
                    "3 / 4   Follow    ·    M   Control player"
                }
            } else if self.live.is_some() && w > 720 {
                "Live from Lab     ·     3 / 4   Follow Alice / Bob     G   Gesture     V   Avatars     WASD   Free camera     Drag   Look"
            } else if self.live.is_some() {
                "Live    ·    3 / 4   Follow    ·    WASD   Move"
            } else if !self.steps.is_empty() && w > 740 {
                "P   Play / pause      ,  .   Step      3 / 4   Follow Alice / Bob      G   Gesture      V   Avatars      WASD   Move      Drag   Look"
            } else if !self.steps.is_empty() && w > 450 {
                "P   Play / pause     ,  .   Step     3 / 4   Follow     G   Gesture"
            } else if w >= 815 {
                "WASD   Move        Drag   Look        Q / E   Tilt        PgUp / PgDn   Height        1 / 2   Rooms        Space   Above        Home   Reset"
            } else if w > 560 {
                "WASD   Move      Drag   Look      1 / 2   Rooms      Space   Above      Home   Reset"
            } else {
                "Move with WASD   ·   Drag to look"
            };
            info.width = 1;
            info.height = -1;
            StretchDIBits(
                dc,
                0,
                full - bar,
                w,
                bar,
                0,
                0,
                1,
                1,
                &0x102736,
                &info,
                0,
                0x00cc0020,
            );
            area.top = full - bar;
            let old = SelectObject(dc, GetStockObject(17));
            let old_mode = SetBkMode(dc, 1);
            let old_color = SetTextColor(dc, 0xf1faf6);
            DrawTextW(dc, wide(footer).as_ptr(), -1, &mut area, 0x25);
            SetTextColor(dc, old_color);
            SetBkMode(dc, old_mode);
            SelectObject(dc, old);
            GdiFlush();
        }
    }
}
thread_local! {static STATE:RefCell<Option<State>>=const {RefCell::new(None)};}
fn state<T>(f: impl FnOnce(&mut State) -> T) -> T {
    STATE.with(|slot| {
        f(slot
            .borrow_mut()
            .as_mut()
            .expect("state before CreateWindow"))
    })
}
unsafe fn refresh(h: Handle) {
    if let Some(active) = state(|s| s.live.as_ref()?.controls.as_ref().map(|c| c.enabled)) {
        let menu = GetMenu(h);
        CheckMenuItem(menu, 0x4d, if active { 8 } else { 0 });
        for id in 1010..=1014 {
            EnableMenuItem(menu, id, if active { 0 } else { 1 });
        }
    }
    let caption = wide(&state(|s| s.caption()));
    SetWindowTextW(h, caption.as_ptr());
    InvalidateRect(h, null(), 0);
}

unsafe fn sync_timers(h: Handle) {
    let (delay, animate) = state(|s| (s.delay(), POSES[s.gesture].2 > 1));
    KillTimer(h, 1);
    KillTimer(h, 2);
    if delay.is_some_and(|ms| SetTimer(h, 1, ms, 0) == 0)
        || (animate && SetTimer(h, 2, 150, 0) == 0)
    {
        state(State::pause);
        error(
            h,
            "Playback timer unavailable. Use Previous and Next to step through the visit.",
        );
    }
    refresh(h);
}

unsafe fn enable_controls(h: Handle) {
    let menu = GetMenu(h);
    EnableMenuItem(menu, 1000, if state(|s| s.live.is_some()) { 1 } else { 0 });
    let (tours, avatars) = state(|s| (s.steps.len() > 1, s.sprites.is_some()));
    for key in [0x52, 0xbc, 0xbe, 0x50, 0x33, 0x34, 0x56, 0x47] {
        let enabled = if matches!(key, 0x33 | 0x34 | 0x56 | 0x47) {
            avatars
        } else {
            tours
        };
        EnableMenuItem(menu, key, if enabled { 0 } else { 1 });
    }
    DrawMenuBar(h);
}
unsafe fn open(h: Handle, file: &Path) {
    match State::open(file) {
        Ok(new) => {
            state(|s| *s = new);
            enable_controls(h);
            sync_timers(h);
        }
        Err(e) => error(h, &format!("Could not open this document.\n\n{e}")),
    }
}

unsafe fn browse(h: Handle) {
    let filter = wide("Lab tours and Designer artwork\0*.vwtour;*.vwdesign\0Lab tour\0*.vwtour\0Designer artwork\0*.vwdesign\0");
    let mut path = vec![0; 32768];
    // Explorer, existing path + file, no current-directory change or recent entry.
    let mut dlg = FileDialog {
        size: size_of::<FileDialog>() as u32,
        owner: h,
        filter: filter.as_ptr(),
        index: 1,
        file: path.as_mut_ptr(),
        len: path.len() as u32,
        flags: 0x0208180c,
        ..zeroed()
    };
    if GetOpenFileNameW(&mut dlg) != 0 {
        let n = path.iter().position(|&c| c == 0).unwrap_or(path.len());
        open(h, Path::new(&OsString::from_wide(&path[..n])));
    }
}

unsafe extern "system" fn window(h: Handle, msg: u32, w: usize, l: isize) -> isize {
    let x = l as i16 as i32;
    let y = (l >> 16) as i16 as i32;
    match msg {
        0x0002 => {
            KillTimer(h, 1);
            KillTimer(h, 2);
            KillTimer(h, 3);
            PostQuitMessage(0);
        }
        0x0113 if w == 3 => match state(State::update) {
            Change::Idle => {}
            Change::Update => refresh(h),
            Change::End => {
                DestroyWindow(h);
            }
        },
        0x0113 if w == 1 && state(|s| s.playing) => {
            state(State::advance);
            sync_timers(h);
        }
        0x0113 if w == 2 => {
            state(|s| s.tick = (s.tick + 1) % POSES[s.gesture].2);
            InvalidateRect(h, null(), 0);
        }
        0x000f => {
            let mut p: Paint = zeroed();
            let dc = BeginPaint(h, &mut p);
            if dc != 0 {
                state(|s| s.draw(h, dc));
            }
            EndPaint(h, &p);
        }
        0x0318 => state(|s| s.draw(h, w as isize)), // WM_PRINTCLIENT
        0x0014 => return 1,
        0x0111 | 0x0100 => {
            let mut code = w & 0xffff;
            if msg == 0x0100 && matches!(code, 0x4d | 0x0d) && l & (1 << 30) != 0 {
                return 0;
            }
            if msg == 0x0111 && (1010..=1014).contains(&code) {
                if !state(|s| s.controlling()) { return 0; }
                code = [0x26, 0x28, 0x25, 0x27, 0x0d][code - 1010];
            }
            if (msg == 0x0111 && code == 1000)
                || (msg == 0x0100 && code == 0x4f && GetKeyState(17) < 0)
            {
                state(State::pause);
                sync_timers(h);
                if state(|s| s.live.is_none()) {
                    browse(h);
                }
            } else if msg == 0x0111 && code == 1001 {
                state(State::pause);
                sync_timers(h);
                if state(|s| s.live.as_ref().is_some_and(|f| f.controls.is_some())) {
                    MessageBoxW(h,wide("Press 3 to follow Alice or 4 to follow Bob. Press M to control the selected player.\n\nUse WASD or the arrow keys to move half a unit on the map. Enter takes the portal. The Lab sends back your actual position. Your chat speaker stays the same.\n\nPress Esc to stop controlling. Selecting another player or exploring with the camera also stops control. 0 shows the whole floor. G previews a gesture locally. Closing Walk leaves the world running.").as_ptr(),wide("Live from Lab").as_ptr(),0);
                    return 0;
                }
                if state(|s| s.live.is_some()) {
                    MessageBoxW(h,wide("Move Alice and Bob in OpenVWorlds Lab. Walk shows their latest positions.\n\n3 follows Alice. 4 follows Bob. Drag or use WASD to explore freely.\nG previews a gesture here. V toggles avatars. 1 and 2 choose rooms. 0 fits the floor.\n\nClose this view to return to the map. Stopping or restarting the Lab ends this view.").as_ptr(),wide("Live from Lab").as_ptr(),0);
                    return 0;
                }
                MessageBoxW(h,wide("Open a .vwdesign or .vwtour with Ctrl+O or drop it onto the window.\n\nP plays or pauses a tour. R rewinds. Comma and period step through it.\n3 follows Alice. 4 follows Bob. V shows or hides avatars.\nG previews Cheer, Wave, Dance and recorded facing. Esc stops playback.\nIn a design, 3 and 4 show the default Lobby positions.\n\nWASD moves. Drag to look around or use Left and Right to turn.\nQ and E tilt the camera. Page Up and Page Down change height.\nThe wheel moves you forward and back.\n\n1 opens Lobby. 2 opens Gallery. Space looks down at the artwork. 0 fits the whole floor. Home resets the view.\nTour steps follow the selected player. Pause to explore freely.\n\nRead-only preview. No active scripts, collisions or live server.").as_ptr(),wide("OpenVWorlds Walk controls").as_ptr(),0);
            } else if state(|s| s.key(code)) {
                sync_timers(h);
            } else {
                return DefWindowProcW(h, msg, w, l);
            }
        }
        0x0201 => {
            if state(|s| s.playing) {
                state(State::pause);
                sync_timers(h);
            }
            SetCapture(h);
            state(|s| s.drag = Some((x, y)));
        }
        0x0200 if w & 1 != 0 => {
            state(|s| {
                if let Some((a, b)) = s.drag {
                    s.release_camera();
                    s.camera
                        .look((x - a) as f32 * 0.005, (b - y) as f32 * 0.005);
                    s.drag = Some((x, y));
                }
            });
            if state(|s| s.live.is_some()) {
                refresh(h);
            } else {
                InvalidateRect(h, null(), 0);
            }
        }
        0x0202 => {
            state(|s| s.drag = None);
            ReleaseCapture();
        }
        0x0215 => state(|s| s.drag = None),
        0x020a => {
            if state(|s| s.playing) {
                state(State::pause);
                sync_timers(h);
            }
            state(State::release_camera);
            state(|s| s.camera.walk(0., (w >> 16) as i16 as f32 / 300., 0.));
            if state(|s| s.live.is_some()) {
                refresh(h);
            } else {
                InvalidateRect(h, null(), 0);
            }
        }
        0x0233 => {
            let drop = w as isize;
            let n = DragQueryFileW(drop, 0, null_mut(), 0);
            let mut buf = vec![0; n as usize + 1];
            let count = DragQueryFileW(drop, 0, buf.as_mut_ptr(), n + 1);
            DragFinish(drop);
            if count != 0 && state(|s| s.live.is_none()) {
                open(h, Path::new(&OsString::from_wide(&buf[..count as usize])));
            }
        }
        _ => return DefWindowProcW(h, msg, w, l),
    }
    0
}

pub fn run() -> io::Result<()> {
    let file = match env::args_os().nth(1) {
        Some(path) => PathBuf::from(path),
        None => {
            let demo = env::current_exe()?.with_file_name("Lantern visit.vwtour");
            if demo.exists() {
                demo
            } else {
                demo.with_file_name("Kestrel court.vwdesign")
            }
        }
    };
    let live = file.as_os_str() == "--live";
    let mode = match env::args_os().nth(2).as_deref() {
        Some(flag) if live && flag == OsStr::new("--guard-move") => Some(MoveMode::Guarded),
        Some(flag) if live && flag == OsStr::new("--allow-move") => Some(MoveMode::Legacy),
        _ => None,
    };
    let allow_move = mode.is_some();
    let initial = if live {
        State::from_lab(mode)?
    } else if env::args_os().len() == 1 && !file.exists() {
        State::new(Vec::new(), "Open or drop a .vwdesign or .vwtour".into())
    } else {
        State::open(&file)?
    };
    let title = wide(&initial.caption());
    STATE.with(|s| s.replace(Some(initial)));
    unsafe {
        let class = wide("OpenVWorldsWalk");
        let instance = GetModuleHandleW(null());
        let wc = Class {
            style: 3,
            proc: window,
            cls_extra: 0,
            wnd_extra: 0,
            instance,
            icon: 0,
            cursor: LoadCursorW(0, 32512 as Text),
            brush: 0,
            menu: null(),
            name: class.as_ptr(),
        };
        if RegisterClassW(&wc) == 0 {
            return Err(Error::last_os_error());
        }
        let menu = CreateMenu();
        if menu == 0 {
            return Err(Error::last_os_error());
        }
        let people = CreatePopupMenu();
        let view = CreatePopupMenu();
        if people == 0 || view == 0 {
            return Err(Error::last_os_error());
        }
        for (group, id, text) in [
            (people, 0x33, "Follow &Alice\t3"),
            (people, 0x34, "Follow &Bob\t4"),
            (people, 0x47, "Next &gesture\tG"),
            (people, 0x56, "&Show or hide\tV"),
            (view, 0x31, "&Lobby\t1"),
            (view, 0x32, "&Gallery\t2"),
            (view, 0x20, "From &above\tSpace"),
            (view, 0x24, "&Reset view\tHome"),
            (view, 0x30, "&Whole floor\t0"),
        ] {
            if AppendMenuW(group, 0, id, wide(text).as_ptr()) == 0 {
                return Err(Error::last_os_error());
            }
        }
        if allow_move {
            let player = CreatePopupMenu();
            if player == 0 { return Err(Error::last_os_error()); }
            for (id, text) in [
                (0x4d, "&Control selected player\tM"),
                (1010, "Step &forward\tW"),
                (1011, "Step &back\tS"),
                (1012, "Step &left\tA"),
                (1013, "Step &right\tD"),
                (1014, "Enter &portal\tEnter"),
            ] {
                if AppendMenuW(player, 0, id, wide(text).as_ptr()) == 0 {
                    return Err(Error::last_os_error());
                }
            }
            if AppendMenuW(menu, 0x10, player as usize, wide("&Player").as_ptr()) == 0 {
                return Err(Error::last_os_error());
            }
        }
        for (flags, id, text) in [
            (0, 1000, "&Open…"),
            (0, 0x50, "&Play / pause"),
            (0, 0xbc, "Prev&ious"),
            (0, 0xbe, "&Next"),
            (0, 0x52, "Re&wind"),
            (0x10, people as usize, "&Avatars"),
            (0x10, view as usize, "&View"),
            (0, 1001, "&Controls"),
        ] {
            if allow_move && flags == 0 && id != 1001 { continue; }
            if AppendMenuW(menu, flags, id, wide(text).as_ptr()) == 0 {
                return Err(Error::last_os_error());
            }
        }
        let h = CreateWindowExW(
            0,
            class.as_ptr(),
            title.as_ptr(),
            0x10cf0000,
            i32::MIN,
            i32::MIN,
            980,
            665,
            0,
            menu,
            instance,
            null_mut(),
        );
        if h == 0 {
            return Err(Error::last_os_error());
        }
        enable_controls(h);
        if allow_move { refresh(h); }
        if live {
            if SetTimer(h, 3, 60, 0) == 0 {
                DestroyWindow(h);
                return Err(Error::other("Live timer unavailable"));
            }
        } else {
            DragAcceptFiles(h, 1);
        }
        let mut msg: Message = zeroed();
        loop {
            match GetMessageW(&mut msg, 0, 0, 0) {
                0 => break,
                -1 => return Err(Error::last_os_error()),
                _ => {
                    TranslateMessage(&msg);
                    DispatchMessageW(&msg);
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shared_spot_tracks_selection_and_leaves_poses_unchanged() {
        let mut s = State::new(vec![], String::new());
        let mut f = Frame::default();
        f.actors[1].x = f.actors[0].x;
        f.actors[1].dz = 1.;
        s.steps.push(f);
        s.visible = true;
        assert!(s.draw_player(0) && !s.draw_player(1) && s.caption().contains("With Bob"));
        s.selected = 1;
        assert!(!s.draw_player(0) && s.draw_player(1) && s.caption().contains("With Alice"));
        assert_eq!(s.frame().actors, f.actors);
        s.steps[0].actors[0].x += 0.5;
        assert!(s.draw_player(0) && s.draw_player(1));
        s.steps[0].actors[0].room = "Gallery";
        assert!(!s.draw_player(0) && !s.sharing_spot());
    }
    #[test]
    fn whole_floor_stops_playback_without_changing_the_tour() {
        let mut s = State::new(vec![], String::new());
        s.steps = vec![Frame::default(), Frame::default()];
        s.key(0x50);
        let before = s.frame();
        assert!(s.playing && s.key(0x30));
        assert!(!s.playing);
        assert_eq!(s.frame().actors, before.actors);
        assert_eq!(s.camera, Camera::whole_floor(&[], s.room));
        assert!(s.key(0x24));
        assert_eq!(s.camera, Camera::default());
    }
    #[test]
    fn step_pause_rewind_and_repeat() {
        let mut s = State::new(vec![], String::new());
        assert!(!s.key(0x50));
        let a = Frame::default();
        let mut b = a;
        b.ms = 90;
        b.actors[0].room = "Gallery";
        let mut c = a;
        c.ms = u64::MAX;
        s.steps = vec![a, b, c];
        s.key(0x50);
        assert_eq!(s.delay(), Some(300));
        s.advance();
        assert_eq!(s.room, "Gallery");
        assert_eq!(s.delay(), Some(2000));
        s.key(0x57);
        assert_eq!(s.delay(), None);
        s.key(0x50);
        s.advance();
        assert_eq!(s.room, "Lobby");
        assert!(!s.playing);
        s.key(0x50);
        assert!(s.playing && s.cursor == 0);
        s.key(0xbe);
        assert_eq!(s.cursor, 1);
        s.key(0x52);
        assert!(!s.playing && s.cursor == 0);
    }
}
