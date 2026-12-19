"""A small local scene built with the same exporters as the desktop tools."""
from pathlib import Path

from vworlds_agent import spritegen, xmesh


def assets():
    shared = Path("content/Client/Shared")
    shared.mkdir(parents=True, exist_ok=True)
    sprites = "content/Avatar Graphics"
    spritegen.generate_sprite_avatar(sprites, "nova")
    spritegen.generate_sprite_avatar(sprites, "ember", {
        "hair": "#EA7751", "cloak": "#803841", "tunic": "#BA5362"})
    spritegen.generate_sprite_avatar(sprites, "default", {
        "cloak": "#174E5D", "tunic": "#087C84"})
    for file, pattern in (("inlay", "observatory_marble"), ("brass", "burnished_brass"),
                          ("slate", "terrace_slate"), ("sky", "night_sky")):
        xmesh.generate_bmp_texture(pattern, str(shared / (file + ".bmp")))
    for file, mesh in {
        "default": xmesh.build_sphere(radius=.26),
        "lobby": xmesh.build_floor(width=18, depth=18, texture="inlay.bmp"),
        "gallery": xmesh.build_floor(width=18, depth=18, texture="slate.bmp"),
        "walls": xmesh.build_walls(width=18, depth=18, texture="sky.bmp"),
        "arch": xmesh.build_arch(texture="brass.bmp"),
        "column": xmesh.build_column(texture="brass.bmp"),
    }.items():
        mesh.save(str(shared / (file + ".x")))


def decorate(world, lobby, gallery, entrance, exit_door):
    assets()

    def prop(room, label, mesh, x, z):
        thing = world.CreateInstance(room.Name + label, world.Exemplar("Artifact"))
        thing.MoveInto(room)
        thing.InitializeGraphics(mesh, float(x), 0.0, float(z), 0.0, 0.0, 1.0)

    for room, door in ((lobby, entrance), (gallery, exit_door)):
        room.GeometryName = room.Name.lower() + ".x"
        prop(room, "Walls", "walls.x", 0, 0)
        prop(room, "West", "column.x", -4, 6)
        prop(room, "East", "column.x", 4, 6)
        door.InitializeGraphics("arch.x", 0.0, 0.0, 7.0, 0.0, 0.0, -1.0)
