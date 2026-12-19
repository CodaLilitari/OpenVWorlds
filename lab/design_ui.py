"""The local Lab's editable scene and avatar palette. All changes stay in a draft until applied."""
from __future__ import annotations

from copy import copy, deepcopy
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import tkinter as tk
from tkinter import colorchooser, filedialog, ttk, messagebox

import design_files

import artwork as art
from room_ui import action, enable, label, INK, PAGE, PAPER, NOTE, MINT, TEAL, FONT

FIELDS = {"x": "X", "z": "Z", "y": "Lift", "turn": "Turn °", "scale": "Scale",
          "pitch": "Tilt °", "roll": "Roll °", "width": "Width", "height": "Height", "depth": "Depth"}
HANDLES = {"move": ("Move", "fleur"), "y": ("Lift", "sb_v_double_arrow"),
           "turn": ("Turn", "sb_h_double_arrow"), "scale": ("Scale", "sb_h_double_arrow"),
           "pitch": ("Tilt", "sb_h_double_arrow"), "roll": ("Roll", "sb_h_double_arrow"),
           "width": ("Width", "sb_h_double_arrow"), "height": ("Height", "sb_v_double_arrow"),
           "depth": ("Depth", "sb_h_double_arrow")}
MODES = {
    "Place": (("x","z","y","turn","scale"), ("move","y","turn","scale"),
              "Drag a shape. Tap X, Y or Z to lock an axis, again to unlock. Esc cancels."),
    "Rotate": (("turn","pitch","roll"), ("turn","pitch","roll"),
               "Drag left or right to rotate. Hold Shift for 15° steps. Lift stays above the floor."),
    "Stretch": (("width","height","depth","scale"), ("width","height","depth","scale"),
                "Resize local axes from 0.1 to 4. Drag Height vertically. Scale changes all three."),
}
# spritegen._render_avatar_frame and _build_palette use these frame and ink indices.
POSES = ("Front", "Blink", "Idle", "Back", "Left", "Right", "Back left", "Back right",
         "Idle A", "Idle B", "Cheer", "Wave A", "Wave B", "Wave A", "Wave B",
         "Shrug A", "Shrug B", "Sad", "Angry", *(f"Dance {i}" for i in range(1, 9)))
INK_PARTS = {v: k for k, v in art.PALETTE.items()}
INK_PARTS.update({3: "cloak", 4: "cloak", 7: "trim", 9: "hair", 11: "skin"})
AVATAR_HINT = "Click a color on the avatar to edit it. Use the pose list to check different views."
GOLD = "#ffcd73"
DEFAULT_ELEVATION = math.atan2(.64, .77)
AXIS_COLORS = {"x": "#ffa28c", "y": "#8ce8c0", "z": "#93caff"}
# Each orthographic view maps screen right and screen up to two world axes.
# Looking in from positive X makes positive Z point right in Side.
PLANES = {"Top": ("x", "z"), "Front": ("x", "y"), "Side": ("z", "y")}


@dataclass
class Drag:
    mode: str
    x: int
    y: int
    origin: tuple
    unit: float
    angle: float
    view: str = "Orbit"
    elevation: float = DEFAULT_ELEVATION
    axis: str = ""
    last: tuple | None = None

    @property
    def part(self):
        parts, _, index, _ = self.origin
        return parts[index]

    def axis_vector(self):
        """Screen displacement per world unit on the currently locked axis."""
        c, s = math.cos(self.angle), math.sin(self.angle)
        rise = math.sin(self.elevation)
        return {"x": (c, -rise*s), "y": (0, -math.cos(self.elevation)),
                "z": (-s, -rise*c)}[self.axis]

    def transform(self, x, y, snap):
        """Measure from the press, so returning to it restores the exact original."""
        initial = self.part
        dx, dy = x - self.x, y - self.y

        def quantize(value, step, low, high):
            if snap:
                value = round(value / step) * step
            return round(max(low, min(high, value)), 2)

        if self.mode == "move":
            # Transform from the press on *every* motion, including a return to
            # either baseline, or a change of axis lock partway through a drag.
            changes = {key: getattr(initial, key) for key in ("x", "y", "z")}
            if self.axis:
                u, v = self.axis_vector()
                steps = {self.axis: (u*dx + v*dy) / (u*u + v*v)}
            elif self.view in PLANES:
                steps = dict(zip(PLANES[self.view], (dx, -dy)))
            else:
                c, s = math.cos(self.angle), math.sin(self.angle)
                depth = -dy / math.sin(self.elevation)
                steps = {"x": dx*c + depth*s, "z": depth*c - dx*s}
            for key, delta in steps.items():
                if abs(delta) > 1e-9:
                    changes[key] = quantize(changes[key] + delta / self.unit,
                                            .25, 0 if key == "y" else -8, 8)
            return changes
        if self.mode == "y":
            scale = math.cos(self.elevation) if self.view == "Orbit" else 1
            return dict(y=quantize(initial.y - dy / (scale*self.unit), .25, 0, 8) if dy else initial.y)
        if self.mode == "scale":
            return dict(scale=quantize(initial.scale + dx / 100, .1, .05, 5) if dx else initial.scale)
        value = getattr(initial, self.mode)
        if self.mode in ("width", "height", "depth"):
            delta = -dy if self.mode == "height" else dx
            return {self.mode: quantize(value + delta/100, .1, .1, 4) if delta else value}
        turn = value + dx
        if snap and dx:
            turn = 15 * round(turn / 15)
        elif dx % 360 == 0:
            turn = value
        return {self.mode: turn}


@lru_cache(maxsize=27)
def pixels(index):
    return art.spritegen._render_avatar_frame(index)


class Designer:
    def __init__(self, lab, *, standalone=False):
        self.lab = lab
        self.standalone = standalone
        self.saved_data = lab.design.dumps()
        self.draft = deepcopy(lab.design)
        self.running = lab.state["status"] == "ready"
        self.angle = -.38
        self.elevation = DEFAULT_ELEVATION
        self.zoom = 1.
        self.center = (0, 0, 0)
        self.selected = None
        self.drag = None
        self.orbit_drag = None
        self.mode = "Place"
        self.before, self.after = [], []
        self.animation = None
        top = self.top = lab.root if standalone else tk.Toplevel(lab.root)
        top.title("OpenVWorlds Lab  ·  Design")
        top.configure(bg=PAGE)
        top.geometry("940x618")
        top.minsize(810, 560)
        if standalone:
            top.title("OpenVWorlds Designer")
        else:
            top.transient(lab.root)
        top.protocol("WM_DELETE_WINDOW", self.cancel)
        top.bind("<Escape>", self.escape)
        top.bind("<Destroy>", self.on_destroy)
        style = ttk.Style(top)
        style.configure("Lab.TNotebook", background=PAGE, borderwidth=0)
        style.configure("Lab.TNotebook.Tab", padding=(20, 8), font=(FONT, 10, "bold"))
        style.map("Lab.TNotebook.Tab", background=[("selected", PAPER), ("!selected", INK)],
                  foreground=[("selected", TEAL), ("!selected", PAPER)])
        bottom = tk.Frame(top, bg=PAGE, padx=14, pady=10)
        bottom.pack(side="bottom", fill="x")
        self.apply = action(bottom, "Apply & restart" if self.running else "Use design", self.accept)
        if standalone:
            self.apply.configure(text="Save a copy…", command=lambda: self.files.show())
        self.apply.pack(side="right")
        action(bottom, "Close" if standalone else "Cancel", self.cancel, "Restart.TButton").pack(side="right", padx=8)
        self.message = label(bottom, size=9, fg=NOTE, bg=PAGE, justify="left", wraplength=490)
        self.message.pack(side="left", fill="x", expand=True)
        self.book = ttk.Notebook(top, style="Lab.TNotebook")
        self.book.pack(fill="both", expand=True, padx=14, pady=(14, 0))
        self.scene = tk.Frame(self.book, bg=PAPER, padx=14, pady=12)
        self.avatar = tk.Frame(self.book, bg=PAPER, padx=14, pady=12)
        self.book.add(self.scene, text="Room objects")
        self.book.add(self.avatar, text="Avatars")
        self.book.enable_traversal()
        self.scene_controls()
        self.avatar_controls()
        self.files = None
        if hasattr(lab, "backend") and hasattr(lab.backend, "saves"):
            folder = lab.backend.source.parent
            writer = folder / "openvworlds-design.exe"
            library = design_files.Library(lab.backend.saves, writer if writer.is_file() else None)
            self.files = design_files.Files(self, library)
            top.bind("<Control-s>", self.files.show)
        self.book.bind("<<NotebookTabChanged>>", self.tab_changed)
        self.status("Applying restarts the server and clears chat. Save a copy afterwards."
                    if self.running else "Use design, then Start and Open 3D. Save a copy to keep your work.")
        if standalone:
            self.status("Ctrl+S opens Design files. Try the example there or save your own room.")
        else:
            top.grab_set()
        top.focus_set()

    def tab_changed(self, event):
        self.stop()
        self.end_mix()
        # Preserve a typed transform before an avatar snapshot or file operation
        # can rebuild the selection. Keep malformed input visible for repair.
        if self.book.select() != str(self.scene) and not self.commit():
            self.book.select(self.scene)
        elif self.book.select() == str(self.avatar):
            self.status(AVATAR_HINT)
        elif self.book.select() == str(self.scene) and self.message.cget("text") == AVATAR_HINT:
            self.status("Choose a shape to move, rotate or stretch.")

    def status(self, text, error=False):
        self.message.configure(text=text, fg="#a82b20" if error else NOTE)

    def accept(self):
        if not self.commit():
            self.book.select(self.scene)
            return
        try:
            self.draft.validate()
        except ValueError as e:
            self.status(str(e), True)
            return
        if self.running and self.lab.state["status"] != "ready":
            self.status("The server is no longer connected. Close Design and retry.", True)
            return
        self.lab.use_design(self.draft)
        self._close()

    def on_destroy(self, e):
        if e.widget == self.top:
            self.stop()
            self.lab.designer = None

    def unsaved(self):
        # Test pending input without committing it or changing undo history.
        try:
            if self.selected is not None:
                item = self.draft.parts[self.selected]
                edited = copy(item)
                edited.move(**{k: v.get() for k, v in self.values.items()})
                if edited != item:
                    return True
            return self.draft.dumps() != self.saved_data
        except ValueError:
            return True

    def cancel(self):
        if self.unsaved() and not messagebox.askyesno(
                "Discard changes?", "Discard the unsaved changes to this design?",
                parent=self.top, default="no"):
            return
        self._close()

    def _close(self):
        self.stop()
        self.top.grab_release()
        self.top.destroy()

    def escape(self, event):
        if self.drag:
            self.finish_drag(cancel=True)
        elif self.channel_drag is not None:
            original, scale = self.channel_drag
            self.channel_drag = None
            # End Tk's scale gesture too, so further motion before the real
            # mouse release cannot put the cancelled color back.
            scale.event_generate("<ButtonRelease-1>")
            self.draft.colors = original[3]
            self.redraw()
            self.status("Color adjustment cancelled.")
        elif self.orbit_drag:
            view, self.center, self.zoom, self.angle, self.elevation = self.camera_before_orbit
            self.view.set(view)
            self.show_fields()
            self.orbit_drag = None
            self.canvas.configure(cursor="")
            self.draw()
        else:
            self.cancel()
        return "break"

    def scene_controls(self):
        side = tk.Frame(self.scene, width=275, bg=PAPER)
        side.pack(side="right", fill="y", padx=(14, 0))
        view = tk.Frame(self.scene, bg=PAPER)
        view.pack(side="left", fill="both", expand=True)
        row = tk.Frame(view, bg=PAPER)
        row.pack(fill="x", pady=(0, 8))
        self.room = tk.StringVar(self.top, "Lobby")
        room = self.room_choice = ttk.Combobox(row, textvariable=self.room, values=art.ROOMS,
                                                state="readonly", width=11)
        room.pack(side="left")
        room.bind("<<ComboboxSelected>>", self.change_room)
        self.view = tk.StringVar(self.top, "Orbit")
        views = self.views = ttk.Combobox(row, textvariable=self.view, values=("Orbit", *PLANES),
                                          state="readonly", width=8)
        views.pack(side="left", padx=(6, 0))
        views.bind("<<ComboboxSelected>>", lambda e: self.set_view(self.view.get()))
        self.undo = action(row, "Undo", lambda: self.history(self.before, self.after), "Restart.TButton")
        self.redo = action(row, "Redo", lambda: self.history(self.after, self.before), "Restart.TButton")
        for btn in (self.redo, self.undo):
            btn.pack(side="right", padx=(3, 0))
        action(row, "Fit", self.fit, "Restart.TButton").pack(side="right")
        self.focus_button = action(row, "Focus", self.focus_selected, "Restart.TButton")
        self.focus_button.pack(side="right", padx=(0, 3))
        label(view, "0–3 views   ·   Shift snaps   ·   Right-drag to turn and tilt   ·   Wheel zooms", 9,
              fg=NOTE, wraplength=435, justify="left").pack(
            side="bottom", anchor="w", pady=(8, 0))
        self.canvas = tk.Canvas(view, bg=INK, width=350, height=305, takefocus=True,
                                highlightthickness=2, highlightbackground=INK, highlightcolor=TEAL)
        self.canvas.pack(fill="both", expand=True)
        for i, name in enumerate(("Orbit", *PLANES)):
            self.canvas.bind(str(i), lambda e, n=name: self.set_view(n))
        for axis in AXIS_COLORS:
            for key in (axis, axis.upper()):
                self.canvas.bind(f"<KeyPress-{key}>", lambda e, k=axis: self.lock_axis(k))
        self.mode_buttons = {}
        controls = tk.Frame(view, bg=PAPER)
        controls.pack(fill="x", before=self.canvas, pady=(0, 6))
        for name in MODES:
            button = action(controls, name, lambda n=name: self.set_mode(n), "Restart.TButton")
            button.pack(side="left", fill="x", expand=True, padx=(0, 3))
            self.mode_buttons[name] = button
            self.canvas.bind("<"+name[0].lower()+">", lambda e,n=name: self.set_mode(n))
        for event, fn in (("<Configure>", self.draw), ("<Button-1>", self.pick),
                          ("<B1-Motion>", self.move), ("<ButtonRelease-1>", self.finish_drag),
                          ("<Motion>", self.hover), ("<Button-3>", self.orbit_start),
                          ("<ButtonRelease-3>", self.orbit_end),
                          ("<B3-Motion>", self.orbit), ("<MouseWheel>", self.wheel),
                          ("<f>", lambda e: self.focus_selected()),
                          ("<Delete>", lambda e: self.remove()), ("<Control-z>", lambda e:self.undo.invoke()),
                          ("<Control-y>", lambda e:self.redo.invoke())):
            self.canvas.bind(event, fn)
        for key, dx, dz in (("Left", -1, 0), ("Right", 1, 0), ("Down", 0, -1), ("Up", 0, 1)):
            self.canvas.bind("<"+key+">", lambda e,x=dx,z=dz: self.nudge(x,z))

        label(side, "Add an object", 13, bold=True).pack(anchor="w")
        row = tk.Frame(side, bg=PAPER)
        row.pack(fill="x", pady=(6, 4))
        self.shape = tk.StringVar(side, "ring")
        self.pattern = tk.StringVar(side, "burnished_brass")
        for var, values, width in ((self.shape,art.SHAPES,10),(self.pattern,art.xmesh.BMP_PATTERNS,20)):
            ttk.Combobox(row, textvariable=var, values=values, state="readonly", width=width).pack(
                side="left", padx=(0, 4), expand=True, fill="x")
        row = tk.Frame(side, bg=PAPER)
        row.pack(fill="x", pady=(0, 12))
        self.add = action(row, "Add shape", self.new)
        self.add.pack(side="left", fill="x", expand=True)
        action(row, "Import .x…", self.browse_mesh, "Restart.TButton").pack(side="right", padx=(6, 0))
        self.heading = label(side, "Objects", 11, bold=True)
        self.heading.pack(anchor="w")
        self.objects = tk.Listbox(side, exportselection=False, width=25, height=4,
                                  font=(FONT, 10), bg=PAGE, fg=INK, borderwidth=0,
                                  selectbackground=TEAL, selectforeground=PAPER)
        self.objects.pack(fill="x", pady=(4, 6))
        self.objects.bind("<<ListboxSelect>>", self.pick_list)
        self.values = {}
        self.entries = {}
        grid = tk.Frame(side, bg=PAPER)
        grid.pack(fill="x")
        self.field_labels = {}
        for k, text in FIELDS.items():
            self.field_labels[k] = label(grid, text, 10)
            var = self.values[k] = tk.StringVar(side)
            entry = self.entries[k] = ttk.Entry(grid, width=6, textvariable=var, font=(FONT, 10))
            entry.bind("<Return>", lambda e:self.commit())
        for col in (1, 3):
            grid.columnconfigure(col, weight=1)
        self.update = action(grid, "Apply", self.commit)
        self.update.grid(row=2, column=2, columnspan=2, sticky="ew", padx=(0, 5))
        self.reset_axis = action(grid, "Reset", self.reset_axes, "Restart.TButton")
        row = tk.Frame(side, bg=PAPER)
        row.pack(fill="x", pady=(8, 0))
        self.clone = action(row, "Duplicate", self.duplicate, "Restart.TButton")
        self.drop = action(row, "Remove", self.remove, "Restart.TButton")
        for btn in (self.clone, self.drop):
            btn.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.hint = label(side, "", 9, fg=NOTE, wraplength=238, justify="left")
        self.hint.pack(fill="x", pady=(8, 0))
        self.show_fields()
        self.rebuild()

    def show_fields(self):
        fields, _, hint = MODES[self.mode]
        for key in self.entries:
            self.field_labels[key].grid_forget()
            self.entries[key].grid_forget()
        self.reset_axis.grid_forget()
        if self.mode != "Place":
            self.reset_axis.grid(row=2, column=0, columnspan=2, sticky="ew", padx=(0, 5))
        for i, key in enumerate(fields):
            row, col = divmod(i, 2)
            self.field_labels[key].grid(row=row, column=col*2, sticky="w", padx=(0, 5))
            self.entries[key].grid(row=row, column=col*2+1, sticky="ew", padx=(0, 5), pady=2)
        for name, button in self.mode_buttons.items():
            button.configure(style=self.apply.cget("style") if name == self.mode else "Restart.TButton")
        if self.mode == "Place" and self.view.get() in PLANES:
            axis, up = PLANES[self.view.get()]
            hint = f"Drag right for +{FIELDS[axis]}, up for +{FIELDS[up]}. Shift snaps to 0.25. Esc cancels."
        self.hint.configure(text=hint)

    def set_mode(self, name):
        if self.drag or self.orbit_drag or not self.commit():
            return
        self.mode = name
        self.show_fields()
        self.canvas.focus_set()
        self.draw()

    def reset_axes(self):
        if self.selected is None or self.mode == "Place":
            return
        for key in MODES[self.mode][0]:
            self.values[key].set("0" if self.mode == "Rotate" else "1")
        self.commit()

    def snapshot(self):
        # Geometry and texture bytes are immutable while editing transforms.
        return ([copy(item) for item in self.draft.parts], self.room.get(), self.selected,
                deepcopy(self.draft.colors))

    def remember(self, original):
        # Store both selections at edit time. Switching rooms or clicking another
        # object before Undo must not change the room or object restored by Redo.
        self.before.append((original, self.snapshot()))
        del self.before[:-64]
        self.after.clear()
        self.update_history()

    def update_history(self):
        enable(self.undo, bool(self.before))
        enable(self.redo, bool(self.after))
        if hasattr(self, "avatar_undo"):
            enable(self.avatar_undo, bool(self.before))
            enable(self.avatar_redo, bool(self.after))

    def history(self, stack, other):
        if self.drag:
            self.finish_drag(cancel=True)
            return
        if self.commit() and stack:
            pair = stack.pop()
            other.append(pair)
            parts, room, index, colors = pair[0 if stack is self.before else 1]
            self.draft.parts = [copy(item) for item in parts]
            changed = [who for who in colors if colors[who] != self.draft.colors[who]]
            self.draft.colors = deepcopy(colors)
            if len(changed) == 1:
                self.who.set(changed[0])
            self.redraw()
            if room != self.room.get():
                self.reset_camera()
            self.room.set(room)
            self.rebuild(index)
            if changed:
                self.book.select(self.avatar if len(changed)==1 else self.scene)
            else:
                self.book.select(self.scene)
            self.status("Undone." if stack is self.before else "Redone.")

    def change_room(self, event):
        # The combobox has already changed, but any pending edits belong
        # to the previous room and its selection in the undo stack.
        target = self.room.get()
        self.room.set(self.current_room)
        if self.commit():
            self.room.set(target)
            self.reset_camera()
            self.rebuild()

    def rebuild(self, index=None):
        self.current_room = self.room.get()
        self.indices = [i for i,p in enumerate(self.draft.parts) if p.room == self.current_room]
        self.objects.delete(0, "end")
        for i in self.indices:
            self.objects.insert("end", f"  {i+1}.   {self.draft.parts[i].name}")
        count = len(self.indices)
        self.heading.configure(text=f"{self.room.get()}   ·   {count} object{'s' if count != 1 else ''}")
        self.select(index if index in self.indices else self.indices[-1] if self.indices else None)

    def select(self, index):
        self.selected = index
        self.objects.selection_clear(0, "end")
        if index is not None:
            pos = self.indices.index(index)
            self.objects.selection_set(pos)
            self.objects.see(pos)
        for btn in (self.update, self.drop, self.clone, self.focus_button, self.reset_axis, *self.entries.values()):
            enable(btn, index is not None)
        self.sync()

    def sync(self):
        for key, var in self.values.items():
            # Do not truncate imported or typed coordinates on an untouched Apply.
            var.set("" if self.selected is None else
                    str(getattr(self.draft.parts[self.selected], key)).removesuffix(".0"))
        self.draw()

    def pick_list(self, event):
        row = self.objects.curselection()
        if row and self.indices[row[0]] != self.selected:
            if self.commit():
                self.select(self.indices[row[0]])
            else:
                self.objects.selection_clear(0, "end")
                self.objects.selection_set(self.indices.index(self.selected))

    def commit(self):
        self.end_mix()
        self.finish_drag()
        if self.selected is None:
            return True
        item = self.draft.parts[self.selected]
        edited = copy(item)
        numbers = {}
        for key, var in self.values.items():
            try:
                numbers[key] = float(var.get())
            except ValueError:
                self.entries[key].focus_set()
                self.status(f"Enter a number for {FIELDS[key]}. Use a decimal point for fractions.", True)
                return False
        try:
            edited.move(**numbers)
        except ValueError as exc:
            self.status(str(exc), True)
            return False
        if item != edited:
            original = self.snapshot()
            self.draft.parts[self.selected] = edited
            self.remember(original)
            self.status("Object updated. Choose Focus to see it up close.")
            self.sync()
        return True

    def insert(self, item):
        if len(self.draft.parts) >= art.MAX_PARTS:
            self.status(f"The two rooms share a limit of {art.MAX_PARTS} objects.", True)
            return
        original = self.snapshot()
        self.draft.parts.append(item)
        self.rebuild(len(self.draft.parts)-1)
        self.remember(original)
        self.canvas.focus_set()
        self.status(f"Added {item.name}. Drag the object or one of its handles.")

    def new(self):
        if self.commit():
            self.insert(art.Part.preset(self.shape.get(), self.room.get(), self.pattern.get()))

    def browse_mesh(self):
        path = filedialog.askopenfilename(parent=self.top, title="Mesh builder export",
                                          filetypes=[("Mesh builder model", "*.x")])
        if path:
            self.load_mesh(Path(path))

    def load_mesh(self, path):
        if not self.commit():
            return
        try:
            self.insert(art.Part.import_mesh(path, self.room.get()))
        except (ValueError, OSError) as e:
            self.status(str(e), True)

    def duplicate(self):
        if self.selected is not None and self.commit():
            item = copy(self.draft.parts[self.selected])
            item.x += .8 if item.x <= 7.2 else -.8
            self.insert(item)

    def remove(self):
        if self.selected is not None and not self.drag and self.commit():
            original = self.snapshot()
            del self.draft.parts[self.selected]
            self.rebuild()
            self.remember(original)

    def set_view(self, name):
        if self.drag or self.orbit_drag:
            self.view.set(self.drag.view if self.drag else "Orbit")
            return
        self.view.set(name)
        self.reset_camera()
        self.show_fields()
        self.canvas.focus_set()
        self.draw()

    def reset_camera(self):
        self.center = (0, 4.5, 0) if self.view.get() in ("Front", "Side") else (0, 0, 0)
        self.angle, self.zoom = -.38, 1.
        self.elevation = DEFAULT_ELEVATION

    def fit(self):
        self.reset_camera()
        self.status("Room view restored.")
        self.draw()

    def focus_selected(self):
        if self.selected is None or self.drag or not self.commit():
            return
        points = self.draft.parts[self.selected].points()
        self.center = tuple((min(axis)+max(axis))/2 for axis in zip(*points))
        left, top, right, bottom = self.canvas.bbox(f"piece{self.selected}")
        factor = min(self.canvas.winfo_width()/max(1, right-left),
                     self.canvas.winfo_height()/max(1, bottom-top))
        self.zoom = max(.55, min(3.5, self.zoom * factor * .48))
        self.canvas.focus_set()
        self.status("Focused on the selection. Choose Fit to see the room again.")
        self.draw()

    def project(self, x,y,z):
        if self.camera == "Top":
            return self.cx + x*self.unit, self.cy - z*self.unit, -y
        if self.camera == "Front":
            return self.cx + x*self.unit, self.cy - y*self.unit, z
        if self.camera == "Side":
            return self.cx + z*self.unit, self.cy - y*self.unit, -x
        c, s = math.cos(self.angle), math.sin(self.angle)
        depth = z*c + x*s
        rise, lift = math.sin(self.elevation), math.cos(self.elevation)
        return self.cx + (x*c-z*s)*self.unit, self.cy - (rise*depth + lift*y)*self.unit, lift*depth-rise*y

    def orbit_start(self, e):
        if not self.drag and not self.orbit_drag:
            self.camera_before_orbit = self.view.get(), self.center, self.zoom, self.angle, self.elevation
            self.canvas.focus_set()
            if self.view.get() != "Orbit":
                self.set_view("Orbit")
            self.orbit_drag = e.x, e.y, self.angle, self.elevation
            self.canvas.configure(cursor="exchange")

    def orbit(self, e):
        if self.orbit_drag:
            x, y, yaw, pitch = self.orbit_drag
            self.angle = yaw + (e.x-x)*.01
            # Reserve the exact axis views for Top, Front and Side. Keeping
            # both projected directions visible makes lift and plane drags stable.
            self.elevation = max(math.radians(14), min(math.radians(76), pitch + (y-e.y)*.006))
            self.draw()

    def orbit_end(self, e):
        if self.orbit_drag:
            self.orbit_drag = None
            self.draw()
        self.hover(e)

    def wheel(self, e):
        if self.drag:
            return
        self.zoom = max(.55,min(3.5,self.zoom * (1.12 if e.delta>0 else 1/1.12)))
        self.draw()

    def hit(self, e):
        targets = self.canvas.find_overlapping(e.x,e.y,e.x,e.y)
        for t in reversed(targets):
            tags = self.canvas.gettags(t)
            if tags and tags[0].startswith("handle:"):
                return tags[0].split(":")[1], self.selected
            if tags and tags[0].startswith("piece"):
                return "move", int(tags[0][5:])
        return None, None

    def hover(self, e):
        if not self.drag and not self.orbit_drag:
            mode, _ = self.hit(e)
            self.canvas.configure(cursor=HANDLES[mode][1] if mode else "")

    def pick(self, e):
        if self.orbit_drag:
            return
        mode, index = self.hit(e)
        if not self.commit():
            return
        self.canvas.focus_set()
        if index is None:
            return
        self.select(index)
        self.drag = Drag(mode, e.x, e.y, self.snapshot(), self.unit, self.angle, self.view.get(),
                         self.elevation)
        self.canvas.configure(cursor=HANDLES[mode][1])
        self.status("Release to keep this edit or press Escape to cancel.")
        self.draw()

    def move(self, e):
        if not self.drag:
            return
        self.drag.last = (e.x, e.y, e.state & 1)
        item = self.draft.parts[self.selected]
        item.move(**self.drag.transform(*self.drag.last))
        self.sync()

    def lock_axis(self, key):
        drag = self.drag
        if drag and drag.mode == "move" and drag.view == "Orbit":
            drag.axis = "" if drag.axis == key else key
            if drag.last is not None:
                self.draft.parts[self.selected].move(**drag.transform(*drag.last))
            self.sync()
            return "break"

    def finish_drag(self, event=None, *, cancel=False):
        if not self.drag:
            return
        drag, self.drag = self.drag, None
        original = drag.part
        if cancel:
            self.draft.parts[self.selected] = original
            self.status("Drag cancelled.")
        elif self.draft.parts[self.selected] != original:
            self.remember(drag.origin)
            self.status("Object updated. Ctrl+Z undoes the whole drag.")
        else:
            self.status("Drag an object to move it or pull one of its handles.")
        self.canvas.configure(cursor="")
        self.sync()

    def nudge(self,dx,dz):
        if self.selected is None or self.drag or not self.commit():
            return
        item = self.draft.parts[self.selected]
        axis = PLANES.get(self.view.get(), ("x", "z"))[0 if dx else 1]
        old = getattr(item, axis)
        new = round(max(0. if axis == "y" else -8., min(8., old + .1*(dx or dz))), 10)
        if new != old:
            original = self.snapshot()
            item.move(**{axis:new})
            self.remember(original)
            self.sync()

    def selection_overlay(self, w, h):
        c = self.canvas
        item = self.draft.parts[self.selected]
        left, top, right, bottom = c.bbox(f"piece{self.selected}")
        x, y = self.project(item.x, item.y, item.z)[:2]
        floor = self.project(item.x, 0, item.z)[1]
        if item.y and self.camera != "Top":
            c.create_line(x, y, x, floor, fill=GOLD, width=2, dash=(3, 4))
            c.create_oval(x-6, floor-3, x+6, floor+3, fill=INK, outline=GOLD, width=2)
        # A heading marker remains useful for rotationally symmetric meshes.
        if self.camera in ("Orbit", "Top"):
            angle = math.radians(item.turn)
            if self.camera == "Orbit":
                angle -= self.angle
            dx, dy = math.sin(angle), -(math.sin(self.elevation) if self.camera == "Orbit" else 1)*math.cos(angle)
            c.create_line(x, y, x+28*dx, y+28*dy, width=3, fill=INK, arrow="last")
            c.create_line(x, y, x+28*dx, y+28*dy, width=2, fill=GOLD, arrow="last")
        for px, sx in ((left-5, 1), (right+5, -1)):
            for py, sy in ((top-5, 1), (bottom+5, -1)):
                c.create_line(px+8*sx, py, px, py, px, py+8*sy,
                              fill=GOLD, width=2, tags=("selection",))

        # Keep all grips available even on a tiny mesh or at the room edge.
        # During a drag hold them still so the pressed target never jumps away.
        handles = MODES[self.mode][1]
        step = min(92, max(1, (w-20)//len(handles)))
        span = step * len(handles)
        if not self.drag:
            left_edge = max(10, min(w-span-10, round((left+right-span)/2)))
            # Prefer the closest free space, keeping adjacent objects selectable.
            def clamp_y(pos):
                return max(38, min(h-59, pos))
            def obstruction(pos):
                tags = (c.gettags(t) for t in c.find_overlapping(left_edge, pos-3,
                                                                 left_edge+span, pos+32))
                return len({t[0] for t in tags if t and t[0].startswith(("piece", "marker"))})
            candidates = ([38] if self.camera in ("Front", "Side") else
                          [top-47, max(bottom, floor)+14, 38, h-59])
            self.handle_origin = (left_edge, min(map(clamp_y, candidates), key=obstruction))
        start, py = self.handle_origin
        for i, mode in enumerate(handles):
            name, _ = HANDLES[mode]
            px = start + i*step
            active = self.drag and self.drag.mode == mode
            fg = INK if active else PAPER
            tags = (f"handle:{mode}",)
            c.create_rectangle(px, py, px+step-4, py+29, fill=GOLD if active else "#113046",
                               outline=GOLD, width=1, tags=tags)
            a, b = px+14, py+15
            for horizontal in ([True, False] if mode == "move" else [mode not in ("y", "height")]):
                dx, dy = (7, 0) if horizontal else (0, 7)
                c.create_line(a-dx, b-dy, a+dx, b+dy, arrow="both", arrowshape=(4, 4, 2),
                              width=1, fill=INK if active else GOLD, tags=tags)
            c.create_text(px+step//2+8, py+14, text=name, fill=fg,
                          font=(FONT, 9, "bold"), tags=tags)

    def draw(self, *_):
        self.update_history()
        c = self.canvas
        c.delete("all")
        w,h = c.winfo_width(),c.winfo_height()
        self.cx, self.cy = w/2, h*.55
        self.camera = self.view.get()
        elevation = self.camera in ("Front", "Side")
        height_unit = (h-132)/9 if elevation else h/(24 if self.camera == "Top" else 17)
        self.unit = max(1, min(w/25, height_unit)*self.zoom)
        ox, oy, _ = self.project(*self.center)
        self.cx += w/2 - ox
        self.cy += (h/2 + 12 if elevation else h*.55) - oy
        if self.camera in ("Front", "Side"):
            def grid(x, y):
                return self.project(*((x,y,0) if self.camera == "Front" else (0,y,x)))[:2]
            c.create_rectangle(*grid(-9, 0), *grid(9, 9), fill="#1e4157", outline="#74c9cb", width=2)
            for v in range(-8,9):
                c.create_line(*grid(v,0), *grid(v,9), fill="#548697" if v==0 else "#31596e")
            for v in range(1,9):
                c.create_line(*grid(-9,v), *grid(9,v), fill="#31596e")
                c.create_text(*grid(-9.6,v), text=str(v), fill=MINT, font=(FONT,9))
            axis = "X" if self.camera == "Front" else "Z"
            for v in (-8,-4,0,4,8):
                c.create_text(*grid(v,-.55), text=f"{axis} {v}", fill=MINT, font=(FONT,9))
        else:
            here = lambda x,z: self.project(x,0,z)[:2]
            c.create_polygon(*[here(x,z) for x,z in ((-9,-9),(-9,9),(9,9),(9,-9))],
                             fill="#1e4157",outline="#74c9cb",width=2)
            for v in range(-8,9):
                color = "#548697" if v==0 else "#31596e"
                c.create_line(*here(v,-9),*here(v,9),fill=color)
                c.create_line(*here(-9,v),*here(9,v),fill=color)
            for x,z,text in [(0,7,"Portal"),(7,0,"+X"),(0,-7,"−Z")]:
                c.create_text(*here(x,z),text=text,fill=MINT,font=(FONT,9,"bold"))
            for x,z,tag in [(-1.5,3,"A"),(1.5,3,"B"),(0,0,"V")]:
                a,b=here(x,z)
                c.create_oval(a-8,b-8,a+8,b+8,fill="#436c82",outline="#aed4df",tags=("marker"+tag,))
                c.create_text(a,b,text=tag,fill=PAPER,font=(FONT,8,"bold"))
        faces = []
        for i in self.indices:
            piece = self.draft.parts[i]
            points = [self.project(*p) for p in piece.points()]
            for f, face in enumerate(piece.mesh.faces):
                normal = piece.normal(*piece.mesh.normals[piece.mesh.face_normals[f][0]])
                lum = abs(-.38*normal[0]+.77*normal[1]-.42*normal[2])
                rgb = (245,175,73) if i==self.selected else (77,192,182)
                fill = "#%02x%02x%02x" % tuple(min(255,round(k*(.49+.6*lum))) for k in rgb)
                faces.append((sum(points[k][2] for k in face)/len(face),i,fill,
                              [points[k][:2] for k in face]))
        for _,i,fill,poly in sorted(faces,key=lambda row:row[0],reverse=True):
            c.create_polygon(*poly,fill=fill,outline=fill,tags=(f"piece{i}",))
        title = self.room.get()
        if self.selected is not None:
            self.selection_overlay(w, h)
            item = self.draft.parts[self.selected]
            title += f"    /    {self.selected+1}. {item.name[:22]}"
            if self.drag:
                keys = PLANES.get(self.camera, ("x", "z")) if self.drag.mode == "move" else [self.drag.mode]
                if self.drag.axis:
                    key = self.drag.axis
                    keys = (key,)
                    u, v = self.drag.axis_vector()
                    radius = math.hypot(w, h) / math.hypot(u, v)
                    x, y = self.project(item.x, item.y, item.z)[:2]
                    c.create_line(x-u*radius, y-v*radius, x+u*radius, y+v*radius,
                                  dash=(5, 4), width=2, fill=AXIS_COLORS[key])
                title = "     ".join(f"{FIELDS[key]}  {getattr(item,key):.2f}" for key in keys)
                if self.drag.axis:
                    title = f"Locked {self.drag.axis.upper()}     ·     {title}"
                step = {"move": "0.25", "y": "0.25", "turn": "15°", "pitch": "15°",
                        "roll": "15°"}.get(self.drag.mode, "0.1")
                title += f"     ·     Shift snaps to {step}     ·     Esc cancels"
        else:
            title += "    /    Add a shape or import a mesh to begin"
        if self.orbit_drag:
            title = (f"Orbit    /    Turn {math.degrees(self.angle)%360:.0f}°    ·    "
                     f"Tilt {math.degrees(self.elevation):.0f}°    ·    Esc cancels")
        c.create_rectangle(3, 3, w-3, 34, fill=INK, outline="")
        c.create_text(12,18,anchor="w",text=title,fill=GOLD if self.drag else PAPER,
                      font=(FONT,10,"bold"))
        legend = ("Lift above the floor    ·    1 unit per square" if self.camera in ("Front", "Side")
                  else "A  Alice     B  Bob     V  Visitor    ·    Starting positions")
        c.create_text(12,h-10,anchor="sw",text=legend,
                      fill="#b1d1de",font=(FONT,9))

    def avatar_controls(self):
        panel = tk.Frame(self.avatar, bg=PAPER)
        panel.pack(side="right", fill="y", padx=(14,0))
        view = tk.Frame(self.avatar, bg=PAPER)
        view.pack(side="left", fill="both",expand=True)
        self.who = tk.StringVar(self.top, self.lab.active)
        row = tk.Frame(panel,bg=PAPER)
        row.pack(fill="x")
        for player in art.AVATARS:
            tk.Radiobutton(row, text=player, variable=self.who, value=player,
                           command=self.redraw, font=(FONT,11,"bold"),indicatoron=False,
                           relief="flat",bg=PAGE,selectcolor=MINT,fg=INK,bd=0,
                           pady=8).pack(side="left",expand=True,fill="x",padx=2)
        self.swatches={}
        grid=tk.Frame(panel,bg=PAPER)
        grid.pack(fill="x",pady=(12,8))
        grid.columnconfigure(1, weight=1)
        for i,key in enumerate(art.PALETTE):
            label(grid, key.title(), 10).grid(row=i,column=0,sticky="w",padx=(0,24))
            btn=tk.Button(grid, relief="flat",borderwidth=0,font=(FONT,10,"bold"),cursor="hand2",
                          command=lambda k=key:self.recolor(k))
            btn.grid(row=i,column=1,pady=2,sticky="ew")
            self.swatches[key]=btn
        row=tk.Frame(panel,bg=PAPER)
        row.pack(fill="x")
        action(row,"Load .spr…",self.browse_sprite).pack(side="left")
        action(row,"Reset",self.reset,"Restart.TButton").pack(side="right",padx=(6,0))
        row = tk.Frame(panel, bg=PAPER)
        row.pack(fill="x", pady=(6,0))
        self.avatar_undo = action(row, "Undo", lambda: self.history(self.before, self.after), "Restart.TButton")
        self.avatar_redo = action(row, "Redo", lambda: self.history(self.after, self.before), "Restart.TButton")
        for btn in (self.avatar_undo, self.avatar_redo):
            btn.pack(side="left", fill="x", expand=True, padx=2)
        self.update_history()
        action(panel,"Export avatar…",self.export_sprite,"Restart.TButton").pack(fill="x",pady=(6,0))
        label(panel,"Export includes 27 frames, a thumbnail, the .spr and a sheet.",
              9,fg=NOTE,wraplength=222,justify="left").pack(pady=(8,0),anchor="w")
        self.channel_drag = None
        self.syncing_channels = False
        self.channels, self.channel_vars = [], []
        mixer = tk.Frame(view, bg=PAPER)
        mixer.pack(fill="x", pady=(0, 6))
        self.part_choice = ttk.Combobox(mixer, state="readonly", width=8,
                                        values=[k.title() for k in art.PALETTE])
        self.part_choice.current(0)
        self.part_choice.pack(side="left", padx=(0, 6))
        self.part_choice.bind("<<ComboboxSelected>>", self.sync_channels)
        for letter in "RGB":
            label(mixer, letter, 10).pack(side="left", padx=(6, 0))
            channel = tk.IntVar(mixer)
            self.channel_vars.append(channel)
            scale = tk.Scale(mixer, from_=0, to=255, orient="horizontal", variable=channel,
                             length=78, width=12, sliderlength=14, bg=PAPER, bd=0,
                             highlightthickness=1, highlightbackground=PAPER,
                             highlightcolor=TEAL, takefocus=True)
            scale.pack(side="left", fill="x", expand=True)
            self.channels.append(scale)
            channel.trace_add("write", self.mix_color)
            scale.bind("<ButtonPress-1>", self.start_mix)
            scale.bind("<ButtonRelease-1>", self.end_mix)
        self.frame = tk.IntVar(view,1)
        controls=tk.Frame(view,bg=PAPER)
        controls.pack(side="bottom",fill="x",pady=(7,0))
        self.playbutton=action(controls,"Play frames",self.play)
        self.playbutton.pack(side="left")
        self.pose_choice = ttk.Combobox(controls, state="readonly", width=15,
                                        values=[f"{i:02}  {pose}" for i, pose in enumerate(POSES,1)])
        self.pose_choice.pack(side="right", padx=4)
        self.pose_choice.bind("<ButtonPress-1>", lambda e: self.stop())
        self.pose_choice.bind("<<ComboboxSelected>>", lambda e: self.show_pose(self.pose_choice.current()+1))
        frames = tk.Scale(controls, from_=1, to=len(POSES), orient="horizontal", variable=self.frame,
                          showvalue=False, highlightthickness=0, bg=PAPER, bd=0, command=self.redraw)
        frames.pack(side="left", fill="x", expand=True, padx=8)
        frames.bind("<ButtonPress-1>", lambda e: self.stop())
        frames.bind("<KeyPress>", lambda e: self.stop())
        self.portrait = tk.Label(view, bg=INK, bd=0, cursor="crosshair", takefocus=True,
                                 highlightthickness=2, highlightcolor=TEAL, highlightbackground=INK)
        self.portrait.pack(fill="both",expand=True)
        self.portrait.bind("<Configure>", self.redraw)
        self.portrait.bind("<Button-1>", self.pick_part)
        self.portrait.bind("<Left>", lambda e: self.show_pose(self.frame.get()-1))
        self.portrait.bind("<Right>", lambda e: self.show_pose(self.frame.get()+1))
        self.portrait.bind("<Home>", lambda e: self.show_pose(1))
        self.portrait.bind("<End>", lambda e: self.show_pose(len(POSES)))
        self.redraw()

    def show_pose(self, frame):
        self.stop()
        self.frame.set(1 + (frame-1) % len(POSES))
        self.redraw()
        return "break"

    def pick_part(self, event):
        self.stop()
        self.portrait.focus_set()
        size = self.image.width() // 128
        x = (event.x - (self.portrait.winfo_width() - self.image.width())//2) // size
        y = (event.y - (self.portrait.winfo_height() - self.image.height())//2) // size
        if 0 <= x < 128 and 0 <= y < 128:
            part = INK_PARTS.get(pixels(self.frame.get()-1)[128*y+x])
            if part:
                self.part_choice.set(part.title())
                self.sync_channels()
                self.status(f"{part.title()} selected. Adjust RGB above or use the swatch. Left and Right step through poses.")
                return
        self.status("Pick a colored part of the avatar or choose one in the list above.")

    def sync_channels(self, *_):
        color = self.palette()[self.part_choice.get().lower()]
        self.syncing_channels = True
        try:
            for i, channel in enumerate(self.channel_vars):
                value = int(color[1+2*i:3+2*i], 16)
                if channel.get() != value:
                    channel.set(value)
        finally:
            self.syncing_channels = False

    def start_mix(self, event):
        self.end_mix()
        self.channel_drag = self.snapshot(), event.widget

    def end_mix(self, event=None):
        if self.channel_drag is not None:
            original, _ = self.channel_drag
            self.channel_drag = None
            if original[3] != self.draft.colors:
                self.remember(original)

    def mix_color(self, *_):
        if self.syncing_channels:
            return
        key = self.part_choice.get().lower()
        color = "#" + "".join(f"{v.get():02x}" for v in self.channel_vars)
        if self.palette()[key].lower() == color:
            return
        if self.channel_drag is None:
            self.set_palette({**self.palette(), key: color})
        else:
            self.palette()[key] = color
            self.redraw()
            self.status(f"{self.who.get()}  /  {key.title()}  {color.upper()}")

    def palette(self):
        return self.draft.colors[self.who.get()]

    def set_palette(self, palette):
        if palette != self.palette() and self.commit():
            original = self.snapshot()
            self.draft.colors[self.who.get()] = palette.copy()
            self.remember(original)
            self.redraw()
            self.status(f"Updated {self.who.get()}. Undo restores the previous colors.")

    def recolor(self,key):
        color=colorchooser.askcolor(self.palette()[key],parent=self.top,title="Choose "+key)[1]
        if color:
            self.set_palette({**self.palette(), key:color})

    def redraw(self,*_):
        for k,v in self.palette().items():
            r,g,b=self.top.winfo_rgb(v)
            self.swatches[k].configure(text=v.upper(),bg=v,fg=INK if 3*r+6*g+b>320000 else PAPER)
        self.sync_channels()
        if self.pose_choice.current() != self.frame.get()-1:
            self.pose_choice.current(self.frame.get()-1)
        gif = art.spritegen.encode_gif89a(128,128,art.spritegen._build_palette(self.palette()),
                                          [pixels(self.frame.get()-1)])
        size=max(1,min(4,min(self.portrait.winfo_width(),self.portrait.winfo_height())//128))
        self.image=tk.PhotoImage(master=self.top,data=gif,format="gif").zoom(size)
        self.portrait.configure(image=self.image)

    def play(self):
        if self.animation is not None:
            self.stop()
            return
        self.playbutton.configure(text="Pause")
        def next_frame():
            self.frame.set(1+self.frame.get()%len(POSES))
            self.redraw()
            self.animation=self.top.after(160,next_frame)
        next_frame()

    def stop(self):
        if self.animation is not None:
            self.top.after_cancel(self.animation)
            self.animation=None
            if self.playbutton.winfo_exists():
                self.playbutton.configure(text="Play frames")

    def reset(self):
        who=self.who.get()
        self.set_palette(art.DEFAULTS[who])

    def browse_sprite(self):
        path=filedialog.askopenfilename(parent=self.top,title="Avatar maker export",
                                        filetypes=[("Avatar maker sprite","*.spr")])
        if path:
            self.load_sprite(Path(path))

    def load_sprite(self,path):
        try:
            self.set_palette(art.import_sprite(path))
            self.status(f"Loaded {path.name} for {self.who.get()}.")
        except (OSError,ValueError) as exc:
            self.status(str(exc),True)

    def export_sprite(self):
        self.stop()
        path=filedialog.asksaveasfilename(parent=self.top,title="Export a new avatar set",
                                           defaultextension=".spr",initialfile=self.who.get().lower()+".spr",
                                           filetypes=[("Avatar maker sprite","*.spr")])
        if path:
            self.export_to(Path(path))

    def export_to(self,path):
        try:
            files=art.desktop.export_avatar(path.parent,path.stem,self.palette(),True)
            self.status(f"Exported {files[0].name}, both GIFs and the frame sheet.")
        except (OSError,ValueError) as exc:
            self.status(str(exc),True)

def run_standalone(folder, saves, smoke=False):
    """The editor can launch without the historical runtime directory."""
    from types import SimpleNamespace
    from room_ui import styles
    root = tk.Tk()
    if smoke:
        root.withdraw()
    styles(root)
    backend = SimpleNamespace(source=folder / "runtime", saves=saves)
    lab = SimpleNamespace(root=root, design=art.Design(), active="Alice",
                          state={"status":"idle"}, backend=backend)
    editor = lab.designer = Designer(lab, standalone=True)
    if not smoke:
        root.mainloop()
        return
    errors = []
    root.report_callback_exception = lambda typ, exc, trace: errors.append(exc)
    try:
        root.update()
        if hasattr(editor.files, "example_button"):
            editor.files.show()
            editor.files.example_button.invoke()
            root.update()
            if not editor.draft.parts or editor.draft.dumps() != art.Design.loads(
                    editor.files.example.read_bytes()).dumps():
                raise RuntimeError("Example artwork did not open")
            editor.undo.invoke()
            if editor.draft.parts:
                raise RuntimeError("Could not undo example load")
        editor.shape.set("spire")
        editor.add.invoke()
        editor.set_view("Front")
        editor.nudge(0, 1)
        editor.book.select(editor.avatar)
        editor.set_palette({**editor.palette(), "hair":"#ad4725"})
        editor.files.show()
        editor.files.name.insert(0, "Offline")
        editor.files.save_button.invoke()
        root.update()
        expected = editor.draft.dumps()
        editor.drop.invoke()
        editor.reset()
        editor.files.show()
        editor.files.open_button.invoke()
        root.update()
        if errors:
            raise errors[0]
        if (editor.draft.dumps() != expected or len(editor.draft.parts) != 1
                or editor.draft.parts[0].y != .1 or editor.palette()["hair"] != "#ad4725"):
            raise RuntimeError("Standalone design round trip failed")
    finally:
        root.destroy()
