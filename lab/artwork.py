"""Portable Lab artwork. Import the desktop exporters' formats, never arbitrary .x scripts."""
from __future__ import annotations

from base64 import b64decode, b64encode
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine/tools/agent"))
from vworlds_agent import desktop, spritegen, xmesh

ROOMS = ("Lobby", "Gallery")
SHAPES = ("ring", "box", "column", "pedestal", "sphere", "arch", "spire", "panel")
MAX_PARTS = 12
MAX_MESH = 768 * 1024
MAX_DESIGN = MAX_PARTS * (MAX_MESH * 2 + 70000) + 4096
AVATARS = {"Alice": "nova", "Bob": "ember"}
DEFAULTS = {"Alice": desktop.COLORS, "Bob": dict(desktop.COLORS, hair="#ea7751",
                                                 cloak="#803841", tunic="#ba5362")}
PALETTE = {"cloak": 2, "tunic": 5, "trim": 6, "hair": 8, "skin": 10, "glow": 12, "eyes": 13}


def require(condition, text="Choose an unmodified export from VWorlds Tools."):
    if not condition:
        raise ValueError(text)


def read_file(path, limit):
    require(path.is_file() and not path.is_symlink(), f"Keep {path.name} beside its companion files.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, f"Unexpected file size for {path.name}.")
    return data


def import_sprite(path: Path) -> dict[str, str]:
    """Recover all seven editable colors and check that they reproduce the whole set."""
    require(path.suffix.lower() == ".spr")
    name = desktop.identifier(path.stem, "Avatar name").lower()
    gif = read_file(path.with_name(name + ".gif"), 128 * 1024)
    require(gif.startswith(b"GIF89a") and len(gif) >= 781)
    colors = {key: "#" + gif[13+3*i:16+3*i].hex() for key, i in PALETTE.items()}
    with TemporaryDirectory(prefix="lab-sprite-") as tmp:
        spritegen.generate_sprite_avatar(tmp, name, colors)
        for file in Path(tmp).iterdir():
            require(file.read_bytes() == read_file(path.with_name(file.name), 128 * 1024),
                    "Select a matching .spr, animated GIF and thumbnail made by Avatar maker.")
    return colors


def _bmp(data):
    # Desktop exports are always 128 x 128, uncompressed RGB, with a 54 byte header.
    header = struct.pack("<2sIHHIIIIHHIIIIII", b"BM", 49206, 0, 0, 54, 40, 128, 128, 1,
                         24, 0, 49152, 2835, 2835, 0, 0)
    require(len(data) == 49206 and data.startswith(header),
            "The texture should be the 128 × 128 BMP from Mesh builder.")
    return data


def _group(lines, width, maximum, *, indices=None):
    count = int(next(lines).strip().removesuffix(";"))
    require(0 < count <= maximum)
    rows = []
    for _ in range(count):
        row = next(lines).strip().rstrip(",;")
        if indices is None:
            values = tuple(map(float, row.split(";")))
            require(len(values) == width and all(abs(v) <= 10000 for v in values))
        else:
            n, _, ids = row.partition(";")
            values = tuple(map(int, ids.split(",")))
            # The column and pedestal have 10- and 8-sided caps respectively.
            require(int(n) == len(values) and len(values) in (3, 4, 8, 10))
            require(all(0 <= v < indices for v in values))
        rows.append(values)
    return rows


def _desktop_mesh(text):
    """Parse a single exported frame. Round-trip its complete canonical syntax before use."""
    require(len(text) <= MAX_MESH and text.startswith(xmesh.DX6_HEADER))
    lines = iter(text[len(xmesh.DX6_HEADER):].splitlines())
    frame = re.fullmatch(r"Frame Frame_([A-Za-z_][A-Za-z0-9_]{0,50}) \{", next(lines))
    require(frame)
    mesh = xmesh.XMesh(frame[1])
    require(next(lines) == " FrameTransformMatrix {")
    for _ in range(3):
        next(lines)
    offset = next(lines)
    require(re.fullmatch(r"  0\.000000, -?\d{1,4}\.\d{6}, 0\.000000, 1\.000000;;", offset))
    # Floor variants can have a Y translation. Placement always uses the lowest vertex.
    require(next(lines) == " }" and next(lines) == " Mesh " + mesh.name + " {")
    mesh.vertices = _group(lines, 3, 6000)
    mesh.faces = _group(lines, None, 2000, indices=len(mesh.vertices))
    require(next(lines) == "  MeshNormals {")
    mesh.normals = _group(lines, 3, 2000)
    mesh.face_normals = _group(lines, None, len(mesh.faces), indices=len(mesh.normals))
    require(len(mesh.faces) == len(mesh.face_normals) and
            all(len(a) == len(b) for a, b in zip(mesh.faces, mesh.face_normals)))
    require(next(lines) == "  }" and next(lines) == "  MeshTextureCoords {")
    mesh.uvs = _group(lines, 2, len(mesh.vertices))
    require(len(mesh.uvs) == len(mesh.vertices))
    require(next(lines) == "  }" and next(lines) == "  MeshMaterialList {")
    count = int(next(lines).strip().rstrip(";"))
    require(1 <= count <= 8 and int(next(lines).strip().rstrip(";")) == len(mesh.faces))
    mesh.face_materials = [int(next(lines).strip().rstrip(",;")) for _ in mesh.faces]
    require(all(0 <= index < count for index in mesh.face_materials))

    def components(n):
        row = tuple(map(float, next(lines).strip().rstrip(";").split(";")))
        require(len(row) == n and all(0 <= v <= 1000 for v in row))
        return row

    textures = set()
    for _ in range(count):
        require(next(lines) == "   Material {")
        mat = xmesh.XMaterial(components(4), components(1)[0], components(3), components(3))
        end = next(lines)
        if end != "   }":
            match = re.fullmatch(r'    TextureFilename \{ "([A-Za-z0-9_-]{1,48}\.bmp)"; \}', end)
            require(match)
            mat.texture = match[1]
            textures.add(mat.texture)
            require(next(lines) == "   }")
        mesh.materials.append(mat)
    require(len(textures) == 1)
    texture = textures.pop()
    desktop.identifier(texture[:-4], "Texture")
    require(mesh.to_x_text() == text.replace(offset, "  0.000000, 0.000000, 0.000000, 1.000000;;", 1))
    return mesh, texture


def parse_mesh(text):
    try:
        return _desktop_mesh(text)
    except (StopIteration, ValueError, IndexError, TypeError, OverflowError, AttributeError):
        raise ValueError("Select a text .x exported by Mesh builder with its original texture.") from None


PLACEMENT = ("x", "y", "z", "turn", "scale")
AXES = ("pitch", "roll", "width", "height", "depth")


@dataclass
class Part:
    name: str
    room: str
    mesh: xmesh.XMesh
    texture: bytes
    x: float = 0.
    y: float = 0.
    z: float = 5.
    turn: float = 0.
    scale: float = 1.
    pitch: float = 0.
    roll: float = 0.
    width: float = 1.
    height: float = 1.
    depth: float = 1.

    @classmethod
    def import_mesh(cls, path, room):
        require(path.suffix.lower() == ".x")
        name = desktop.identifier(path.stem, "Object")
        mesh, file = parse_mesh(read_file(path, MAX_MESH).decode("ascii").replace("\r\n", "\n"))
        texture = _bmp(read_file(path.with_name(file), 49206))
        return cls(name, room, mesh, texture)

    @classmethod
    def preset(cls, kind, room, pattern):
        require(kind in SHAPES and pattern in xmesh.BMP_PATTERNS and room in ROOMS)
        mesh = desktop.make_mesh(kind, desktop.DIMENSIONS[kind], "surface.bmp")
        with TemporaryDirectory(prefix="lab-texture-") as tmp:
            path = Path(tmp) / "surface.bmp"
            xmesh.generate_bmp_texture(pattern, str(path))
            return cls(kind.title(), room, mesh, path.read_bytes())

    def move(self, **options):
        values = {k: float(options.get(k, getattr(self, k))) for k in PLACEMENT + AXES}
        require(all(math.isfinite(n) for n in values.values()), "Use finite numbers.")
        require(abs(values["x"]) <= 8 and abs(values["z"]) <= 8,
                "X and Z must be between −8 and 8.")
        require(0 <= values["y"] <= 8, "Lift must be between 0 and 8.")
        require(.05 <= values["scale"] <= 5, "Scale must be between 0.05 and 5.")
        require(all(.1 <= values[key] <= 4 for key in ("width","height","depth")),
                "Width, height and depth must be between 0.1 and 4.")
        for key in ("turn", "pitch", "roll"):
            values[key] %= 360
        for k, v in values.items():
            setattr(self, k, v)

    def rotate(self, x, y, z):
        # Local X tilt, local Z roll, then heading about world Y.
        if self.pitch:
            angle = math.radians(self.pitch)
            c, s = math.cos(angle), math.sin(angle)
            y, z = y*c - z*s, y*s + z*c
        if self.roll:
            angle = math.radians(self.roll)
            c, s = math.cos(angle), math.sin(angle)
            x, y = x*c - y*s, x*s + y*c
        c, s = math.cos(math.radians(self.turn)), math.sin(math.radians(self.turn))
        return x*c + z*s, y, z*c - x*s

    def normal(self, x, y, z):
        # Inverse transpose for non-uniform scale. Leave the old case exact.
        if not self.width == self.height == self.depth:
            x, y, z = x/self.width, y/self.height, z/self.depth
            length = math.hypot(x, y, z)
            if length:
                x, y, z = x/length, y/length, z/length
        return self.rotate(x, y, z)

    def points(self):
        # Tilts pivot around the mesh's vertical midpoint. Lift measures the
        # gap underneath the transformed object, even for an upside-down mesh.
        mid = 0.
        if self.pitch or self.roll:
            ys = [y for x,y,z in self.mesh.vertices]
            mid = (min(ys) + max(ys)) / 2
        rotated = [self.rotate(x*self.width, (y-mid)*self.height, z*self.depth)
                   for x,y,z in self.mesh.vertices]
        bottom = min(point[1] for point in rotated)
        return [(self.x+x*self.scale, self.y+(y-bottom)*self.scale, self.z+z*self.scale)
                for x, y, z in rotated]

    def has_axes(self):
        return bool(self.pitch or self.roll or not self.width == self.height == self.depth == 1.)

    def record(self, version=None):
        if version is None:
            version = 2 if self.has_axes() else 1
        require(version == 2 or not self.has_axes(), "Extended placement needs a version 2 design.")
        return dict(name=self.name, room=self.room, mesh=self.mesh.to_x_text(),
                    bmp=b64encode(self.texture).decode("ascii"),
                    **{k: getattr(self, k) for k in PLACEMENT + (AXES if version == 2 else ())})

    @classmethod
    def read(cls, record, version=None):
        if version is None:
            version = 2 if any(k in record for k in AXES) else 1
        require(version == 2 or not any(k in record for k in AXES))
        mesh, _ = parse_mesh(record["mesh"])
        require(record["room"] in ROOMS)
        name = desktop.identifier(record["name"], "Object")
        obj = cls(name, record["room"], mesh, _bmp(b64decode(record["bmp"], validate=True)))
        obj.move(**{k:record[k] for k in PLACEMENT + (AXES if version == 2 else ())})
        return obj

    def append_to(self, model, texture_name):
        mesh = self.mesh
        mv, mn, mm = len(model.vertices), len(model.normals), len(model.materials)
        model.vertices.extend(self.points())
        model.uvs.extend(mesh.uvs)
        model.normals.extend(self.normal(*n) for n in mesh.normals)
        model.faces.extend(tuple(v+mv for v in face) for face in mesh.faces)
        model.face_normals.extend(tuple(v+mn for v in face) for face in mesh.face_normals)
        for mat in mesh.materials:
            model.materials.append(xmesh.XMaterial(mat.rgba, mat.power, mat.specular,
                                                   mat.emissive, texture_name if mat.texture else None))
        model.face_materials.extend(m+mm for m in mesh.face_materials)


@dataclass
class Design:
    colors: dict = field(default_factory=lambda: {k:v.copy() for k,v in DEFAULTS.items()})
    parts: list[Part] = field(default_factory=list)

    def custom(self):
        return bool(self.parts) or self.colors != DEFAULTS

    def validate(self):
        require(len(self.parts) <= MAX_PARTS, f"Use up to {MAX_PARTS} objects.")
        for room in ROOMS:
            require(sum(len(p.mesh.vertices) for p in self.parts if p.room == room) < 65532,
                    f"Use fewer objects in {room}.")

    def dumps(self):
        self.validate()
        version = 2 if any(p.has_axes() for p in self.parts) else 1
        return json.dumps(dict(version=version, colors=self.colors, parts=[p.record(version) for p in self.parts]),
                          separators=(",", ":"), sort_keys=True)

    @classmethod
    def loads(cls, data):
        try:
            require(len(data) <= MAX_DESIGN)
            doc = json.loads(data)
            require(type(doc["version"]) is int and doc["version"] in (1, 2) and isinstance(doc["parts"], list)
                    and len(doc["parts"]) <= MAX_PARTS)
            colors = doc["colors"]
            require(colors.keys() == DEFAULTS.keys())
            for palette in colors.values():
                require(palette.keys() == PALETTE.keys())
                require(all(re.fullmatch(r"#[a-fA-F0-9]{6}", v) for v in palette.values()))
            saved = cls(colors, [Part.read(item, doc["version"]) for item in doc["parts"]])
            saved.validate()
            return saved
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
            raise ValueError("Cannot read this Lab design. Choose a copy made with this version.") from None

    def stage(self, root):
        """Supply generated room geometry before a new server/viewer opens. Never touch installed art."""
        shared = root / "content/Client/Shared"
        shared.mkdir(parents=True, exist_ok=True)
        for player, stem in AVATARS.items():
            spritegen.generate_sprite_avatar(str(root / "content/Avatar Graphics"), stem, self.colors[player])
        for room, floor in zip(ROOMS, ("inlay.bmp","slate.bmp")):
            model = xmesh.build_floor(width=18, depth=18, texture=floor)
            for i, item in enumerate(self.parts):
                if item.room == room:
                    texture_name = f"art{i}.bmp"
                    (shared / texture_name).write_bytes(item.texture)
                    item.append_to(model, texture_name)
            require(len(model.vertices) < 65536, "Use fewer objects in this room.")
            model.save(str(shared / (room.lower()+".x")))
