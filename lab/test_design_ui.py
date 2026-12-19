"""Run directly on Windows to exercise Tk events on a new, hidden desktop."""
from pathlib import Path
import ctypes
from ctypes import wintypes
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import uuid


def private_desktop():
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.restype = wintypes.HANDLE
    user.SetThreadDesktop.argtypes = [wintypes.HANDLE]
    name = "LabDesigner-" + uuid.uuid4().hex
    desktop = user.CreateDesktopW(name, None, None, 0, 0x1ff, None)
    if not desktop or not user.SetThreadDesktop(desktop):
        raise ctypes.WinError(ctypes.get_last_error())
    return desktop


@unittest.skipUnless(sys.platform == "win32" and __name__ == "__main__",
                     "Run test_design_ui.py in a dedicated Windows process")
class DesignerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.desktop = private_desktop()
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import design_ui
        import room_ui
        cls.ui = design_ui
        cls.root = design_ui.tk.Tk()
        cls.addClassCleanup(cls.root.destroy)
        room_ui.styles(cls.root)
        cls.root.update()

    def setUp(self):
        self.errors = []
        self.root.report_callback_exception = lambda typ, exc, tb: self.errors.append(exc)
        # No native prompts on the private test desktop. Discard only when
        # the test explicitly answers Yes.
        prompt = patch.object(self.ui.messagebox, "askyesno", return_value=False)
        self.ask = prompt.start()
        self.addCleanup(prompt.stop)
        self.lab = SimpleNamespace(design=self.ui.art.Design(), root=self.root, active="Alice",
                                   state=dict(status="idle"))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.lab.backend = SimpleNamespace(saves=Path(directory.name)/"Lab saves",
                                           source=Path(directory.name)/"runtime")
        self.lab.use_design = lambda draft: setattr(self.lab, "design", draft)
        self.editor = self.lab.designer = self.ui.Designer(self.lab)
        self.canvas = self.editor.canvas
        self.flush()
        self.assertTrue(self.editor.update.instate(["disabled"]))
        self.editor.shape.set("box")
        self.editor.add.invoke()
        self.canvas.focus_force()
        self.flush()

    def tearDown(self):
        if self.lab.designer:
            self.editor.top.destroy()
        self.flush()

    def flush(self):
        self.root.update()
        if self.errors:
            raise self.errors[0]

    def fire(self, sequence, **options):
        self.canvas.event_generate(sequence, **options)
        self.flush()

    @property
    def item(self):
        return self.editor.draft.parts[self.editor.selected]

    def start(self, key):
        x1, y1, x2, y2 = self.canvas.bbox("handle:" + key)
        self.x, self.y = (x1+x2)//2, (y1+y2)//2
        self.fire("<ButtonPress-1>", x=self.x, y=self.y)
        self.assertEqual(self.editor.drag.mode, key)

    def motion(self, dx, dy, snap=False):
        self.fire("<B1-Motion>", x=self.x + dx, y=self.y + dy, state=0x100 | int(snap))

    def drag(self, key, dx, dy, snap=False):
        self.start(key)
        self.motion(dx//2, dy//2, snap)
        self.motion(dx, dy, snap)
        self.fire("<ButtonRelease-1>", x=self.x + dx, y=self.y + dy)
        self.assertIsNone(self.editor.drag)

    def test_avatar_pose_pick_drag_and_export(self):
        d = self.editor
        d.book.select(d.avatar)
        self.flush()
        d.play()
        d.pose_choice.current(10)
        d.pose_choice.event_generate("<<ComboboxSelected>>")
        self.flush()
        self.assertIsNone(d.animation)
        self.assertEqual(d.frame.get(), 11)
        self.assertIn("Cheer", d.pose_choice.get())
        d.part_choice.set("Hair")
        image = self.ui.pixels(10)
        i = image.index(3)
        size = d.image.width() // 128
        x = (d.portrait.winfo_width() - d.image.width())//2 + i%128*size + size//2
        y = (d.portrait.winfo_height() - d.image.height())//2 + i//128*size + size//2
        d.portrait.event_generate("<Button-1>", x=x, y=y)
        self.flush()
        self.assertEqual(d.part_choice.get(), "Cloak")
        old = d.palette().copy()
        bob = d.draft.colors["Bob"].copy()
        count = len(d.before)
        scale = d.channels[0]
        self.assertEqual(scale.get(), int(old["cloak"][1:3],16))
        scale.event_generate("<ButtonPress-1>", x=scale.coords()[0], y=scale.coords()[1])
        for v in (90, 172, 205):
            scale.event_generate("<B1-Motion>", x=scale.coords(v)[0], y=scale.coords(v)[1])
            self.flush()
        scale.event_generate("<ButtonRelease-1>", x=scale.coords()[0], y=scale.coords()[1])
        self.flush()
        self.assertEqual(len(d.before), count+1)
        self.assertEqual(d.palette()["cloak"], f"#{scale.get():02x}" + old["cloak"][3:].lower())
        self.assertNotEqual(old, d.palette())
        self.assertEqual(bob, d.draft.colors["Bob"])
        changed = d.palette().copy()
        d.avatar_undo.invoke()
        self.assertEqual(d.palette(), old)
        d.avatar_redo.invoke()
        self.assertEqual(d.palette(), changed)
        d.channels[2].set(63)
        self.flush()
        self.assertEqual(d.palette()["cloak"][-2:], "3f")
        path = self.lab.backend.saves.parent / "dusk.spr"
        d.export_to(path)
        self.assertEqual(self.ui.art.import_sprite(path), d.palette())

    def test_avatar_tab_rejects_pending_invalid_number(self):
        d = self.editor
        d.values["x"].set("half")
        d.book.select(d.avatar)
        self.flush()
        self.assertEqual(d.book.select(), str(d.scene))
        self.assertEqual(d.values["x"].get(), "half")

    def test_lab_escape_declined_then_apply(self):
        d = self.editor
        d.book.select(d.avatar)
        self.flush()
        d.set_palette({**d.palette(), "hair": "#ff6644"})
        expected = d.draft.dumps()
        d.portrait.focus_force()
        d.portrait.event_generate("<Escape>")
        self.flush()
        self.assertIs(self.lab.designer, d)
        self.ask.assert_called_once()
        self.assertIs(self.ask.call_args.kwargs["parent"], d.top)
        self.assertEqual(self.ask.call_args.kwargs["default"], "no")
        self.assertEqual(d.draft.dumps(), expected)
        self.assertFalse(self.lab.design.custom())
        d.apply.invoke()
        self.flush()
        self.assertIsNone(self.lab.designer)
        self.ask.assert_called_once()
        self.assertEqual(self.lab.design.dumps(), expected)

    def test_lab_close_preserves_invalid_text_until_discard(self):
        d = self.editor
        d.files.library.save("Saved", d.draft)
        d.files.open_path(d.files.library.path("Saved"))
        self.flush()
        d.values["x"].set("half")
        d.apply.invoke()
        self.flush()
        self.ask.assert_not_called()
        self.assertIs(self.lab.designer, d)
        d.top.tk.call(d.top.protocol("WM_DELETE_WINDOW"))
        self.flush()
        self.assertIs(self.lab.designer, d)
        self.ask.assert_called_once()
        self.assertEqual(d.values["x"].get(), "half")
        self.ask.return_value = True
        d.cancel()
        self.flush()
        self.assertEqual(self.ask.call_count, 2)
        self.assertIsNone(self.lab.designer)
        self.assertFalse(self.lab.design.custom())

    def test_lab_saved_draft_closes_without_prompt(self):
        d = self.editor
        d.files.show()
        d.files.name.insert(0, "Saved")
        d.files.save_button.invoke()
        self.flush()
        self.assertEqual(d.files.library.load("Saved").dumps(), d.draft.dumps())
        d.values["x"].set("0.000")
        d.cancel()
        self.flush()
        self.ask.assert_not_called()
        self.assertIsNone(self.lab.designer)
        self.assertFalse(self.lab.design.custom())

    def test_escape_cancels_only_color_drag(self):
        d = self.editor
        d.book.select(d.avatar)
        self.flush()
        scale = d.channels[0]
        scale.focus_force()
        original = d.draft.dumps()
        history = len(d.before)
        scale.event_generate("<ButtonPress-1>", x=scale.coords()[0], y=scale.coords()[1])
        scale.event_generate("<B1-Motion>", x=scale.coords(175)[0], y=scale.coords()[1])
        self.flush()
        self.assertNotEqual(d.draft.dumps(), original)
        scale.event_generate("<Escape>")
        self.flush()
        self.assertIs(self.lab.designer, d)
        self.ask.assert_not_called()
        scale.event_generate("<B1-Motion>", x=scale.coords(230)[0], y=scale.coords()[1])
        scale.event_generate("<ButtonRelease-1>", x=scale.coords()[0], y=scale.coords()[1])
        self.flush()
        self.assertEqual(d.draft.dumps(), original)
        self.assertEqual(scale.get(), int(d.palette()["cloak"][1:3], 16))
        self.assertEqual(len(d.before), history)
        scale.event_generate("<ButtonPress-1>", x=scale.coords()[0], y=scale.coords()[1])
        scale.event_generate("<B1-Motion>", x=scale.coords(175)[0], y=scale.coords()[1])
        scale.event_generate("<ButtonRelease-1>", x=scale.coords()[0], y=scale.coords()[1])
        self.flush()
        self.assertEqual(len(d.before), history+1)
        d.avatar_undo.invoke()
        self.assertEqual(d.draft.dumps(), original)

    def test_lab_parent_close_respects_open_draft(self):
        import room_ui
        # Drive the real top-level close protocol with a private local backend.
        # Use no timer loop, server, viewer or picker.
        self.editor.top.destroy()
        self.flush()
        backend = self.lab.backend
        backend.has_viewer = True
        backend.snapshots = lambda: []
        backend.view_status = backend.save_note = ""
        backend.saving = Mock()
        backend.saving.is_set.return_value = False
        backend.close = Mock()
        Lab = room_ui.Lab

        def create(root, world):
            self.app = Lab(root, world)
            return self.app

        def probe(root, _):
            for timer in root.tk.call("after", "info"):
                root.after_cancel(timer)
            self.app.open_design()
            d = self.app.designer
            d.set_palette({**d.palette(), "cloak": "#881133"})
            with patch.object(root, "quit") as quit_app:
                root.tk.call(root.protocol("WM_DELETE_WINDOW"))
                quit_app.assert_not_called()
                self.ask.assert_called_once()
                self.assertIs(self.app.designer, d)
                self.ask.return_value = True
                backend.saving.is_set.return_value = True
                with patch.object(root, "after") as schedule:
                    root.tk.call(root.protocol("WM_DELETE_WINDOW"))
                self.assertIsNone(self.app.designer)
                quit_app.assert_not_called()
                schedule.assert_called_once()
                backend.saving.is_set.return_value = False
                backend.save_note = "Copy failed"
                schedule.call_args.args[1]()
                quit_app.assert_not_called()
                # A second close may quit after a failed save, but cannot
                # bypass edits made since that warning.
                self.app.open_design()
                self.app.designer.add.invoke()
                self.ask.return_value = False
                root.tk.call(root.protocol("WM_DELETE_WINDOW"))
                quit_app.assert_not_called()
                self.ask.return_value = True
                root.tk.call(root.protocol("WM_DELETE_WINDOW"))
                quit_app.assert_called_once_with()
                self.assertIsNone(self.app.designer)

        with patch.object(room_ui, "Lab", side_effect=create), patch.object(
                room_ui.ui_clock, "mainloop", side_effect=probe):
            room_ui.run(backend)
        backend.close.assert_called_once_with()

    def test_orbit_cancel_restores_flat_view(self):
        d = self.editor
        d.set_view("Front")
        d.focus_selected()
        old = d.center, d.zoom, d.angle, d.elevation
        self.fire("<ButtonPress-3>", x=20,y=30)
        self.fire("<B3-Motion>", x=50,y=80)
        self.assertEqual(d.view.get(), "Orbit")
        self.fire("<Escape>")
        self.fire("<ButtonRelease-3>", x=50,y=80)
        self.assertEqual(d.view.get(), "Front")
        self.assertEqual((d.center, d.zoom, d.angle, d.elevation), old)

    def test_orbit_guides_and_axis_change(self):
        d = self.editor
        initial = d.snapshot()
        self.fire("<ButtonPress-3>", x=125,y=150)
        self.fire("<B3-Motion>", x=210,y=90)
        self.assertGreater(d.elevation, self.ui.DEFAULT_ELEVATION)
        self.fire("<ButtonRelease-3>", x=210,y=90)
        titles = [self.canvas.itemcget(t,"text") for t in self.canvas.find_all()
                  if self.canvas.type(t) == "text"]
        self.assertFalse(any("Esc cancels" in t for t in titles))
        self.assertEqual(d.snapshot(), initial)
        origin = initial[0][d.selected]
        self.start("move")
        self.motion(48,-31,True)
        for axis in "xyz":
            self.fire("<KeyPress-" + axis + ">")
            self.assertEqual(d.drag.axis, axis)
            for key in "xyz":
                if key != axis:
                    self.assertEqual(getattr(self.item,key), getattr(origin,key))
            self.assertEqual(getattr(self.item,axis) % .25, 0)
            self.assertNotEqual(getattr(self.item,axis), getattr(origin,axis))
        self.fire("<KeyPress-z>")
        self.assertEqual(d.drag.axis, "")
        self.motion(0,0)
        self.fire("<ButtonRelease-1>",x=self.x,y=self.y)
        self.assertEqual(d.snapshot(), initial)
        d.fit()
        self.assertEqual(d.elevation, self.ui.DEFAULT_ELEVATION)

    def test_plane_drag_returns_to_origin(self):
        d = self.editor
        for name, (right, up) in self.ui.PLANES.items():
            with self.subTest(view=name):
                d.set_view(name)
                for axis in ("x", "y", "z"):
                    d.values[axis].set("1.23456789")
                d.update.invoke()
                before = d.draft.dumps(), len(d.before)
                self.start("move")
                self.motion(42, -35)
                self.motion(0, -35, True)
                self.assertEqual(getattr(self.item, right), 1.23456789)
                self.assertNotEqual(getattr(self.item, up), 1.23456789)
                self.motion(0, 0)
                self.fire("<ButtonRelease-1>", x=self.x, y=self.y)
                self.assertEqual((d.draft.dumps(), len(d.before)), before)

    def test_avatar_history_preserves_unapplied_room_coordinate(self):
        d = self.editor
        d.values["x"].set("2.625")
        d.book.select(d.avatar)
        self.flush()
        d.set_palette({**d.palette(), "hair": "#006286"})
        d.avatar_undo.invoke()
        self.flush()
        self.assertEqual(self.item.x, 2.625)
        self.assertEqual(d.values["x"].get(), "2.625")
        d.undo.invoke()
        self.assertEqual(self.item.x, 0.)

    def test_remove_undo_preserves_unapplied_size(self):
        d = self.editor
        d.values["scale"].set("2")
        d.drop.invoke()
        d.undo.invoke()
        self.assertEqual(self.item.scale, 2.)

    def test_plane_drags_and_exact_depth(self):
        d = self.editor
        for key, name, right, up, fixed in [("1","Top","x","z","y"),("2","Front","x","y","z"),
                                            ("3","Side","z","y","x")]:
            with self.subTest(view=name):
                self.fire(key)
                self.assertEqual(d.view.get(), name)
                for axis in ("x","y","z"):
                    d.values[axis].set("1.237681234567" if axis == fixed else "1")
                d.update.invoke()
                before = d.draft.dumps()
                self.drag("move", round(d.unit*1.5), round(-2.5*d.unit), True)
                self.assertEqual(getattr(self.item, right), 2.5)
                self.assertEqual(getattr(self.item, up), 3.5)
                self.assertEqual(getattr(self.item, fixed), 1.237681234567)
                after = d.draft.dumps()
                d.undo.invoke()
                self.assertEqual(d.draft.dumps(), before)
                d.redo.invoke()
                self.assertEqual(d.draft.dumps(), after)
                self.fire("<Left>")
                self.fire("<Up>")
                self.assertEqual(getattr(self.item,right), 2.4)
                self.assertEqual(getattr(self.item,up), 3.6)
                self.assertEqual(getattr(self.item,fixed), 1.237681234567)
        self.fire("<ButtonPress-3>", x=100, y=150)
        self.fire("<B3-Motion>", x=110, y=150)
        self.fire("<ButtonRelease-3>", x=110, y=150)
        self.assertEqual(d.camera, "Orbit")

    def test_depth_view_item_press_and_cancel(self):
        d = self.editor
        d.views.current(2)
        d.views.event_generate("<<ComboboxSelected>>")
        self.flush()
        self.assertEqual(d.camera, "Front")
        d.values["y"].set("2.3")
        d.update.invoke()
        original = d.draft.dumps()
        x, y, _ = d.project(self.item.x, 2.6, self.item.z)
        self.fire("<ButtonPress-1>", x=round(x), y=round(y))
        self.assertEqual(d.drag.mode, "move")
        self.fire("<B1-Motion>", x=round(x + d.unit), y=round(y-2*d.unit))
        self.assertAlmostEqual(self.item.y, 4.3, delta=.1)
        self.assertEqual(self.item.z, 5)
        self.fire("1")
        self.assertEqual(d.camera, "Front")
        self.fire("<Escape>")
        self.fire("<ButtonRelease-1>", x=0, y=0)
        self.assertEqual(d.draft.dumps(), original)

    def test_file_round_trip_restores_both_rooms_and_avatar_history(self):
        d = self.editor
        d.values["pitch"].set("35")
        d.room.set("Gallery")
        d.change_room(None)
        d.add.invoke()
        d.book.select(d.avatar)
        d.set_palette({**d.palette(), "hair":"#0f4775"})
        d.avatar_undo.invoke()
        self.assertNotEqual(d.palette()["hair"], "#0f4775")
        d.avatar_redo.invoke()
        original = d.draft.dumps()
        d.files.show()
        d.files.name.insert(0, "Two rooms")
        d.files.save_button.invoke()
        self.flush()
        path = d.files.library.path("Two rooms")
        contents = path.read_bytes()
        d.drop.invoke()
        d.reset()
        changed = d.draft.dumps()
        d.files.name.insert(0, "Two rooms")
        d.files.save_button.invoke()
        self.assertIn("taken", d.message.cget("text"))
        self.assertEqual(path.read_bytes(), contents)
        d.files.open_button.invoke()
        self.flush()
        self.assertEqual(d.draft.dumps(), original)
        self.assertEqual((d.room.get(), d.selected), ("Lobby", 0))
        d.undo.invoke()
        self.assertEqual(d.draft.dumps(), changed)
        self.assertEqual(d.room.get(), "Gallery")
        d.redo.invoke()
        self.assertEqual(d.draft.dumps(), original)
        self.assertEqual(path.read_bytes(), contents)
        self.assertFalse(self.lab.design.parts)

    def test_bad_file_and_pending_input(self):
        d = self.editor
        lib = d.files.library
        lib.folder.mkdir(parents=True)
        lib.path("Broken").write_bytes(b"{}")
        d.files.refresh()
        original = d.draft.dumps()
        d.files.open_button.invoke()
        self.assertEqual(original, d.draft.dumps())
        d.values["y"].set("12")
        d.files.name.insert(0, "Invalid")
        d.files.save_button.invoke()
        self.assertEqual(lib.titles(), ["Broken"])
        self.assertEqual(d.values["y"].get(), "12")
        self.assertEqual(d.book.select(), str(d.scene))

    def test_gestures_and_exact_history(self):
        d = self.editor
        d.values["x"].set("1.2345678901")
        d.update.invoke()
        states = [d.draft.dumps()]
        for mode, dx, dy in (("y", 0, -24), ("turn", -41, 0), ("scale", 37, 0)):
            count = len(d.before)
            self.drag(mode, dx, dy)
            self.assertEqual(len(d.before), count + 1)
            self.assertEqual(float(d.values[mode].get()), getattr(self.item, mode))
            states.append(d.draft.dumps())
        self.assertGreater(self.item.y, 0)
        self.assertEqual((self.item.turn, self.item.scale), (319, 1.37))
        self.assertEqual(self.item.x, 1.2345678901)
        for expected in reversed(states[:-1]):
            self.fire("<Control-z>")
            self.assertEqual(d.draft.dumps(), expected)
        for expected in states[1:]:
            self.fire("<Control-y>")
            self.assertEqual(d.draft.dumps(), expected)
        d.apply.invoke()
        self.assertEqual(self.lab.design.dumps(), states[-1])
        self.assertEqual(self.ui.art.Design.loads(states[-1]).dumps(), states[-1])

    def test_no_op_cancel_and_redo(self):
        d = self.editor
        original = d.draft.dumps()
        self.drag("turn", 29, 0)
        d.undo.invoke()
        self.assertEqual(d.draft.dumps(), original)
        self.drag("y", 0, 20)  # Already resting on the floor.
        self.start("scale")
        self.motion(50, 0)
        self.motion(0, 0)
        self.fire("<ButtonRelease-1>", x=self.x, y=self.y)
        self.start("move")
        self.motion(20, 30)
        self.fire("<Escape>")
        self.fire("<ButtonRelease-1>", x=self.x+20, y=self.y+30)
        self.assertEqual(d.draft.dumps(), original)
        self.assertEqual((len(d.before), len(d.after)), (1, 1))
        d.redo.invoke()
        self.assertEqual(self.item.turn, 29)
        d.undo.invoke()
        self.drag("turn", 45, 0)
        self.assertFalse(d.after)
        self.ask.assert_not_called()
        self.ask.return_value = True
        d.cancel()
        self.ask.assert_called_once()
        self.assertFalse(self.lab.design.parts)

    def test_snap_limits_and_nudges(self):
        self.drag("y", 0, -27, snap=True)
        self.assertEqual(self.item.y * 4 % 1, 0)
        self.drag("scale", 36, 0, snap=True)
        self.assertEqual(self.item.scale, 1.4)
        self.drag("turn", -22, 0, snap=True)
        self.assertEqual(self.item.turn, 345)
        self.drag("move", 38, 21, snap=True)
        self.assertEqual((self.item.x * 4 % 1, self.item.z * 4 % 1), (0, 0))
        self.drag("scale", -999, 0)
        self.assertEqual(self.item.scale, .05)
        self.drag("scale", 999, 0)
        self.assertEqual(self.item.scale, 5)
        self.drag("y", 0, -999)
        self.assertEqual(self.item.y, 8)
        self.drag("move", 9999, 0)
        self.assertEqual((self.item.x, self.item.z), (8, 8))
        n = len(self.editor.before)
        self.fire("<Right>")
        self.assertEqual(len(self.editor.before), n)
        self.fire("<Left>")
        self.assertEqual(self.item.x, 7.9)

    def test_list_and_room_selection_with_pending_input(self):
        d = self.editor
        d.add.invoke()
        d.values["x"].set("2.75")
        d.objects.selection_clear(0, "end")
        d.objects.selection_set(0)
        d.objects.event_generate("<<ListboxSelect>>")
        self.flush()
        self.assertEqual(d.selected, 0)
        self.assertEqual(d.draft.parts[1].x, 2.75)
        self.assertEqual(len(self.canvas.find_withtag("selection")), 4)
        d.values["y"].set("-1")
        d.room_choice.current(1)
        d.room_choice.event_generate("<<ComboboxSelected>>")
        self.flush()
        self.assertEqual(d.room.get(), "Lobby")
        self.assertEqual(d.values["y"].get(), "-1")
        d.values["y"].set("1.7")
        d.room_choice.current(1)
        d.room_choice.event_generate("<<ComboboxSelected>>")
        self.flush()
        self.assertEqual(d.room.get(), "Gallery")
        self.assertIsNone(d.selected)
        self.assertFalse(self.canvas.find_withtag("selection"))
        d.undo.invoke()
        self.assertEqual((d.room.get(), d.selected, self.item.y), ("Lobby", 0, 0))
        d.redo.invoke()
        self.assertEqual((d.room.get(), d.selected, self.item.y), ("Lobby", 0, 1.7))

    def test_history_restores_edited_selection_and_room(self):
        d = self.editor
        d.clone.invoke()
        self.drag("turn", 67, 0)
        d.select(0)
        d.room_choice.current(1)
        d.room_choice.event_generate("<<ComboboxSelected>>")
        d.add.invoke()
        self.assertEqual((d.room.get(), d.selected), ("Gallery", 2))
        d.drop.invoke()
        self.assertIsNone(d.selected)
        d.undo.invoke()
        self.assertEqual((d.room.get(), d.selected), ("Gallery", 2))
        d.undo.invoke()
        self.assertIsNone(d.selected)
        d.undo.invoke()
        self.assertEqual((d.room.get(), d.selected, self.item.turn), ("Lobby", 1, 0))
        d.redo.invoke()
        self.assertEqual((d.room.get(), d.selected, self.item.turn), ("Lobby", 1, 67))
        d.redo.invoke()
        self.assertEqual((d.room.get(), d.selected), ("Gallery", 2))
        d.redo.invoke()
        self.assertIsNone(d.selected)

    def test_focus_and_fit_do_not_edit(self):
        d = self.editor
        d.values["x"].set("7.9")
        d.values["y"].set("5.7")
        d.update.invoke()
        initial = d.draft.dumps(), len(d.before)
        self.fire("<f>")
        self.assertGreater(d.zoom, 1)
        x1, y1, x2, y2 = self.canvas.bbox("piece0")
        self.assertAlmostEqual((x1+x2)/2, self.canvas.winfo_width()/2, delta=2)
        self.assertAlmostEqual((y1+y2)/2, self.canvas.winfo_height()*.55, delta=2)
        d.fit()
        self.assertEqual((d.center, d.zoom), ((0, 0, 0), 1.))
        self.assertEqual((d.draft.dumps(), len(d.before)), initial)

    def test_invalid_numbers_cannot_replace_design(self):
        d = self.editor
        original = d.draft.dumps()
        for key, value in (("scale", ""), ("y", "nan"), ("turn", "inf"), ("x", "9")):
            with self.subTest(key=key):
                d.values[key].set(value)
                d.apply.invoke()
                self.assertIs(self.lab.designer, d)
                self.assertEqual(d.draft.dumps(), original)
                self.assertEqual(len(d.before), 1)
                self.assertFalse(self.lab.design.parts)
                d.sync()

    def test_mesh_drag_after_orbit_and_zoom(self):
        d = self.editor
        self.fire("<ButtonPress-3>", x=100, y=100)
        self.fire("<B3-Motion>", x=190, y=100)
        self.fire("<ButtonRelease-3>", x=190, y=100)
        self.fire("<MouseWheel>", delta=120)
        self.assertAlmostEqual(d.angle, .52)
        self.assertGreater(d.zoom, 1)
        x, y, _ = d.project(self.item.x, .35, self.item.z)
        self.fire("<ButtonPress-1>", x=round(x), y=round(y))
        self.assertEqual(d.drag.mode, "move")
        u, v, _ = d.project(-2, .35, 3)
        self.fire("<B1-Motion>", x=round(u), y=round(v))
        self.fire("<ButtonRelease-1>", x=round(u), y=round(v))
        self.assertAlmostEqual(self.item.x, -2, delta=.09)
        self.assertAlmostEqual(self.item.z, 3, delta=.09)
        d.undo.invoke()
        self.assertEqual((self.item.x, self.item.z), (0, 5))

    def test_tiny_spire_after_second_object_added(self):
        d = self.editor
        d.values["x"].set("-1.7")
        d.update.invoke()
        d.shape.set("spire")
        d.add.invoke()
        self.flush()
        item = self.item
        for face in reversed(self.canvas.find_withtag("piece1")):
            coords = self.canvas.coords(face)
            x, y = [int(sum(coords[k::2])/(len(coords)//2)) for k in (0, 1)]
            if self.canvas.find_overlapping(x, y, x, y)[-1] == face:
                break
        else:
            self.fail("No visible draggable surface on the spire")
        a, b, _ = d.project(0, 0, 5)
        u, v, _ = d.project(1.1, 0, 4.5)
        self.fire("<ButtonPress-1>", x=x, y=y)
        self.fire("<B1-Motion>", x=int(x+u-a), y=int(y+v-b))
        self.fire("<ButtonRelease-1>", x=int(x+u-a), y=int(y+v-b))
        self.assertAlmostEqual(item.x, 1.1, delta=.1)
        self.assertAlmostEqual(item.z, 4.5, delta=.1)
        d.undo.invoke()
        self.assertEqual((self.item.x, self.item.z), (0, 5))
        d.redo.invoke()
        self.assertEqual((self.item.x, self.item.z), (item.x, item.z))

    def test_edit_rotation_and_stretch(self):
        d = self.editor
        original = d.draft.dumps()
        self.fire("<r>")
        self.drag("pitch", 32, 0, snap=True)
        self.drag("roll", -16, 0)
        self.assertEqual((self.item.pitch, self.item.roll), (30, 344))
        rotated = d.draft.dumps()
        self.start("pitch")
        self.motion(85, 0)
        self.fire("<Escape>")
        self.assertEqual(d.draft.dumps(), rotated)
        self.fire("<s>")
        self.drag("width", 37, 0, snap=True)
        self.drag("height", 0, -57)
        self.drag("depth", -200, 0)
        self.assertEqual((self.item.width, self.item.height, self.item.depth), (1.4, 1.57, .1))
        stretched = d.draft.dumps()
        d.values["width"].set("4.1")
        d.mode_buttons["Place"].invoke()
        self.assertEqual(d.mode, "Stretch")
        self.assertEqual(d.draft.dumps(), stretched)
        d.reset_axis.invoke()
        self.assertEqual(d.draft.dumps(), rotated)
        d.mode_buttons["Rotate"].invoke()
        d.reset_axis.invoke()
        self.assertEqual(d.draft.dumps(), original)
        d.undo.invoke()
        d.undo.invoke()
        self.assertEqual(d.draft.dumps(), stretched)
        d.apply.invoke()
        self.assertEqual(self.ui.art.Design.loads(self.lab.design.dumps()).dumps(), stretched)

    def test_minimum_size_and_offscreen_selection(self):
        d = self.editor
        d.top.geometry("810x560")
        d.zoom = 3.5
        d.values["z"].set("8")
        d.values["y"].set("8")
        d.update.invoke()
        self.flush()
        tested = set()
        for name, (fields, handles, _) in self.ui.MODES.items():
            d.mode_buttons[name].invoke()
            self.flush()
            self.assertEqual(name, d.mode)
            for field in fields:
                self.assertTrue(d.entries[field].winfo_ismapped())
            for key in handles:
                tested.add(key)
                x1, y1, x2, y2 = self.canvas.bbox("handle:" + key)
                self.assertGreaterEqual(min(x1, y1), 0)
                self.assertLessEqual(x2, self.canvas.winfo_width())
                self.assertLessEqual(y2, self.canvas.winfo_height())
                self.assertGreaterEqual(y2-y1, 28)
        self.assertEqual(tested, set(self.ui.HANDLES))
        self.fire("<p>")
        self.drag("y", 0, 999)
        self.assertEqual(self.item.y, 0)


if __name__ == "__main__":
    unittest.main()
