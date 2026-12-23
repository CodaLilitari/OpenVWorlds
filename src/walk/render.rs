// Microsoft Research Source License, see ../../license.txt.
// Built with Virtual Worlds technology developed by Microsoft Research and
// contributors (http://www.vworlds.org/).
//! Small CPU renderer for the offline design viewer. Coordinates match
//! Designer (+Y points up, +Z points into the initial camera view).
use openvworlds_design::Surface;

// The native room mesh and the Designer floor span -9..9. The separate
// +/-8 limit is for object centers, not the ground under their outer faces.
const HALF_FLOOR: f32 = 9.;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Camera {
    pub x: f32,
    pub y: f32,
    pub z: f32,
    pub yaw: f32,
    pub pitch: f32,
    bounds: [f32; 3],
}

impl Default for Camera {
    fn default() -> Self {
        Self {
            x: 0.5,
            y: 2.45,
            z: -6.8,
            yaw: 0.,
            pitch: -0.035,
            bounds: [10., 15., 10.],
        }
    }
}
impl Camera {
    /// Fit the ground and all authored objects, including oversized meshes.
    pub fn whole_floor(parts: &[Surface], room: &str) -> Self {
        // Match frame()'s projection margins. Keep the room origin centered
        // so switching floors does not silently change the reference point.
        let mut height = HALF_FLOOR * 2.86 + 0.45;
        for part in parts.iter().filter(|part| part.room == room) {
            for &[x, y, z] in &part.points {
                let extent = (x.abs() as f32 * 1.82).max(z.abs() as f32 * 2.86);
                height = height.max(y as f32 + extent.max(4.) + 0.45);
            }
        }
        Self {
            x: 0.,
            z: 0.,
            y: height,
            yaw: 0.,
            pitch: -std::f32::consts::FRAC_PI_2,
            bounds: [10., height, 10.],
        }
    }
    pub fn follow(x: f32, z: f32) -> Self {
        Self {
            x,
            y: 1.35,
            z: z - 3.25,
            yaw: 0.,
            pitch: -0.107,
            bounds: [12., 15., 12.],
        }
    }
    /// Follow `a`, and keep `b` in view when they meet, without chasing a distant visitor.
    pub fn follow_both(a: super::tour::Actor, b: super::tour::Actor) -> Self {
        let mut view = Self::follow(a.x, a.z);
        let gap = (b.x - a.x).hypot(b.z - a.z);
        if a.room == b.room && gap <= 4. {
            view.x += 0.42 * (b.x - a.x);
            view.z = a.z.min(b.z) - 3.25 - 0.42 * gap;
        }
        view
    }
    pub fn look(&mut self, dx: f32, dy: f32) {
        self.yaw = (self.yaw + dx).rem_euclid(std::f32::consts::TAU);
        self.pitch =
            (self.pitch + dy).clamp(-std::f32::consts::FRAC_PI_2, std::f32::consts::FRAC_PI_2);
    }
    pub fn walk(&mut self, right: f32, forward: f32, up: f32) {
        let (s, c) = self.yaw.sin_cos();
        // Keep limits fixed until reframing, so an initial view outside
        // the ordinary navigation area remains reachable on the return trip.
        let [mx, my, mz] = self.bounds;
        self.x = (self.x + c * right + s * forward).clamp(-mx, mx);
        self.z = (self.z - s * right + c * forward).clamp(-mz, mz);
        self.y = (self.y + up).clamp(0.18, my);
    }
    // Frame actual transformed vertices. The focal length is at most
    // 0.79 widths and 1.22 heights, so these margins work even after resize.
    pub fn frame(parts: &[Surface], room: &str, above: bool) -> Self {
        let points = || {
            parts
                .iter()
                .filter(|p| p.room == room)
                .flat_map(|p| &p.points)
        };
        if points().next().is_none() {
            return if above {
                Self {
                    x: 0.,
                    y: 22.,
                    bounds: [10., 22., 10.],
                    z: 0.,
                    yaw: 0.,
                    pitch: -std::f32::consts::FRAC_PI_2,
                }
            } else {
                Self::default()
            };
        }
        let center = |k: usize| {
            let (lo, hi) = points().fold((f32::INFINITY, f32::NEG_INFINITY), |(lo, hi), p| {
                (lo.min(p[k] as f32), hi.max(p[k] as f32))
            });
            (lo + hi) * 0.5
        };
        let x = center(0);
        let mid = center(if above { 2 } else { 1 });
        let mut depth = f32::NEG_INFINITY;
        for &[a, b, c] in points() {
            let (up, back) = if above { (c, b) } else { (b, -c) };
            let distance = (1.82 * (a as f32 - x).abs()).max(2.86 * (up as f32 - mid).abs());
            depth = depth.max(back as f32 + distance.max(4.) + 0.45);
        }
        if above {
            Self {
                x,
                y: depth,
                bounds: [x.abs().max(10.), depth.max(15.), mid.abs().max(10.)],
                z: mid,
                yaw: 0.,
                pitch: -std::f32::consts::FRAC_PI_2,
            }
        } else {
            Self {
                x,
                y: mid.max(0.18),
                z: -depth,
                bounds: [x.abs().max(10.), mid.max(15.), depth.abs().max(10.)],
                yaw: 0.,
                pitch: 0.,
            }
        }
    }
}

#[derive(Clone, Copy)]
struct Vertex {
    x: f32,
    y: f32,
    z: f32,
    u: f32,
    v: f32,
}
const NEAR: f32 = 0.07;
impl Vertex {
    fn crossing(self, b: Self) -> Self {
        let t = (NEAR - self.z) / (b.z - self.z);
        let lerp = |a: f32, b: f32| a + (b - a) * t;
        Self {
            x: lerp(self.x, b.x),
            y: lerp(self.y, b.y),
            z: NEAR,
            u: lerp(self.u, b.u),
            v: lerp(self.v, b.v),
        }
    }
    fn project(self, w: f32, h: f32, f: f32) -> Self {
        // Carry reciprocal depth and u/z, v/z for perspective correction.
        let q = 1. / self.z;
        Self {
            x: w * 0.5 + f * self.x * q,
            y: h * 0.5 - f * self.y * q,
            z: q,
            u: self.u * q,
            v: self.v * q,
        }
    }
}

fn shade(rgb: u32, light: f32) -> u32 {
    let ch = |n: u32| ((((rgb >> n) & 255) as f32 * light).min(255.) as u32) << n;
    ch(0) | ch(8) | ch(16)
}
fn mix(a: u32, b: u32, t: f32) -> u32 {
    let n = (t.clamp(0., 1.) * 256.) as u32;
    let m = 256 - n;
    let pair = 0xff00ff;
    ((((a & pair) * m + (b & pair) * n) >> 8) & pair)
        | ((((a & 0xff00) * m + (b & 0xff00) * n) >> 8) & 0xff00)
}

/// Cache one soft planar shadow per room. A floating piece casts the
/// same silhouette displaced farther across the floor as its lift increases.
pub struct Shadow(Vec<u8>);

impl Shadow {
    const TEXELS: usize = 32;
    const SIZE: usize = 2 * HALF_FLOOR as usize * Self::TEXELS;

    fn coord(v: f32) -> f32 {
        (v + HALF_FLOOR) * Self::TEXELS as f32
    }

    pub fn new(parts: &[Surface], room: &str) -> Self {
        let n = Self::SIZE;
        let mut map = Image::new(n, n);
        // Shadow vertices have constant UV, so a single solid texel is sufficient.
        for object in parts.iter().filter(|p| p.room == room) {
            for face in &object.faces {
                for edge in face[1..].windows(2) {
                    let tri = [face[0], edge[0], edge[1]].map(|i| {
                        let [x, y, z] = object.points[i];
                        Vertex {
                            x: Self::coord((x + 0.57 * y) as f32),
                            y: Self::coord((z + 0.6 * y) as f32),
                            z: 1.,
                            u: 0.,
                            v: 0.,
                        }
                    });
                    map.triangle(tri, &[255], 1.);
                }
            }
        }
        let mut rows: Vec<u8> = map.rgb.into_iter().map(|v| v as u8).collect();
        let mut tmp = vec![0; n * n];
        for _ in 0..2 {
            for i in 2..rows.len() - 2 {
                if (2..n - 2).contains(&(i % n)) {
                    tmp[i] = (rows[i - 2..=i + 2].iter().map(|&p| p as u16).sum::<u16>() / 5) as u8;
                }
            }
            for i in 2 * n..rows.len() - 2 * n {
                rows[i] = ((0..5).map(|j| tmp[i - 2 * n + j * n] as u16).sum::<u16>() / 5) as u8;
            }
        }
        Self(rows)
    }

    fn amount(&self, x: f32, z: f32) -> f32 {
        let tile = |v: f32| (Self::coord(v) as usize).min(Self::SIZE - 1);
        self.0[tile(z) * Self::SIZE + tile(x)] as f32 / 255.
    }
}

pub struct Image {
    pub width: usize,
    pub height: usize,
    pub rgb: Vec<u32>,
    depth: Vec<f32>,
}
impl Image {
    pub fn new(width: usize, height: usize) -> Self {
        Self {
            width,
            height,
            rgb: vec![0; width * height],
            depth: vec![0.; width * height],
        }
    }
    fn triangle(&mut self, [a, b, c]: [Vertex; 3], tex: &[u32], light: f32) {
        let left = a.x.min(b.x).min(c.x).max(0.) as usize;
        let right = (a.x.max(b.x).max(c.x).ceil() as usize).min(self.width);
        let top = a.y.min(b.y).min(c.y).max(0.) as usize;
        let bottom = (a.y.max(b.y).max(c.y).ceil() as usize).min(self.height);
        if left >= right || top >= bottom {
            return;
        }
        let det = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
        if det.abs() < 0.00001 {
            return;
        }
        let inv = 1. / det;
        for y in top..bottom {
            let dy = y as f32 + 0.5 - a.y;
            for x in left..right {
                let dx = x as f32 + 0.5 - a.x;
                let j = ((c.y - a.y) * dx - (c.x - a.x) * dy) * inv;
                let k = ((b.x - a.x) * dy - (b.y - a.y) * dx) * inv;
                let i = 1. - j - k;
                if i < -1e-5 || j < -1e-5 || k < -1e-5 {
                    continue;
                }
                let p = y * self.width + x;
                let q = i * a.z + j * b.z + k * c.z;
                if q <= self.depth[p] {
                    continue;
                }
                let uv = |a: f32, b: f32, c: f32| {
                    let t = (i * a + j * b + k * c) / q;
                    (((t - t.floor()) * 128.) as usize).min(127)
                };
                let color = if tex.len() == 1 {
                    tex[0]
                } else {
                    tex[uv(a.v, b.v, c.v) * 128 + uv(a.u, b.u, c.u)]
                };
                if color == super::sprites::CLEAR {
                    continue;
                }
                self.depth[p] = q;
                self.rgb[p] = shade(color, light);
            }
        }
    }
    fn face(&mut self, tri: [Vertex; 3], f: f32, tex: &[u32], light: f32) {
        // Clip before division. A triangle cut by the near plane has at most four corners.
        let mut poly = [tri[0]; 4];
        let mut n = 0;
        let mut prev = tri[2];
        for v in tri {
            if (v.z >= NEAR) != (prev.z >= NEAR) {
                poly[n] = prev.crossing(v);
                n += 1;
            }
            if v.z >= NEAR {
                poly[n] = v;
                n += 1;
            }
            prev = v;
        }
        if n < 3 {
            return;
        }
        for v in &mut poly[..n] {
            *v = v.project(self.width as f32, self.height as f32, f);
        }
        for i in 2..n {
            self.triangle([poly[0], poly[i - 1], poly[i]], tex, light);
        }
    }

    pub fn avatar(&mut self, cam: Camera, actor: super::tour::Actor, tex: &[u32]) {
        let (vx, vz) = (cam.x - actor.x, cam.z - actor.z);
        let d = vx.hypot(vz);
        if d < 0.0001 {
            return;
        }
        let (sy, cy) = cam.yaw.sin_cos();
        let (sp, cp) = cam.pitch.sin_cos();
        let f = (self.width as f32 * 0.79).min(self.height as f32 * 1.22);
        // Rotate a two-unit vertical plane around Y to face the viewer.
        let [a, b, c, e] = [(0., 0.), (1., 0.), (1., 1.), (0., 1.)].map(|(u, v)| {
            let side = (2. * u - 1.) / d;
            let (x, y, z) = (-vx - vz * side, 2. * (1. - v) - cam.y, -vz + vx * side);
            let depth = sy * x + cy * z;
            Vertex {
                x: x * cy - z * sy,
                y: y * cp - depth * sp,
                z: y * sp + depth * cp,
                u,
                v,
            }
        });
        self.face([a, b, c], f, tex, 1.);
        self.face([a, c, e], f, tex, 1.);
    }

    pub fn render(&mut self, cam: Camera, parts: &[Surface], room: &str, shadow: &Shadow) {
        let (sy, cy) = cam.yaw.sin_cos();
        let (sp, cp) = cam.pitch.sin_cos();
        let w = self.width as f32;
        let h = self.height as f32;
        let f = (w * 0.79).min(h * 1.22);
        let visible = || parts.iter().filter(|p| p.room == room);
        // All authored vertices are on or above the floor. Keep the grid
        // behind coplanar tiles and reserve depth testing for real geometry.
        let horizon = 0xf9ddae;
        for y in 0..self.height {
            let ray = (0.5 * h - y as f32 - 0.5) / f;
            let dy = sp + cp * ray;
            let sky = mix(horizon, 0x3c8299, dy * 2.25);
            let z = -cam.y / dy;
            let forward = z * (cp - sp * ray);
            for x in 0..self.width {
                let p = y * self.width + x;
                self.depth[p] = 0.;
                self.rgb[p] = sky;
                if dy >= 0. {
                    continue;
                }
                let right = (x as f32 + 0.5 - 0.5 * w) * z / f;
                let a = cam.x + right * cy + forward * sy;
                let b = cam.z - right * sy + forward * cy;
                let d = a.abs().max(b.abs());
                let color = if d < HALF_FLOOR + 0.03 {
                    let line = (a - a.round()).abs().min((b - b.round()).abs());
                    let base = if (a.floor() as i32 + b.floor() as i32) & 1 == 0 {
                        0x345260
                    } else {
                        0x375765
                    };
                    if d > HALF_FLOOR - 0.06 {
                        0xd7b887
                    } else {
                        let tile = mix(base, 0x60828b, 1. - line / (0.009 + z / f));
                        mix(tile, 0x081926, shadow.amount(a, b) * 0.7)
                    }
                } else {
                    0x406471
                };
                self.rgb[p] = mix(color, horizon, 1. - 1. / (1. + d * d * 0.00135));
            }
        }
        for part in visible() {
            let mut corners = Vec::with_capacity(part.points.len());
            for (&[x, y, z], &[u, v]) in part.points.iter().zip(&part.uv) {
                let (x, y, z) = (x as f32 - cam.x, y as f32 - cam.y, z as f32 - cam.z);
                let depth = sy * x + cy * z;
                corners.push(Vertex {
                    x: x * cy - z * sy,
                    y: y * cp - depth * sp,
                    z: y * sp + depth * cp,
                    u: u as f32,
                    v: v as f32,
                });
            }
            for (face, color) in part.faces.iter().zip(&part.face_colors) {
                let texture = match color {
                    Some(rgb) => std::slice::from_ref(rgb),
                    None => &part.texture[..],
                };
                for edge in face[1..].windows(2) {
                    let idx = [face[0], edge[0], edge[1]];
                    let [a, b, c] = idx.map(|i| part.points[i]);
                    let diff = |v: [f64; 3]| [v[0] - a[0], v[1] - a[1], v[2] - a[2]];
                    let ([x, y, z], [u, v, w]) = (diff(b), diff(c));
                    let n = [y * w - z * v, z * u - x * w, x * v - y * u];
                    let len = n[0].hypot(n[1]).hypot(n[2]);
                    if len < 1e-12 {
                        continue;
                    }
                    let lambert = (-0.44 * n[0] + 0.77 * n[1] - 0.46 * n[2]).abs() / len;
                    self.face(
                        idx.map(|i| corners[i]),
                        f,
                        texture,
                        0.62 + 0.55 * lambert as f32,
                    );
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample(z: f32) -> [Vertex; 3] {
        [(-0.7, -0.7), (0.7, -0.7), (0., 0.7)].map(|(x, y)| Vertex {
            x,
            y,
            z,
            u: -0.25,
            v: 1.25,
        })
    }

    #[test]
    fn occlusion_is_independent_of_object_order() {
        let mut image = Image::new(50, 50);
        let mut texture = vec![0; 128 * 128];
        texture[128 * 32 + 96] = 0x00dd22;
        for z in [2., 1., 3.] {
            image.face(sample(z), 25., &texture, z);
        }
        assert_eq!(image.rgb[25 * 50 + 25], 0x00dd22);
    }
    #[test]
    fn near_plane_and_back_of_camera() {
        let mut image = Image::new(50, 50);
        let texture = vec![0x123456; 128 * 128];
        image.face(sample(-1.), 25., &texture, 1.);
        assert!(image.rgb.iter().all(|&p| p == 0));
        let mut tri = sample(1.);
        tri[2].z = -0.25;
        image.face(tri, 25., &texture, 1.);
        assert!(image.rgb.contains(&0x123456));
        assert!(image
            .depth
            .iter()
            .all(|&v| v.is_finite() && v <= 1. / NEAR + 0.001));
    }
    #[test]
    fn floor_matches_staged_eighteen_unit_mesh() {
        let mut frame = Image::new(101, 101);
        let shadow = Shadow::new(&[], "Lobby");
        let mut cam = Camera::frame(&[], "Lobby", true);
        // Sample the exact ray through the center of an odd-sized image.
        // Half units avoid the integer grid lines.
        for d in [8.5_f32, 9., 9.5] {
            for (x, z) in [(d, 1.5), (-d, 1.5), (1.5, d), (1.5, -d)] {
                cam.x = x;
                cam.z = z;
                frame.render(cam, &[], "Lobby", &shadow);
                let color = if d > 9. {
                    0x406471
                } else if d == 9. {
                    0xd7b887
                } else if x + z < 0. {
                    0x345260
                } else {
                    0x375765
                };
                let expected = mix(color, 0xf9ddae, 1. - 1. / (1. + d * d * 0.00135));
                assert_eq!(frame.rgb[50 * 101 + 50], expected, "floor at {x}, {z}");
            }
        }
    }

    #[test]
    fn shadows_reach_beyond_the_last_valid_object_center() {
        let mut part = Surface {
            name: "Outer tile".into(),
            room: "Gallery".into(),
            points: vec![],
            faces: vec![vec![0, 1, 2, 3]],
            face_colors: vec![None],
            texture: vec![0; 128 * 128],
            uv: vec![[0., 0.]; 4],
        };
        for (x, z) in [(8., 0.), (-8., 0.), (0., 8.), (0., -8.)] {
            part.points = vec![
                [x - 0.6, 0., z - 0.6],
                [x + 0.6, 0., z - 0.6],
                [x + 0.6, 0., z + 0.6],
                [x - 0.6, 0., z + 0.6],
            ];
            let shadow = Shadow::new(std::slice::from_ref(&part), "Gallery");
            assert_eq!(shadow.amount(x as f32 * 1.05, z as f32 * 1.05), 1.);
            assert_eq!(shadow.amount(x as f32 * 1.1, z as f32 * 1.1), 0.);
        }
    }

    #[test]
    fn separate_room_shadows_and_empty_view() {
        let object = Surface {
            name: "Square".into(),
            room: "Lobby".into(),
            points: vec![[-1., 0., -1.], [1., 0., -1.], [1., 0., 1.], [-1., 0., 1.]],
            faces: vec![vec![0, 1, 2, 3]],
            face_colors: vec![None],
            texture: vec![0; 128 * 128],
            uv: vec![[0., 0.]; 4],
        };
        let objects = [object];
        let dark = Shadow::new(&objects, "Lobby");
        let clear = Shadow::new(&objects, "Gallery");
        assert_eq!(dark.amount(0., 0.), 1.);
        assert_eq!(clear.amount(0., 0.), 0.);
        assert_eq!(dark.amount(-3., 0.), 0.);
        let mut image = Image::new(120, 80);
        image.render(
            Camera::frame(&objects, "Gallery", true),
            &objects,
            "Gallery",
            &clear,
        );
        assert!(image.rgb.iter().all(|&p| p != 0));
    }
    #[test]
    fn horizontal_turn_retains_overhead_pitch() {
        let mut c = Camera::frame(&[], "Gallery", true);
        let pitch = c.pitch;
        c.look(0.075, 0.);
        assert_eq!(c.pitch, pitch);
    }
    #[test]
    fn navigation_can_return_to_start_outside_normal_limits() {
        let mut c = Camera::frame(&[], "Gallery", true);
        let start = c.y;
        c.walk(0., 0., -0.3);
        c.walk(0., 0., 0.3);
        assert!((c.y - start).abs() < 1e-4);
    }
    #[test]
    fn flat_floor_artwork_appears_in_front_of_grid() {
        let part = Surface {
            name: "Tile".into(),
            room: "Gallery".into(),
            points: vec![[-1., 0., -1.], [1., 0., -1.], [1., 0., 1.], [-1., 0., 1.]],
            faces: vec![vec![0, 1, 2, 3]],
            face_colors: vec![None],
            texture: vec![0xff0000; 128 * 128],
            uv: vec![[0., 0.]; 4],
        };
        let mut parts = [part];
        let mut frame = Image::new(120, 80);
        frame.render(
            Camera::frame(&parts, "Gallery", true),
            &parts,
            "Gallery",
            &Shadow::new(&parts, "Gallery"),
        );
        let count = frame.rgb.iter().filter(|p| **p == 0xff0000).count();
        assert!(count > 1500, "only {count} red pixels");
        parts[0].face_colors[0] = Some(0x00ff00);
        frame.render(
            Camera::frame(&parts, "Gallery", true),
            &parts,
            "Gallery",
            &Shadow::new(&parts, "Gallery"),
        );
        assert_eq!(frame.rgb.iter().filter(|p| **p == 0x00ff00).count(), count);
        assert!(!frame.rgb.contains(&0xff0000));
    }
    #[test]
    fn frame_keeps_tall_and_off_center_objects_visible() {
        let parts = [Surface {
            name: "Gate".into(),
            room: "Gallery".into(),
            points: vec![[-4., 0., 3.], [4.9, 6.3, 2.4], [1., 5., 5.5]],
            faces: vec![],
            face_colors: vec![],
            texture: vec![],
            uv: vec![],
        }];
        for above in [true, false] {
            let cam = Camera::frame(&parts, "Gallery", above);
            for &[a, b, c] in &parts[0].points {
                let x = a as f32 - cam.x;
                let (dy, dz) = (b as f32 - cam.y, c as f32 - cam.z);
                let (y, z) = if above { (dz, -dy) } else { (dy, dz) };
                assert!(z > NEAR && x.abs() * 0.79 / z < 0.47 && y.abs() * 1.22 / z < 0.47);
            }
        }
    }
    #[test]
    fn overview_fits_the_room_as_well_as_large_off_center_meshes() {
        let parts = [Surface {
            name: "Edge".into(),
            room: "Lobby".into(),
            points: vec![[21., 6., -12.], [8., 2., 0.]],
            faces: vec![],
            face_colors: vec![],
            texture: vec![],
            uv: vec![],
        }];
        let mut view = Camera::whole_floor(&parts, "Lobby");
        let empty = Camera::whole_floor(&parts, "Gallery");
        assert!(empty.y < view.y && 9. * 1.22 / empty.y < 0.47);
        assert_eq!((view.x, view.z, view.yaw), (0., 0., 0.));
        for &[x, y, z] in &parts[0].points {
            let depth = view.y - y as f32;
            assert!(x.abs() as f32 * 0.79 / depth < 0.47);
            assert!(z.abs() as f32 * 1.22 / depth < 0.47);
        }
        let initial = view;
        view.walk(0., 0., -1.);
        view.walk(0., 0., 1.);
        assert_eq!(view, initial);
    }

    #[test]
    fn walk_is_relative_and_bounded() {
        let mut cam = Camera::default();
        cam.look(std::f32::consts::FRAC_PI_2, 8.);
        cam.walk(0., 4., -100.);
        assert!((cam.x - 4.5).abs() < 1e-5);
        assert_eq!(cam.y, 0.18);
        cam.walk(0., 50., 100.);
        assert_eq!((cam.x, cam.y), (10., 15.));
    }
}

#[test]
fn transparent_pixels_leave_depth_for_distant_geometry() {
    let actor = super::tour::Frame::default().actors[0];
    let mut image = Image::new(120, 120);
    let cam = Camera::follow(actor.x, actor.z);
    let mut tex = vec![super::sprites::CLEAR; 128 * 128];
    for line in tex.chunks_mut(128) {
        line[..64].fill(0x11aa33)
    }
    let mut rear = actor;
    rear.z += 0.7;
    image.avatar(cam, actor, &tex);
    image.avatar(cam, rear, &[0x332211]);
    assert_eq!(image.rgb[60 * 120 + 50], 0x11aa33);
    assert_eq!(image.rgb[60 * 120 + 70], 0x332211);
    let mut other = Image::new(120, 120);
    other.avatar(cam, rear, &[0x332211]);
    other.avatar(cam, actor, &tex);
    assert_eq!(image.rgb, other.rgb);
}
