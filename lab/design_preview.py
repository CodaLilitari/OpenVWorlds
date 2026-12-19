"""Read-only two-room preview for Lab designs. Never opens a checkpoint."""
from __future__ import annotations

from math import cos, sin, radians
import json
import subprocess

import artwork

FONT = "Segoe UI"
INK = "#102435"
LIGHT = "#def7fa"
ACCENT = "#80ead2"
HUES = (("#67e7d1", "#43babd", "#268994"), ("#ffd17c", "#f19a63", "#c56d56"),
        ("#bdbaff", "#928de7", "#756abf"), ("#feaecb", "#d67aa7", "#a75e96"))


def local_summary(design):
    return dict(colors=design.colors, parts=[
        dict(room=part.room, name=part.name, points=part.points(), polygons=part.mesh.faces)
        for part in design.parts])


def read(source, data, design, enabled):
    """The desktop reader remains responsible for the live world and the save."""
    if enabled and (source / "design-reader").is_file():
        try:
            run = subprocess.run([source / "openvworlds-host.exe", "--preview-design", "-"],
                                 input=data, capture_output=True, check=True, timeout=6,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            report = json.loads(run.stdout)
            # Older hosts can still start sessions. A preview mismatch must
            # never block a save the installed desktop loader can open.
            if (report["colors"] == design.colors and len(report["parts"]) == len(design.parts)
                    and all(p["room"] == part.room and p["name"] == part.name
                            and len(p["points"]) == len(part.mesh.vertices)
                            and p["polygons"] == [list(f) for f in part.mesh.faces]
                            for p, part in zip(report["parts"], design.parts))):
                return report, "rust"
        except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError):
            pass
        return local_summary(design), "fallback"
    return local_summary(design), "python"


def project(x, y, z, ca, sa):
    across, back = x*ca - z*sa, x*sa + z*ca
    # Parallel camera from above. Farther triangles are painted first.
    return across, -0.55*back - 0.835*y, 0.835*back - 0.55*y


class Preview:
    def __init__(self):
        self.set_design(artwork.Design())

    def set_design(self, design, model=None):
        self.model = model if model is not None else local_summary(design)
        self.room = self.model["parts"][0]["room"] if self.model["parts"] else "Lobby"
        self.selected = None
        self.angle = 28
        self.drag = None
        self._drawn = None

    def switch(self):
        self.room = "Lobby" if self.room == "Gallery" else "Gallery"

    def draw(self, canvas, w, h):
        key = self.room, self.angle, self.selected, w, h
        if self._drawn == key and canvas.find_withtag("preview"):
            return
        self._drawn = key
        canvas.delete("all")
        room = self.room
        indices = [i for i,p in enumerate(self.model["parts"]) if p["room"] == room]
        parts = [self.model["parts"][i] for i in indices]
        tint, tile, alternate, grid = (
            ("#cabaff", "#3b3863", "#413e6a", "#635c8c") if room == "Gallery"
            else ("#84e2dc", "#1c4558", "#214f62", "#32657a"))
        canvas.create_rectangle(0, 0, w, h, fill=INK, outline="", tags="preview")
        canvas.create_text(16, 20, anchor="w", text=room, fill=tint, font=(FONT, 12, "bold"))
        count = len(parts)
        summary = "Default room" if not count else (parts[0]["name"] if count == 1 else f"{count} objects")
        if len(summary) > 21:
            summary = summary[:20] + "…"
        canvas.create_text(w-16, 20, anchor="e", text=summary, fill=LIGHT, font=(FONT, 10))
        ca, sa = cos(radians(self.angle)), sin(radians(self.angle))
        projected = [[project(*p, ca, sa) for p in part["points"]] for part in parts]
        frame = [project(x, 0, z, ca, sa) for x in (-9, 9) for z in (-9, 9)]
        for points in projected:
            frame.extend(points)
        xmin, xmax = min(p[0] for p in frame), max(p[0] for p in frame)
        ymin, ymax = min(p[1] for p in frame), max(p[1] for p in frame)
        unit = min((w-46)/(xmax-xmin), max(24, h-100)/(ymax-ymin))
        cx, cy = w/2 - unit*(xmin+xmax)/2, h/2 - unit*(ymin+ymax)/2

        def screen(p):
            return cx+unit*p[0], cy+unit*p[1]

        def ground(x, z):
            return screen(project(x, 0, z, ca, sa))

        for i in range(-9, 9, 2):
            for j in range(-9, 9, 2):
                canvas.create_polygon(ground(i,j), ground(i+2,j), ground(i+2,j+2), ground(i,j+2),
                                      fill=tile if (i+j)%4 else alternate, outline=grid)
        canvas.create_polygon(*(ground(x,z) for x,z in ((-9,-9),(-9,9),(9,9),(9,-9))),
                              outline=tint, width=2, fill="")
        # Label the axes so objects can be found in Design after rotating the scene.
        for x, z, text in ((0, 9, "+Z"), (9, 0, "+X")):
            tx, ty = ground(x, z)
            canvas.create_text(tx, ty, text=text, font=(FONT, 9, "bold"), fill=LIGHT)

        triangles = []
        for index, (part, points) in enumerate(zip(parts, projected)):
            colors = HUES[index % len(HUES)]
            border = LIGHT if self.selected == indices[index] and count > 1 else INK
            poly = part["polygons"]
            # Large imported models use a coarse preview while the complete
            # mesh remains available in Design and Open 3D.
            stride = (len(poly)+399)//400
            for face in poly[::stride]:
                vertices = [points[i] for i in face]
                a, b, c = vertices[:3]
                cross = (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
                if abs(cross) < 1e-10:
                    continue
                shade = 0 if abs(a[1]-b[1])+abs(c[1]-b[1]) < abs(a[0]-b[0])+abs(c[0]-b[0]) else 1
                if cross < 0:
                    shade += 1
                triangles.append((sum(v[2] for v in vertices)/len(face), vertices, colors[shade], border))
        for _, vertices, color, border in sorted(triangles, key=lambda f: -f[0]):
            canvas.create_polygon(*(screen(p) for p in vertices), fill=color, outline=border, tags="mesh")
        if not parts:
            canvas.create_text(cx, cy, text="No added objects", font=(FONT, 11, "bold"), fill=LIGHT)
        canvas.create_line(14,h-40,w-14,h-40,fill="#2b475a")
        for i, name in enumerate(("Alice", "Bob")):
            x = 16 + i*w/2
            canvas.create_text(x,h-20,text=name,fill=LIGHT,font=(FONT,9,"bold"),anchor="w")
            swatch = min(17,(w/2-72)/7)
            for j, channel in enumerate(artwork.PALETTE):
                px = x+48+j*swatch
                canvas.create_rectangle(px,h-26,px+swatch-2,h-14,
                                        fill=self.model["colors"][name][channel],outline="",tags="swatch")
