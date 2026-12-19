"""Portable artwork documents. No checkpoints, live servers or player data."""
from __future__ import annotations

import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import filedialog

import artwork
from room_ui import action, label, enable, FONT, INK, PAGE, PAPER, TEAL, NOTE


class Library:
    def __init__(self, saves, writer=None):
        self.folder = Path(saves) / "Designs"
        self.writer = writer

    def path(self, title):
        title = title.strip()
        reserved = (os.path.isreserved(title) if hasattr(os.path, "isreserved")
                    else PureWindowsPath(title).is_reserved())
        if (not re.fullmatch(r"[\w -]{1,60}", title) or
                reserved):
            raise ValueError("Use 1–60 letters, numbers, spaces, underscores or dashes. Avoid device names.")
        return self.folder / (title + ".vwdesign")

    def titles(self):
        if not self.folder.is_dir():
            return []
        result = []
        for p in self.folder.glob("*.vwdesign"):
            try:
                if p == self.path(p.stem) and p.is_file() and not p.is_symlink():
                    result.append(p.stem)
            except ValueError:
                continue
        return sorted(result, key=str.casefold)

    def load(self, title):
        return artwork.Design.loads(artwork.read_file(self.path(title), artwork.MAX_DESIGN))

    def save(self, title, design):
        target = self.path(title)
        if target.exists() or target.is_symlink():
            raise FileExistsError("That name is taken. Choose a new name to preserve the original.")
        expected = design.dumps()
        data = expected.encode("utf8")
        if self.writer is not None:
            result = subprocess.run([self.writer, "--write-design", "-"], input=data,
                                    capture_output=True, timeout=15,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode:
                raise ValueError("The Rust writer rejected this design. No file was saved.")
            data = result.stdout
        # Check that every transformation, palette and texture survives the reader.
        if artwork.Design.loads(data).dumps() != expected:
            raise ValueError("Reopening this copy changed the design. No file was saved.")
        self.folder.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.folder) as temp:
            staged = Path(temp) / "draft"
            with staged.open("xb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            # Another designer may have saved that title since the initial check.
            if os.name == "nt":
                staged.rename(target)  # Windows rename fails if the destination exists.
            else:
                os.link(staged, target)
        return target


class Files:
    def __init__(self, editor, library):
        self.editor, self.library = editor, library
        p = self.panel = tk.Frame(editor.book, bg=PAPER, padx=22, pady=18)
        editor.book.add(p, text="Design files")
        label(p, "Save a new copy", 15, bold=True).pack(anchor="w")
        label(p, "Both rooms, their textures and both avatar palettes. Player positions and chat stay out of this file.",
              10, fg=NOTE, wraplength=700, justify="left").pack(anchor="w", pady=(4, 8))
        row = tk.Frame(p, bg=PAPER)
        row.pack(fill="x")
        self.save_button = action(row, "Save design", self.save)
        self.save_button.pack(side="right", padx=(10, 0))
        self.name = tk.Entry(row, font=(FONT, 11), bg=PAGE, fg=INK, relief="flat")
        self.name.pack(fill="x", expand=True, side="left", ipady=6)
        self.name.bind("<Return>", self.save)
        label(p, "Saved designs", 13, bold=True).pack(anchor="w", pady=(20, 6))
        row = tk.Frame(p, bg=PAPER)
        row.pack(fill="x", side="bottom", pady=(10, 0))
        self.open_button = action(row, "Open selected", self.open)
        self.open_button.pack(side="right")
        action(row, "Refresh", self.refresh, "Restart.TButton").pack(side="right", padx=8)
        self.example = editor.lab.backend.source.parent / "Examples" / "Sunlit arcade.vwdesign"
        if self.example.is_file():
            self.example_button = action(row, "Open example", lambda: self.open_path(self.example),
                                         "Restart.TButton")
            self.example_button.pack(side="left", padx=(0, 8))
        action(row, "Open file…", self.browse, "Restart.TButton").pack(side="left")
        label(p, str(library.folder), 9, fg=NOTE, wraplength=700, justify="left").pack(
            side="bottom", anchor="w", pady=(8, 0))
        row = tk.Frame(p, bg=PAPER)
        row.pack(fill="both", expand=True)
        scroll = tk.Scrollbar(row)
        scroll.pack(side="right", fill="y")
        self.items = tk.Listbox(row, height=4, font=(FONT, 11), bg=PAGE, fg=INK, borderwidth=0,
                                selectbackground=TEAL, exportselection=False, yscrollcommand=scroll.set)
        self.items.pack(side="left", fill="both", expand=True)
        scroll.configure(command=self.items.yview)
        self.items.bind("<Double-Button-1>", self.open)
        self.items.bind("<Return>", self.open)
        self.refresh()

    def refresh(self, selected=None):
        try:
            titles = self.library.titles()
        except OSError as exc:
            self.editor.status(str(exc), True)
            return
        self.items.delete(0, "end")
        for title in titles:
            self.items.insert("end", title)
        enable(self.open_button, bool(titles))
        if titles:
            index = titles.index(selected) if selected in titles else 0
            self.items.selection_set(index)
            self.items.activate(index)
            self.items.see(index)

    def show(self, event=None):
        self.editor.book.select(self.panel)
        self.name.focus_set()
        self.name.selection_range(0, "end")
        return "break"

    def save(self, event=None):
        ed = self.editor
        if not ed.commit():
            ed.book.select(ed.scene)
            return
        try:
            path = self.library.save(self.name.get(), ed.draft)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            ed.status(str(exc), True)
            return
        ed.saved_data = ed.draft.dumps()
        self.refresh(path.stem)
        self.name.delete(0, "end")
        ed.status(f"Saved {path.name}. Choose Room objects to continue editing.")

    def browse(self):
        path = filedialog.askopenfilename(parent=self.editor.top, title="Open artwork in this draft",
                                          filetypes=[("OpenVWorlds design", "*.vwdesign")])
        if path:
            self.open_path(Path(path))

    def open(self, event=None):
        selected = self.items.curselection()
        if selected:
            self.open_path(self.library.path(self.items.get(selected[0])))

    def open_path(self, path):
        ed = self.editor
        if not ed.commit():
            ed.book.select(ed.scene)
            return
        try:
            if path.suffix.lower() != ".vwdesign":
                raise ValueError("Choose an OpenVWorlds .vwdesign file.")
            design = artwork.Design.loads(artwork.read_file(path, artwork.MAX_DESIGN))
        except (OSError, ValueError) as exc:
            ed.status(str(exc), True)
            return
        prior = ed.snapshot()
        ed.draft = design
        ed.saved_data = design.dumps()
        ed.room.set(design.parts[0].room if design.parts else "Lobby")
        ed.reset_camera()
        ed.rebuild(0 if design.parts else None)
        ed.redraw()
        ed.remember(prior)
        ed.book.select(ed.scene)
        ed.canvas.focus_set()
        ed.status(f"Opened {path.stem}. Undo returns to the previous draft.")
