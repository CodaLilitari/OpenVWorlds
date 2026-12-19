"""Local two-player V-Worlds lab. The controller owns the server and both clients."""

from copy import deepcopy
from math import hypot
import time
import tkinter as tk
from tkinter import ttk
import artwork
import design_preview
import ui_clock
from tour import Tour
from live_walk import LiveWalk


PAPER = "#ffffff"
PAGE = "#eaf0f3"
INK = "#142e41"
NOTE = "#516878"
LINE = "#d9e2e7"
TEAL = "#006c68"
MINT = "#80ead2"
FONT = "Segoe UI"
NAMES = ("Alice", "Bob")
COLORS = {"Alice": ("#00696d", "#7ce8d3"), "Bob": ("#90481e", "#ffbe85"),
          "Visitor": ("#644994", "#d7b7ff")}
DESTINATIONS = {"ToGallery": "Gallery", "ToLobby": "Lobby"}
POLL_MS = 200
MAX_TEXT = 400


def label(parent, text="", size=10, *, bold=False, fg=INK, bg=PAPER, **options):
    return tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
                    foreground=fg, background=bg, anchor="w", padx=0, pady=0, **options)


def action(parent, text, command, style="Action.TButton"):
    return ttk.Button(parent, text=text, command=command, style=style, cursor="hand2")


def enable(widget, enabled):
    widget.state(["!disabled" if enabled else "disabled"])


def styles(root):
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    for name, bg, fg, hover in (
        ("Action.TButton", TEAL, PAPER, "#00524f"),
        ("Start.TButton", MINT, INK, "#a7f5df"),
        ("Restart.TButton", "#32506a", PAPER, "#476580"),
    ):
        style.configure(name, background=bg, foreground=fg, borderwidth=0,
                        padding=(14, 7), font=(FONT, 10, "bold"), width=0)
        style.map(name, background=[("disabled", "#dae3e8"), ("active", hover)],
                  foreground=[("disabled", "#657582")])
    style.configure("TEntry", padding=(7, 6), font=(FONT, 10), bordercolor=LINE)
    style.map("TEntry", bordercolor=[("focus", TEAL)])


class Floor:
    """A plan of the sample. Only the reported players and portals are interactive."""

    def __init__(self, parent, send, switch):
        self.canvas = tk.Canvas(parent, width=460, height=350, highlightthickness=2,
                                highlightbackground=INK, highlightcolor=TEAL, bg=INK, takefocus=True)
        self.preview = design_preview.Preview()
        self.switch = switch
        self.send = send
        self.players = []
        self.active = None
        self.door = None
        self.status = "idle"
        self.bounds = (0, 0, 1)
        self.door_rect = None
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<Button-1>", lambda e: self.click(e.x, e.y))
        for key, dx, dz in (("Left", -1, 0), ("Right", 1, 0), ("Down", 0, -1), ("Up", 0, 1)):
            self.canvas.bind("<" + key + ">", lambda _, x=dx, z=dz: self.step(x, z))
        self.canvas.bind("<Return>", lambda _: self.use_door())
        self.canvas.bind("<Home>", lambda _: self.rotate(28))
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _: setattr(self.preview, "drag", None))

    def rotate(self, angle):
        if self.status == "idle":
            self.preview.angle = angle % 360
            self.draw()

    def drag(self, event):
        if self.preview.drag is not None:
            x, angle = self.preview.drag
            self.rotate(angle + (event.x-x)*0.5)

    def show(self, active, players, door, status):
        self.active, self.players, self.door = active, players, door
        self.status = status
        self.canvas.configure(cursor="crosshair" if active else "fleur" if status == "idle" else "arrow")
        self.draw()

    def point(self, x, z):
        cx, cy, unit = self.bounds
        return cx + unit*x, cy - unit*z

    def click(self, x, y):
        if self.status == "idle":
            self.canvas.focus_set()
            self.preview.drag = (x, self.preview.angle)
            return
        if not self.active:
            return
        self.canvas.focus_set()
        if self.door_rect:
            l, t, r, b = self.door_rect
            if l <= x <= r and t <= y <= b:
                self.use_door()
                return
        cx, cy, unit = self.bounds
        east, north = (x-cx)/unit, (cy-y)/unit
        if abs(east) <= 4 and abs(north) <= 3:
            self.send("walk", x=round(east, 2), z=round(north, 2))

    def step(self, dx, dz):
        if self.status == "idle" and dx:
            self.rotate(self.preview.angle + 15*dx)
        if self.active:
            # Compute from the avatar at execution time. The displayed position
            # may be several key presses behind the worker.
            self.send("step", dx=dx, dz=dz)

    def use_door(self):
        if self.status == "idle":
            self.switch()
        elif self.active and self.door:
            self.send("portal", door=self.door)

    def draw(self):
        c = self.canvas
        w, h = c.winfo_width(), c.winfo_height()
        # A withdrawn Tk window has no allocated dimensions during the smoke test.
        if min(w, h) <= 1:
            w, h = int(c["width"]), int(c["height"])
        self.door_rect = None
        if self.status == "idle":
            self.preview.draw(c, w, h)
            return
        c.delete("all")
        unit = max(1., min((w-60)/8, (h-92)/6))
        cx, cy = w/2, h/2 + 10
        self.bounds = cx, cy, unit
        gallery = self.active and self.active["room"] == "Gallery"
        floor, stripe, wall = (("#3b3350", "#413956", "#c1a8ec") if gallery else
                               ("#204259", "#23475e", "#74c9cb"))
        left, top = self.point(-4, 3)
        right, bottom = self.point(4, -3)
        c.create_rectangle(left-5, top-5, right+5, bottom+5, fill="#102536", outline=wall, width=2)
        for row in range(6):
            for col in range(8):
                x, y = left+col*unit, top+row*unit
                c.create_rectangle(x, y, x+unit+1, y+unit+1, outline="",
                                   fill=floor if (row+col) % 2 else stripe)
        for i in range(-3, 4):
            for j in range(-2, 3):
                x, y = self.point(i, j)
                c.create_rectangle(x-1, y-1, x+1, y+1, fill=wall, outline="")
        c.create_text(left, top-21, text="+Z", fill=wall, font=(FONT, 9, "bold"))
        c.create_text(right+16, cy, text="+X", fill=wall, font=(FONT, 9, "bold"))
        if self.door:
            destination = DESTINATIONS.get(self.door, self.door)
            self.door_rect = (cx-72, top-36, cx+72, top+4)
            c.create_rectangle(*self.door_rect, fill=TEAL, outline=MINT, width=2)
            c.create_text(cx, top-16, text="↑  " + destination, fill=PAPER, font=(FONT, 11, "bold"))
        if not self.active:
            prompt = {"idle": "Press Start to bring both players in.",
                      "starting": "Preparing both players…",
                      "error": "Press Start to try a fresh world."}.get(self.status, "Waiting for the players…")
            c.create_rectangle(cx-156, cy-43, cx+156, cy+43, fill=INK, outline=wall)
            c.create_text(cx, cy-14, text="Lobby  ↔  Gallery", fill=PAPER, font=(FONT, 15, "bold"))
            c.create_text(cx, cy+15, text=prompt,
                          fill=MINT, font=(FONT, 10))
            return
        # The sample often spawns both avatars at (0, 0). Offset the badges,
        # leaving a leader to each true position so both remain identifiable.
        here = sorted((p for p in self.players if p["room"] == self.active["room"]),
                      key=lambda p: (p["x"], p["name"]))
        badges = []
        for player in here:
            x, y = self.point(player["x"], player["z"])
            badges.append([min(right-24, max(left+24, x)), min(bottom-30, max(top+23, y))])
        for i, (x, y) in enumerate(badges):
            for dx, dy in ((0, 0), (64, 0), (-64, 0), (0, 56), (0, -56)):
                if (left+23 <= x+dx <= right-23 and top+22 <= y+dy <= bottom-22 and
                        all(hypot(x+dx-bx, y+dy-by) > 54 for bx, by in badges[:i])):
                    badges[i] = [x+dx, y+dy]
                    break
        for player, (bx, by) in zip(here, badges):
            name = player["name"]
            color, accent = COLORS[name]
            x, y = self.point(player["x"], player["z"])
            c.create_line(x, y, bx, by, fill=accent, width=2)
            c.create_oval(x-3, y-3, x+3, y+3, fill=accent, outline="")
            if name == self.active["name"]:
                c.create_oval(bx-20, by-20, bx+20, by+20, outline=PAPER, width=2)
            c.create_oval(bx-16, by-16, bx+16, by+16, fill=color, outline=accent, width=2)
            c.create_text(bx, by, text=name[0], fill=PAPER, font=(FONT, 12, "bold"))
            c.create_rectangle(bx-24, by+21, bx+24, by+40, fill=INK, outline="")
            c.create_text(bx, by+30, text=name, fill=PAPER, font=(FONT, 9, "bold"))


class Lab:
    def __init__(self, root, backend):
        self.root, self.backend = root, backend
        self.walk = LiveWalk(getattr(backend, "source", None))
        self.state = {"status": "idle", "message": "", "players": [], "chat": []}
        self.active = "Alice"
        self.design = artwork.Design()
        self.designer = None
        self.design_selected = None
        self.design_changed = False
        self.started = self.ending = False
        self.close_warned = False
        self.tour = Tour()
        self.tour_note = ""
        self.error = ""
        self.drafts = {name: tk.StringVar(root) for name in NAMES}
        self.profiles = {name: tk.StringVar(root) for name in NAMES}
        self.last_profile = {name: "" for name in NAMES}
        self.last_chat = None
        root.title("OpenVWorlds Lab")
        root.configure(bg=PAGE)
        root.geometry("1000x670")
        root.minsize(840, 592)
        styles(root)
        top = tk.Frame(root, bg=INK, padx=20, pady=12)
        top.pack(fill="x")
        label(top, "OpenVWorlds Lab", 17, bold=True, bg=INK, fg=PAPER).pack(side="left")
        self.start_button = action(top, "Start", self.toggle, "Start.TButton")
        self.start_button.pack(side="right")
        self.restart_button = action(top, "Restart", self.restart, "Restart.TButton")
        self.restart_button.pack(side="right", padx=10)
        self.explorer = tk.BooleanVar(root, value=getattr(backend, "explorer", False))
        self.view_button = action(top, "Open 3D", lambda: self.send("view", explorer=self.explorer.get()),
                                  "Start.TButton")
        if backend.has_viewer:
            self.view_button.pack(side="right")
        self.design_button = action(top, "Design…", self.open_design, "Restart.TButton")
        if backend.has_viewer:
            self.design_button.pack(side="right", padx=(4, 8))
        self.badge = label(top, "", 10, bold=True, bg=INK, fg=MINT)
        self.badge.pack(side="right", padx=12)

        footer = tk.Frame(root, bg=PAGE, padx=18, pady=9)
        footer.pack(side="bottom", fill="x")
        self.saves = ttk.Combobox(footer, state="readonly", width=33,
                                  values=self.sample_names())
        self.saves.current(0)
        self.saves.bind("<<ComboboxSelected>>", self.change_sample)
        self.saves.pack(side="left")
        self.save_copy = action(footer, "Save copy & restart", self.checkpoint)
        self.save_copy.pack(side="right")
        self.note = label(footer, "", 9, bg=PAGE, fg=NOTE, wraplength=365)
        self.note.pack(side="left", padx=12, fill="x", expand=True)
        body = tk.Frame(root, bg=PAGE)
        body.pack(fill="both", expand=True, padx=16, pady=(16, 0))
        body.columnconfigure(0, weight=3, minsize=398)
        body.columnconfigure(1, weight=2, minsize=340)
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=PAPER, padx=14, pady=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        top_map = tk.Frame(left, bg=PAPER)
        top_map.pack(fill="x", pady=(0, 9))
        self.location = label(top_map, "", 16, bold=True)
        self.location.pack(side="left")
        self.floor = Floor(left, self.send, self.switch_preview)
        self.door_button = action(top_map, "Enter portal", self.floor.use_door)
        self.door_button.pack(side="right")
        self.save_tour = action(top_map, "Save tour", self.export_tour, "Restart.TButton")
        self.save_tour.pack(side="right", padx=(0, 6))
        self.hint = label(left, "", 10, fg=NOTE, justify="left", wraplength=380)
        self.hint.pack(side="bottom", anchor="w", fill="x", pady=(4, 0))
        self.coords = label(left, "", 10, bold=True)
        self.coords.pack(side="bottom", anchor="w", pady=(6, 0))
        choices = tk.Frame(left, bg=PAPER)
        if getattr(backend, "has_manager", False) or getattr(backend, "has_explorer", False):
            choices.pack(side="bottom", fill="x", pady=(6, 0))
        def choice(text, variable, **extra):
            return tk.Checkbutton(choices, text=text, variable=variable, bg=PAPER,
                                  fg=TEAL, activebackground=PAPER, disabledforeground=NOTE,
                                  font=(FONT, 10), padx=0, pady=0, cursor="hand2", **extra)
        self.manager_button = None
        if getattr(backend, "has_manager", False):
            self.manager = tk.BooleanVar(root, value=backend.manager)
            self.manager_button = choice("Server Manager", self.manager, command=self.choose_manager)
            self.manager_button.pack(side="left")
        self.explorer_button = None
        if getattr(backend, "has_explorer", False):
            self.explorer_button = choice("3D with Object Explorer", self.explorer)
            self.explorer_button.pack(side="right")
        self.floor.canvas.pack(fill="both", expand=True)
        left.bind("<Configure>", lambda e: self.hint.configure(wraplength=max(200, e.width-30)))

        right = tk.Frame(body, bg=PAGE)
        right.grid(row=0, column=1, sticky="nsew")
        settings = tk.Frame(right, bg=PAPER, padx=14, pady=12)
        settings.pack(fill="x", pady=(0, 12))
        heading = tk.Frame(settings, bg=PAPER)
        heading.pack(fill="x")
        label(heading, "Play as", 12, bold=True).pack(side="left")
        self.live_walk = action(heading, "Live 3D", self.toggle_walk)
        if self.walk.available():
            self.live_walk.pack(side="right")
        choices = tk.Frame(settings, bg=PAPER)
        choices.pack(fill="x", pady=(7, 12))
        self.buttons = {}
        for i, name in enumerate(NAMES):
            choices.columnconfigure(i, weight=1, uniform="person")
            btn = tk.Button(choices, command=lambda n=name: self.select(n), relief="flat",
                            cursor="hand2", anchor="w", font=(FONT, 11, "bold"), takefocus=True,
                            padx=9, pady=7, highlightthickness=1, highlightcolor=TEAL, borderwidth=0)
            btn.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            self.buttons[name] = btn
        self.profile_label = label(settings, "", 10, bold=True)
        self.profile_label.pack(anchor="w")
        row = tk.Frame(settings, bg=PAPER)
        row.pack(fill="x", pady=(5, 0))
        self.save_button = action(row, "Save", self.save_profile)
        self.save_button.pack(side="right", padx=(6, 0))
        self.description = ttk.Entry(row, width=15, font=(FONT, 10))
        self.description.pack(fill="x", expand=True, side="left")
        self.description.bind("<Return>", lambda _: self.save_button.invoke())
        chat = self.chat = tk.Frame(right, bg=PAPER, padx=14, pady=12)
        self.browser = tk.Frame(right, bg=PAPER, padx=14, pady=12)
        header = tk.Frame(self.browser, bg=PAPER)
        header.pack(fill="x")
        self.demo_button = action(header, "Try Gallery", self.try_demo)
        if "Gallery demo" in self.sample_names():
            self.demo_button.pack(side="right", padx=(5, 0))
        self.objects_heading = label(header, "Room objects", 12, bold=True)
        self.objects_heading.pack(side="left")
        self.edit_button = action(self.browser, "Design this room…", self.edit_selected)
        if backend.has_viewer:
            self.edit_button.pack(side="bottom", fill="x", pady=(8, 0))
        self.detail = label(self.browser, "", 10, fg=NOTE, wraplength=286, justify="left")
        self.detail.pack(side="bottom", anchor="w", fill="x")
        self.room_items = tk.Listbox(self.browser, height=2, width=20, relief="flat", highlightthickness=1,
                                     bd=0, activestyle="none", highlightbackground=LINE, highlightcolor=TEAL,
                                     font=(FONT, 11), fg=INK, bg="#f2f6f8", selectbackground=TEAL,
                                     selectforeground=PAPER, exportselection=False)
        self.room_items.bind("<<ListboxSelect>>", self.choose_item)
        self.room_items.bind("<Return>", self.edit_selected)
        self.room_items.bind("<Double-Button-1>", self.edit_selected)
        self.empty = label(self.browser, "", 10, fg=INK, bg="#f2f6f8", justify="left", wraplength=266)
        self.empty.configure(padx=12)
        self.list_key = None
        self.chat_heading = label(chat, "", 12, bold=True)
        self.chat_heading.pack(anchor="w")
        self.speaker = label(chat, "", 9, fg=NOTE)
        self.speaker.pack(anchor="w", pady=(1, 6))
        row = tk.Frame(chat, bg=PAPER)
        row.pack(side="bottom", fill="x", pady=(10, 0))
        self.send_button = action(row, "Send", self.say)
        self.send_button.pack(side="right", padx=(6, 0))
        self.message = ttk.Entry(row, width=15, font=(FONT, 10))
        self.message.pack(fill="x", expand=True, side="left")
        self.message.bind("<Return>", lambda _: self.send_button.invoke())
        self.history = tk.Text(chat, bg="#f2f6f8", fg=INK, wrap="word", width=28, height=4,
                               font=(FONT, 10), relief="flat", padx=10, pady=10, spacing3=5,
                               state="disabled", cursor="arrow")
        scroll = ttk.Scrollbar(chat, command=self.history.yview)
        self.history.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.history.pack(fill="both", expand=True)
        self.history.tag_configure("empty", foreground=NOTE)
        self.history.tag_configure("Visitor", foreground=COLORS["Visitor"][0], font=(FONT, 10, "bold"))
        for name in NAMES:
            self.history.tag_configure(name, foreground=COLORS[name][0], font=(FONT, 10, "bold"))
            self.drafts[name].trace_add("write", self.controls)
            self.profiles[name].trace_add("write", self.controls)
        self.select(self.active)

    def sample_names(self):
        if hasattr(self.backend, "samples"):
            return self.backend.samples()
        return ["New sample", *self.backend.snapshots()]

    def try_demo(self):
        self.saves.set("Gallery demo")
        self.change_sample()

    def show_browser(self, idle):
        if not idle:
            self.browser.pack_forget()
            if not self.chat.winfo_manager():
                self.chat.pack(fill="both", expand=True)
            return
        self.chat.pack_forget()
        if not self.browser.winfo_manager():
            self.browser.pack(fill="both", expand=True)
        room = self.floor.preview.room
        enable(self.demo_button, self.design_selected != "Gallery demo")
        if self.list_key == (id(self.design), room):
            return
        self.list_key = (id(self.design), room)
        self.indices = [i for i, part in enumerate(self.design.parts) if part.room == room]
        self.objects_heading.configure(text=room + " objects")
        self.empty.pack_forget()
        self.room_items.pack_forget()
        self.room_items.delete(0, "end")
        if self.indices:
            for i in self.indices:
                self.room_items.insert("end", f"  {i+1}.   {self.design.parts[i].name}")
            self.room_items.pack(fill="both", expand=True, pady=(10, 8))
            self.room_items.selection_set(0)
            self.edit_button.configure(text="Edit selected object…")
        else:
            self.empty.configure(text="This room has no added objects.\n\nChoose Design to place a shape or import a mesh."
                                 if self.backend.has_viewer else "No added objects in this room.")
            self.empty.pack(fill="both", expand=True, pady=(10, 8))
            self.edit_button.configure(text="Design this room…")
        self.choose_item()

    def choose_item(self, event=None):
        selection = self.room_items.curselection()
        self.object_index = self.indices[selection[0]] if selection else None
        if self.object_index is not None:
            p = self.design.parts[self.object_index]
            self.detail.configure(text=f"X  {p.x:.2f}     Y  {p.y:.2f}     Z  {p.z:.2f}\n"
                                       f"Turn  {p.turn:.1f}°     Tilt  {p.pitch:.1f}°     Roll  {p.roll:.1f}°")
        else:
            self.detail.configure(text="Start to visit with Alice and Bob.")
        self.floor.preview.selected = self.object_index
        if event is not None:
            self.floor.draw()

    def edit_selected(self, event=None):
        if not self.backend.has_viewer or self.designer:
            return
        room, selected = self.floor.preview.room, self.object_index
        self.open_design()
        if self.designer:
            self.designer.room.set(room)
            self.designer.rebuild(selected)

    def switch_preview(self):
        if self.state["status"] == "idle":
            self.floor.preview.switch()
            self.refresh()

    def change_sample(self, _=None):
        selected = self.saves.get() if self.saves.current() > 0 else None
        if selected == self.design_selected:
            return True
        if self.design_changed:
            from tkinter.messagebox import askyesno
            if not askyesno("Change sample?", "Discard the current unsaved design and change sample?",
                            parent=self.root, default="no"):
                self.saves.set(self.design_selected or "New sample")
                return False
        try:
            self.design = self.backend.load_design(selected)
        except (OSError, ValueError) as e:
            self.saves.set(self.design_selected or "New sample")
            self.error = str(e)
            self.refresh()
            return False
        self.list_key = None
        self.floor.preview.set_design(self.design, getattr(self.backend, "preview_model", None))
        self.design_selected = selected
        self.error = ""
        self.design_changed = False
        self.refresh()
        return True

    def open_design(self):
        if self.designer:
            self.designer.top.lift()
            return
        if self.change_sample():
            from design_ui import Designer
            self.designer = Designer(self)

    def use_design(self, draft):
        draft.validate()
        self.design = draft
        self.list_key = None
        self.floor.preview.set_design(draft)
        self.design_changed = True
        if self.state["status"] == "ready":
            self.begin(lambda: self.backend.restart(design=draft))
        else:
            self.refresh()

    def player(self, name=None):
        return next((p for p in self.state["players"] if p["name"] == (name or self.active)), None)

    def select(self, name):
        self.active = name
        self.message.configure(textvariable=self.drafts[name])
        self.description.configure(textvariable=self.profiles[name])
        self.refresh()

    def choose_manager(self):
        self.backend.manager = self.manager.get()

    def controls(self, *_):
        ready = self.state["status"] == "ready" and self.player() is not None
        can_start = not self.started or self.state["status"] == "error"
        self.start_button.configure(text="Stop" if ready else "Start")
        enable(self.start_button, can_start or ready)
        if self.manager_button:
            self.manager_button.configure(state="normal" if can_start else "disabled")
        enable(self.restart_button, self.started and self.state["status"] == "ready")
        enable(self.save_copy, ready)
        enable(self.save_tour, ready and bool(self.tour.steps))
        self.live_walk.configure(text="Close live" if self.walk.process else "Live 3D")
        enable(self.live_walk, ready and bool(self.tour.steps))
        self.saves.configure(state="readonly" if self.state["status"] in ("idle", "error") else "disabled")
        shown = self.backend.view_status in ("Opening 3D…", "3D view open")
        if self.explorer_button:
            self.explorer_button.configure(state="disabled" if shown else "normal")
        self.view_button.configure(text=self.backend.view_status if shown else "Open 3D")
        enable(self.view_button, ready and not shown)
        enable(self.design_button, self.state["status"] != "starting")
        note = "Choose a sample before Start. Closing discards unsaved changes."
        if self.design_selected == "Gallery demo" and not self.design_changed:
            note = "Gallery demo  ·  Save a copy to keep your own version."
        elif self.design.custom():
            count = len(self.design.parts)
            note = f"Custom design  ·  {count} object{'s' if count != 1 else ''}. Save a copy to keep your edits."
        self.note.configure(text=self.tour_note or self.backend.save_note or note)
        enable(self.message, ready)
        enable(self.description, ready)
        enable(self.send_button, ready and self.drafts[self.active].get().strip())
        enable(self.save_button, ready and self.profiles[self.active].get().strip() != self.last_profile[self.active])
        enable(self.door_button, self.state["status"] == "idle" or (ready and self.floor.door))

    def refresh(self):
        status = self.state["status"]
        ready = status == "ready"
        p = self.player() if ready else None
        room = p["room"] if p else "Lobby"
        door = next(iter(p["portals"]), None) if p else None
        connected = self.state["message"] if 0 < len(self.state["message"]) <= 30 else "Connected"
        if getattr(self.backend, "rust_host", False):
            connected = "Local  ·  Rust host"
        self.badge.configure(text={"idle": "Offline", "starting": "Starting…",
                                   "ready": connected, "error": "Stopped"}[status],
                             fg="#ffbca5" if status == "error" else MINT)
        for name in NAMES:
            player = self.player(name) if ready else None
            if player:
                text = player["description"]
                if self.profiles[name].get() == self.last_profile[name]:
                    self.profiles[name].set(text)
                self.last_profile[name] = text
            color, accent = COLORS[name]
            self.buttons[name].configure(text=name + "    " + (player["room"] if player else "—"),
                                         bg=accent if self.active == name else PAGE, fg=color,
                                         activebackground=accent, activeforeground=color,
                                         highlightbackground=accent if self.active == name else PAGE)
        self.location.configure(text=room if p else "Room map")
        self.door_button.configure(text="Enter " + DESTINATIONS.get(door, door) if door else "Enter portal")
        if status == "idle":
            alternate = "Lobby" if self.floor.preview.room == "Gallery" else "Gallery"
            self.location.configure(text="World preview")
            self.door_button.configure(text="Show " + alternate)
        self.show_browser(status == "idle")
        self.floor.show(p, self.state["players"], door, status)
        self.profile_label.configure(text=f"{self.active}’s description")
        self.chat_heading.configure(text=f"{room} chat" if p else "Room chat")
        self.speaker.configure(text=f"Public message from {self.active}" if p else "Public to players in this room")
        self.coords.configure(text=(f'{self.active}    X {p["x"]:.2f}     Z {p["z"]:.2f}' if p else
                              "A fresh two-room world on this computer"))
        tip = ("Click the floor to walk or use the arrow keys. Enter the portal to change rooms."
               if p else "Start connects Alice and Bob. Switch players to explore and talk.")
        if status == "idle":
            self.coords.configure(text="Drag or use ← → to rotate. Enter switches rooms.")
            tip = "Home resets the view. Start connects Alice and Bob."
            if self.design_selected and not self.design_changed and getattr(self.backend, "preview_source", "") == "fallback":
                tip = "Using the desktop preview. Start still opens the selected copy."
        problem = self.backend.view_status if self.backend.view_status not in ("Opening 3D…", "3D view open") else ""
        self.hint.configure(text=self.error or problem or (tip if p else self.state["message"] or tip),
                            fg="#a82b20" if self.error or status == "error" else NOTE)
        lines = [(e["who"], e["text"]) for e in self.state["chat"] if e["room"] == room] if p else []
        if self.last_chat != (room, lines):
            self.last_chat = (room, lines)
            self.history.configure(state="normal")
            self.history.delete("1.0", "end")
            if not lines:
                self.history.insert("end", "Messages from this room will appear here.", "empty")
            for name, text in lines:
                self.history.insert("end", name+"   ", name)
                self.history.insert("end", text+"\n")
            self.history.configure(state="disabled")
            self.history.see("end")
        self.controls()

    def toggle_walk(self):
        if self.walk.process is not None:
            self.walk.close()
            if self.tour_note.startswith("Live 3D follows"):
                self.tour_note = ""
        elif self.state["status"] == "ready" and self.tour.steps:
            try:
                self.walk.open(self.design, self.tour.steps[-1][1], self.state.get("walk_origin"))
                self.tour_note = ("Live 3D follows the map. Press 3 or 4 in Walk, then M to control that player."
                                  if self.walk.can_move else
                                  "Live 3D follows the map. Use the Lab map to move players in this version.")
            except (OSError, ValueError, RuntimeError) as exc:
                self.tour_note = f"Could not start Live 3D. {exc}"
        self.controls()

    def export_tour(self):
        if self.state["status"] != "ready":
            return
        try:
            path = self.tour.save(self.design, self.backend.saves)
        except (ValueError, OSError) as exc:
            self.tour_note = f"Could not save tour. {exc}"
        else:
            self.tour_note = f"Saved to Lab saves → Tours. Open {path.name} in Walk."
        self.controls()

    def begin(self, launch):
        self.walk.close()
        self.close_warned = False
        self.tour = Tour()
        self.tour_note = ""
        self.started = True
        self.error = ""
        self.state = {"status": "starting", "message": "Preparing the local world…", "players": [], "chat": []}
        self.refresh()
        try:
            launch()
        except Exception as exc:
            self.failed(exc)

    def toggle(self):
        if self.state["status"] != "ready":
            self.start()
            return
        from tkinter.messagebox import askyesno
        if askyesno("Stop this session?",
                    "Return to the sample list and discard unsaved changes?\n\n"
                    "Use Save copy & restart first to keep the current world. "
                    "Existing copies will stay in Lab saves.", parent=self.root, default="no"):
            self.end_session()

    def end_session(self):
        self.walk.close()
        # Let the normal poll timer keep the interface responsive during teardown.
        self.backend.stop()
        self.ending = True
        self.state = dict(status="starting", message="Closing the local world…", players=[], chat=[])
        self.refresh()
        self.badge.configure(text="Stopping…")

    def return_to_setup(self):
        self.ending = self.started = False
        self.tour = Tour()
        self.tour_note = ""
        self.error = self.backend.view_status = self.backend.save_note = ""
        self.state = dict(status="idle", message="", players=[], chat=[])
        self.design = artwork.Design()
        self.list_key = None
        self.floor.preview.set_design(self.design)
        self.design_selected = None
        self.design_changed = False
        for name in NAMES:
            self.last_profile[name] = ""
            self.profiles[name].set("")
            self.drafts[name].set("")
        self.select("Alice")
        samples = self.sample_names()
        selected = self.backend.last_saved or self.backend.selected
        self.saves.configure(values=samples)
        self.saves.current(samples.index(selected) if selected in samples else 0)
        self.change_sample()
        self.refresh()

    def start(self):
        if not self.change_sample():
            return
        if self.state["status"] == "error":
            for name in NAMES:
                self.last_profile[name] = ""
                self.profiles[name].set("")
        selected = self.saves.get() if self.saves.current() > 0 else None
        self.begin(lambda: self.backend.start(selected, design=self.design))

    def restart(self):
        self.begin(self.backend.restart)

    def checkpoint(self):
        self.begin(lambda: self.backend.restart(save=True))

    def failed(self, exc):
        self.walk.close()
        self.ending = False
        self.error = str(exc) or type(exc).__name__
        self.state = {"status": "error", "message": self.error, "players": [], "chat": []}
        self.refresh()

    def poll(self):
        if not self.started or self.state["status"] == "error":
            return
        try:
            if self.ending:
                if self.backend.stopped():
                    self.return_to_setup()
                return
            code = self.walk.poll()
            if code is not None:
                if code:
                    self.tour_note = "Live 3D stopped unexpectedly. Check that Walk matches this Lab."
                elif self.tour_note.startswith("Live 3D follows"):
                    self.tour_note = ""
                self.controls()
            state = self.backend.poll()
            if state is not None and self.state != state:
                self.state = deepcopy(state)
                if state["status"] == "ready":
                    self.tour.observe(state["players"])
                    if self.tour.steps:
                        self.walk.observe(self.tour.steps[-1][1])
                else:
                    self.walk.close()
                self.refresh()
            elif self.backend.view_status != getattr(self, "_last_view_status", None):
                self.refresh()
            self._last_view_status = self.backend.view_status
            if self.state["status"] == "ready":
                self.walk.dispatch(self.state["players"], self.backend.send)
        except Exception as exc:
            self.failed(exc)

    def send(self, op, **fields):
        if self.state["status"] != "ready":
            return False
        self.error = ""
        if len(fields.get("text", "")) > MAX_TEXT:
            self.error = f"Use up to {MAX_TEXT} characters. Your draft is still here."
            self.refresh()
            return False
        try:
            self.backend.send(op, self.active, **fields)
            return True
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            self.refresh()
            return False

    def say(self):
        text = self.drafts[self.active].get().strip()
        if text and self.send("say", text=text):
            self.drafts[self.active].set("")
            self.message.focus_set()

    def save_profile(self):
        text = self.profiles[self.active].get().strip()
        if self.send("profile", text=text):
            self.profiles[self.active].set(text)


def _smoke(lab, visit=False, test_design=False, trace=None):
    """Drive the normal controls. Require each result in a fresh worker snapshot."""
    started = time.monotonic()
    deadline = started + (135 if visit else 90)

    def mark(step):
        if trace is not None:
            import faulthandler
            faulthandler.dump_traceback_later(12, repeat=True, file=trace)
            print(f"{time.monotonic() - started:.3f} {step}", file=trace, flush=True)

    errors = []
    lab.root.report_callback_exception = lambda kind, exc, tb: errors.append(exc)

    def tick():
        # Run the same timer-driven event loop as a normal launch. On a
        # private desktop an unbounded update() can stay inside Tk during
        # a cross-process print request until another OS message arrives.
        lab.root.after(POLL_MS, lab.root.quit)
        ui_clock.mainloop(lab.root, POLL_MS)

    def wait(step, check):
        mark("Begin " + step)
        end = min(deadline, time.monotonic() + 45)
        while time.monotonic() < end:
            tick()
            if errors:
                raise RuntimeError(f"Lab callback failed during {step}") from errors[0]
            lab.poll()
            if lab.error or lab.state["status"] == "error":
                raise RuntimeError(f'{step} failed: {lab.error or lab.state["message"]}')
            if lab.state["status"] == "ready" and all(lab.player(n) for n in NAMES) and check():
                mark("Passed " + step)
                return
        raise TimeoutError(f'Lab timed out during {step} ({lab.state["message"]})')

    def press(button):
        if button.instate(["disabled"]):
            raise RuntimeError(f'Unexpected disabled button: {button["text"]}')
        button.invoke()

    def type_text(field, text):
        field.delete(0, "end")
        field.insert(0, text)

    def open_view():
        if not lab.backend.has_viewer:
            raise RuntimeError("This build does not include the native 3D viewer.")
        press(lab.view_button)

        def joined():
            status = lab.backend.view_status
            if status.startswith(("Could not", "3D view timed out")):
                raise RuntimeError(status)
            visitor = lab.player("Visitor")
            return status == "3D view open" and visitor and visitor["room"] == "Lobby"

        wait("3D login and Visitor presence on the map", joined)
        text = "Welcome, Visitor!"
        type_text(lab.message, text)
        press(lab.send_button)
        wait("greeting Visitor", lambda: text in lab.history.get("1.0", "end"))

    if test_design and "Gallery demo" in lab.sample_names():
        press(lab.demo_button)
        tick()
        if lab.backend.session_host and (lab.backend.source / "design-reader").exists():
            if lab.backend.preview_source != "rust":
                raise RuntimeError("Bundled example missed the Rust reader")
        if (lab.floor.preview.room != "Gallery" or not lab.floor.canvas.find_withtag("mesh")
                or lab.started or not lab.room_items.size()):
            raise RuntimeError("Bundled preview did not show the saved object")
        press(lab.edit_button)
        tick()
        if lab.designer.selected != lab.object_index or lab.designer.room.get() != "Gallery":
            raise RuntimeError("Wrong object opened from the preview")
        lab.designer.cancel()
        tick()
        press(lab.start_button)
        wait("starting bundled Gallery", lambda: lab.player("Bob")["room"] == "Gallery")
        lab.end_session()
        while lab.ending:
            tick()
            lab.poll()
            if lab.error or time.monotonic() > deadline:
                raise RuntimeError("Could not close bundled Gallery")
        if lab.saves.get() != "Gallery demo" or lab.backend.snapshots():
            raise RuntimeError("Demo unexpectedly created or changed a save")
        lab.saves.current(0)
        if not lab.change_sample() or lab.floor.canvas.find_withtag("mesh"):
            raise RuntimeError("Could not return to a new sample")
        mark("Passed bundled preview and selected-object editor")
    if test_design:
        press(lab.design_button)
        editor = lab.designer
        tick()
        press(editor.add)
        editor.values["scale"].set("0.52")
        editor.values["x"].set("-1.35")
        editor.values["y"].set("0.42")
        press(editor.update)
        press(editor.mode_buttons["Rotate"])
        editor.values["pitch"].set("18")
        editor.values["roll"].set("-12")
        press(editor.mode_buttons["Stretch"])
        editor.values["width"].set("1.4")
        editor.values["depth"].set("0.8")
        press(editor.update)
        editor.book.select(editor.avatar)
        editor.palette()["cloak"] = "#8d2442"
        editor.who.set("Bob")
        editor.palette()["cloak"] = "#6354a7"
        editor.redraw()
        press(editor.apply)
        if lab.designer or len(lab.design.parts) != 1 or lab.design.parts[0].x != -1.35:
            raise RuntimeError("Design was not applied")
        part = lab.design.parts[0]
        if (part.pitch, part.roll, part.width, part.depth) != (18, 348, 1.4, .8):
            raise RuntimeError("Rotation or stretch was lost")
        original = lab.design.dumps()
    press(lab.start_button)
    wait("starting both players", lambda: all(lab.player(n)["room"] == "Lobby" for n in NAMES))
    live = None
    if test_design and lab.walk.available():
        import ctypes as ct
        from ctypes import wintypes as wt
        press(lab.live_walk)
        live = lab.walk.process
        if live is None:
            raise RuntimeError("Live 3D did not start")
        if (lab.backend.source / "walk-origin").is_file() and not lab.walk.can_move:
            raise RuntimeError("The Live 3D worker did not confirm movement support")

        windows = []

        def following(room, status=""):
            # Only read the caption on the Walk window launched for this test.
            if live.poll() is not None:
                raise RuntimeError("Live 3D closed unexpectedly")
            match = []
            user = ct.WinDLL("user32")

            @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
            def check(hwnd, _):
                owner = wt.DWORD()
                user.GetWindowThreadProcessId(wt.HWND(hwnd), ct.byref(owner))
                if owner.value == live.pid:
                    text = ct.create_unicode_buffer(512)
                    user.GetClassNameW(wt.HWND(hwnd), text, len(text))
                    if text.value == "OpenVWorldsWalk":
                        user.GetWindowTextW(wt.HWND(hwnd), text, len(text))
                        if "Live" in text.value and f"Alice in {room}" in text.value and status in text.value:
                            match.append(text.value)
                            windows[:] = [hwnd]
                return True

            user.EnumWindows(check, 0)
            if match:
                mark(match[0])
                return True
            return False

        wait("Live 3D in Lobby", lambda: following("Lobby", "Following"))

        def walk_key(key):
            # Recheck the process before dispatching only to this test viewer.
            user = ct.WinDLL("user32")
            owner = wt.DWORD()
            handle = wt.HWND(windows[0])
            user.GetWindowThreadProcessId(handle, ct.byref(owner))
            if live.poll() is not None or owner.value != live.pid:
                raise RuntimeError("Lost the Live 3D test window")
            if not user.PostMessageW(handle, 0x0100, key, 1):
                raise RuntimeError("Could not post the Walk key")

        if lab.walk.can_move:
            walk_key(ord("M"))
            wait("Live 3D control", lambda: following("Lobby", "Controlling"))
            before = lab.player("Alice")["x"]
            delta = .5 if before <= 0 else -.5
            walk_key(ord("D" if delta > 0 else "A"))
            wait("Walk step reached Lab", lambda: abs(lab.player("Alice")["x"] - before - delta) < .001
                 and following("Lobby", f"({before + delta:.2f}, "))
            walk_key(0x1b)
            wait("Walk returned to follow", lambda: following("Lobby", "Following"))
    if visit:
        open_view()
    for name, text in (("Alice", "Hello Bob"), ("Bob", "Hello Alice")):
        lab.buttons[name].invoke()
        type_text(lab.message, text)
        press(lab.send_button)
        wait("chat from " + name, lambda: any(
            e["who"] == name and e["room"] == "Lobby" and e["text"] == text for e in lab.state["chat"]
        ) and text in lab.history.get("1.0", "end"))

    lab.buttons["Alice"].invoke()
    x = 1.0 if abs(lab.player()["x"]-1.) > .1 else 2.0
    lab.floor.click(*lab.floor.point(x, 0.0))
    wait("walking on the map", lambda: abs(lab.player()["x"]-x) < .01 and abs(lab.player()["z"]) < .01)
    profile = "Explorer of the gallery"
    type_text(lab.description, profile)
    press(lab.save_button)
    wait("saving the description", lambda: lab.player()["description"] == profile)
    if live is not None:
        wait("Walk caught up with map", lambda: following("Lobby", f"({x:.2f}, 0.00)"))
    if live is not None and lab.walk.can_move:
        walk_key(ord("M"))
        wait("Walk portal armed", lambda: following("Lobby", "Controlling"))
        walk_key(0x0d)
    else:
        press(lab.door_button)
    wait("visiting Gallery", lambda: lab.player()["room"] == "Gallery" and
         lab.player("Bob")["room"] == "Lobby" and lab.floor.door == "ToLobby")

    if test_design and lab.tour.steps:
        press(lab.save_tour)
        files = list((lab.backend.saves / "Tours").glob("*.vwtour"))
        if len(files) != 1 or lab.state["status"] != "ready":
            raise RuntimeError("Tour export failed")
        import json
        tour = json.loads(files[0].read_bytes())
        if (tour["design"] != json.loads(original) or tour["frames"][-1][1][0] != "Gallery"
                or tour["frames"][0][1][0] != "Lobby" or "Hello Bob" in str(tour) or profile in str(tour)):
            raise RuntimeError("Tour content mismatch")
        mark("Passed saving a private artwork and movement tour")
        if live is not None:
            wait("Live 3D in Gallery", lambda: following("Gallery"))

    press(lab.restart_button)
    wait("reopening the saved sample", lambda: lab.player()["description"] == profile and
         lab.player()["room"] == "Gallery" and lab.player("Bob")["room"] == "Lobby")
    if live is not None:
        if lab.walk.process is not None or live.poll() != 0:
            raise RuntimeError("Live 3D did not close cleanly on restart")
        mark("Passed Live 3D closure on restart")
    if visit and lab.backend.view_status:
        raise RuntimeError("A viewer remained active across restart")
    press(lab.door_button)
    wait("returning to Lobby", lambda: lab.player()["room"] == "Lobby" and
         lab.player()["description"] == profile and lab.description.get() == profile)
    if visit:
        open_view()
    lab.floor.click(*lab.floor.point(0., 0.))
    wait("walking to the origin", lambda: abs(lab.player()["x"]) < .01 and
         abs(lab.player()["z"]) < .01)
    # Saving immediately used to lose the last edit in the worker's queue.
    profile = "Saved without waiting"
    type_text(lab.description, profile)
    press(lab.save_button)
    press(lab.save_copy)
    wait("saving a standalone copy", lambda: lab.player()["description"] == profile and
         len(lab.backend.snapshots()) == 1)
    lab.backend.close()
    # A new application instance must reload the copy in a different scratch
    # directory. The active world and its backup are gone before this starts.
    old = lab.backend
    for widget in lab.root.winfo_children():
        widget.destroy()
    lab = Lab(lab.root, type(old)(old.source, old.saves))
    try:
        lab.saves.current(1)
        press(lab.start_button)
        wait("opening a saved copy", lambda: lab.player()["description"] == profile and
             lab.player()["room"] == "Lobby" and abs(lab.player()["x"]) < .01 and
             abs(lab.player()["z"]) < .01 and not lab.state["chat"])
        if test_design:
            press(lab.design_button)
            if lab.designer.draft.dumps() != original:
                raise RuntimeError("Saved design did not reopen intact")
            lab.designer.cancel()
            open_view()
    finally:
        lab.backend.close()


def run(backend, smoke=False, visit=False, test_design=False):
    """Show the local lab, or exercise it without mapping any Tk window."""
    root = tk.Tk()
    root.withdraw()
    lab = None
    try:
        lab = Lab(root, backend)
        if smoke:
            if visit:
                root.deiconify()
            import sys
            if "--smoke-trace" in sys.argv:
                import faulthandler
                import tempfile
                with tempfile.NamedTemporaryFile(mode="w", prefix="OpenVWorlds-trace-",
                                                 suffix=".log", delete=False) as trace:
                    faulthandler.dump_traceback_later(12, repeat=True, file=trace)
                    try:
                        _smoke(lab, visit, test_design, trace)
                    finally:
                        faulthandler.cancel_dump_traceback_later()
            else:
                _smoke(lab, visit, test_design)
            return 0

        def tick():
            lab.poll()
            root.after(50 if lab.walk.process else POLL_MS, tick)

        def close():
            if lab.designer is not None:
                lab.designer.cancel()
                if lab.designer is not None:
                    return
            if backend.saving.is_set():
                root.after(POLL_MS, close)
            elif backend.save_note.startswith("Copy failed") and not lab.close_warned:
                # Allow an explicit second close, still guarding any new draft.
                lab.poll()
                lab.refresh()
                lab.close_warned = True
            else:
                root.quit()

        root.protocol("WM_DELETE_WINDOW", close)
        root.after(POLL_MS, tick)
        root.deiconify()
        ui_clock.mainloop(root, POLL_MS)
        return 0
    finally:
        try:
            if lab is not None:
                lab.walk.close()
            # Windows can already have destroyed the window during a smoke run.
            root.destroy()
        finally:
            backend.close()
