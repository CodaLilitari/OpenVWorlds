"""Offline round trips for desktop exports, Lab artwork and checkpoint copies."""
from pathlib import Path
import json
import runpy
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import artwork as art
import design_files
from vworlds_agent import desktop

lab = runpy.run_path(str(Path(__file__).with_name("lab.pyw")))
Controller = lab["LocalWorld"]


class ArtworkTests(unittest.TestCase):
    def test_library_no_overwrite_on_race(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = design_files.Library(Path(tmp))
            target = lib.path("Sunlit arcade")
            def competitor(fd):
                target.write_bytes(b"original")
            with patch("design_files.os.fsync", side_effect=competitor):
                with self.assertRaises(FileExistsError):
                    lib.save("Sunlit arcade", art.Design())
            self.assertEqual(target.read_bytes(), b"original")
            self.assertEqual(list(lib.folder.iterdir()), [target])

    def test_library_errors_preserve_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = design_files.Library(Path(tmp))
            design = art.Design()
            original = lib.save("Île 1", design)
            saved = original.read_bytes()
            for name in ("", "..", "../go", "A/b", "A:B", "aux", "LPT1", "X"*61):
                with self.assertRaises(ValueError):
                    lib.save(name, design)
            with patch("design_files.os.fsync", side_effect=OSError("Disk full")):
                with self.assertRaises(OSError):
                    lib.save("Incomplete", design)
            design.parts.append(art.Part.preset("box", "Lobby", "burnished_brass"))
            lib.writer = Path(tmp) / "test-writer"
            with patch("design_files.subprocess.run", return_value=Mock(returncode=0,stdout=saved)):
                with self.assertRaisesRegex(ValueError, "changed"):
                    lib.save("Changed", design)
            with patch("design_files.subprocess.run", return_value=Mock(returncode=1,stdout=b"")):
                with self.assertRaisesRegex(ValueError, "rejected"):
                    lib.save("Rejected", design)
            self.assertEqual(lib.titles(), ["Île 1"])
            self.assertEqual(lib.load("Île 1").dumps(), art.Design().dumps())
            self.assertEqual(original.read_bytes(), saved)
            self.assertEqual(list(lib.folder.iterdir()), [original])

    def test_bundled_demo_and_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            runtime = folder / "runtime"
            runtime.mkdir()
            (folder / "Examples").mkdir()
            demo = folder / "Examples/Gallery.vwlab"
            shape = art.Part.preset("spire", "Gallery", "observatory_marble")
            shape.move(turn=15, pitch=-15, roll=30, width=2, x=1)
            design = art.Design(parts=[shape])
            with ZipFile(demo, "x") as z:
                z.writestr("design.json", design.dumps())
                z.writestr("world.vwc", b"test payload")
            before = demo.read_bytes()
            host = Controller(runtime)
            self.assertEqual(host.samples(), ["New sample", "Gallery demo"])
            self.assertEqual(host.snapshots(), [])
            self.assertEqual(host.load_design("Gallery demo").dumps(), design.dumps())
            host.has_viewer = True
            with patch.object(threading.Thread, "start") as start:
                host.start("Gallery demo", design)
                start.assert_called_once()
                self.assertEqual(host.selected, "Gallery demo")
            self.assertEqual(host.preview_source, "python")
            self.assertEqual(host.preview_model["parts"][0]["points"], shape.points())
            # A failed preview must leave a Python-readable design available.
            host.session_host = True
            (runtime / "design-reader").touch()
            with patch("design_preview.subprocess.run", side_effect=OSError):
                self.assertEqual(host.load_design("Gallery demo").dumps(), design.dumps())
            self.assertEqual(host.preview_source, "fallback")
            out = folder / "restored.vwc"
            host.restore("Gallery demo", out)
            self.assertEqual(out.read_bytes(), b"test payload")
            host.design = design
            host.save_copy(out)
            self.assertEqual(len(host.snapshots()), 1)
            self.assertEqual(demo.read_bytes(), before)
            self.assertFalse(host.load_design(None).custom())
            self.assertIsNone(host.preview_model)

    def test_session_requires_both_logins(self):
        import session_pipe
        pipe = session_pipe.SessionPipe.__new__(session_pipe.SessionPipe)
        pipe.replies = session_pipe.Replies(lambda _: None)
        pipe.check = Mock()
        pipe.replies.receive(b"OVW/2 READY 7010\n")
        stop = threading.Event()
        with patch.object(session_pipe.time, "monotonic", side_effect=[0, 30]):
            with self.assertRaisesRegex(TimeoutError, "both players"):
                pipe.start(stop)
        stop.set()
        self.assertIsNone(pipe.start(stop))

    def test_local_axes_round_trip_and_normals(self):
        from math import hypot
        part = art.Part.preset("spire", "Gallery", "stained_rose")
        other = art.Part.preset("ring", "Lobby", "stained_rose")
        design = art.Design(parts=[part, other])
        plain = design.dumps()
        self.assertEqual(json.loads(plain)["version"], 1)
        self.assertEqual(art.Design.loads(plain).dumps(), plain)
        part.move(pitch=390, roll=-15, turn=55, y=.75, width=2.5, height=.5, depth=3)
        self.assertEqual((part.pitch, part.roll), (30,345))
        self.assertAlmostEqual(min(y for _, y, _ in part.points()), .75)
        normal = part.normal(1, 2, -1)
        tangent = part.rotate(2*part.width, part.height, 4*part.depth)
        self.assertAlmostEqual(hypot(*normal), 1)
        self.assertAlmostEqual(sum(a*b for a,b in zip(normal, tangent)), 0)
        # Text .x coordinates are written to six decimal places.
        for actual, expected in zip(art.Part.read(part.record()).points(), part.points(), strict=True):
            for a,b in zip(actual, expected):
                self.assertAlmostEqual(a, b, delta=2e-6)
        data = design.dumps()
        doc = json.loads(data)
        self.assertEqual(doc["version"], 2)
        self.assertEqual(art.Design.loads(data).dumps(), data)
        for key, value in (("roll", "inf"), ("pitch", "nan"), ("width", 0), ("depth", 4.01), ("height", .09)):
            with self.assertRaises(ValueError):
                part.move(x=3, **{key:value})
            self.assertEqual(design.dumps(), data)
        del doc["parts"][1]["pitch"]
        with self.assertRaises(ValueError):
            art.Design.loads(json.dumps(doc))
        doc["version"] = 1
        with self.assertRaises(ValueError):
            art.Design.loads(json.dumps(doc))

    def test_local_controls_require_complete_runtime_and_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flags = ["lab.pyw", "--server-manager", "--explorer"]
            with patch.object(sys, "argv", flags):
                empty = Controller(root)
                self.assertFalse(empty.has_manager or empty.has_explorer)
                for file in ("openvworlds_server.exe", "openvworlds_view.exe", "renderhost.exe"):
                    (root / file).touch()
                partial = Controller(root)
                self.assertFalse(partial.manager or partial.explorer)
                for file in ("openvworlds-host.exe", "objexplr.dll"):
                    (root / file).touch()
                full = Controller(root)
                self.assertTrue(full.manager and full.explorer)
            with patch.object(sys, "argv", flags + ["--python-host"]):
                manual = Controller(root)
                self.assertFalse(manual.has_manager or manual.rust_host)
                self.assertTrue(manual.explorer)
            with patch.object(sys, "argv", ["lab.pyw"]):
                normal = Controller(root)
                self.assertTrue(normal.has_manager and normal.has_explorer and normal.rust_host)
                self.assertFalse(normal.manager or normal.explorer)
            viewer = lab["viewer_command"]
            self.assertEqual(viewer(root, 5432, False), [root / "openvworlds_view.exe", "5432"])
            self.assertEqual(viewer(root, 5432, True), [
                root / "renderhost.exe", "--autoconnect", "--server", "127.0.0.1:5432",
                "--world", "RuntimeCheck", "--user", "Visitor", "--avatar", "default.spr",
                "--lab-session"])

    def test_host_marker_transient_lock_and_cancellation(self):
        wait = lab["wait_ready"]
        marker, check, stop = Mock(), Mock(), threading.Event()
        marker.read_bytes.side_effect = [FileNotFoundError(), PermissionError(), b"OVW/1 READY 1234\n"]
        self.assertEqual(wait(marker, True, check, stop), 1234)
        self.assertEqual(check.call_count, 3)
        marker.read_bytes.side_effect = [b"OVW/2 READY 1234\n"]
        with self.assertRaises(ValueError):
            wait(marker, True, check, stop)
        check.side_effect = RuntimeError("Server closed")
        with self.assertRaisesRegex(RuntimeError, "Server closed"):
            wait(marker, True, check, stop)
        stop.set()
        self.assertIsNone(wait(marker, True, check, stop))

    def test_private_server_protocol(self):
        parse = lab["server_port"]
        for port in (1, 12345, 65535):
            self.assertEqual(parse(f"OVW/1 READY {port}\n".encode()), port)
        for invalid in (b"", b"OVW/1 READY 0\n", b"OVW/1 READY 65536\n",
                        b"OVW/2 READY 1245\n", b"OVW/1 READY 2345",
                        b"OVW/1 READY 123\nOVW/1 READY 456\n"):
            with self.assertRaises(ValueError):
                parse(invalid)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_alice_import_keeps_all_frames_and_bob(self):
        palette = dict(desktop.COLORS, cloak="#28674e", eyes="#334488")
        spr, image, thumb = desktop.export_avatar(self.folder, "Pearl", palette, False)
        d = art.Design()
        bob = d.colors["Bob"].copy()
        d.colors["Alice"] = art.import_sprite(spr)
        self.assertEqual(d.colors["Alice"], palette)
        self.assertEqual(d.colors["Bob"], bob)
        out = self.folder / "runtime"
        d.stage(out)
        folder = out / "content/Avatar Graphics"
        self.assertEqual(image.read_bytes(), (folder / "nova.gif").read_bytes())
        self.assertEqual(thumb.read_bytes(), (folder / "tnova.gif").read_bytes())
        self.assertIn("nova.gif|tnova.gif", (folder / "nova.spr").read_text())
        thumb.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            art.import_sprite(spr)

    def test_all_desktop_shapes_and_placements(self):
        for kind, dims in desktop.DIMENSIONS.items():
            with self.subTest(kind=kind):
                path, texture = desktop.export_mesh(self.folder, kind, kind, dims, "night_sky")
                item = art.Part.import_mesh(path, "Lobby")
                item.move(x=1, z=3, y=.4, turn=90, scale=.15)
                points = item.points()
                self.assertAlmostEqual(min(v[1] for v in points), .4)
                self.assertEqual(len(points), len(desktop.make_mesh(kind, dims, "test.bmp").vertices))
                self.assertEqual(item.texture, texture.read_bytes())

    def test_selection_and_bad_values(self):
        item = art.Part.preset("box", "Lobby", "burnished_brass")
        original = item.record()
        for kw in [dict(x=100), dict(y=float("nan")), dict(scale=-.1), dict(z=float("inf"))]:
            with self.assertRaises(ValueError):
                item.move(**kw)
            self.assertEqual(original, item.record())
        with self.assertRaises(ValueError):
            art.Design.loads('{"version": 42}')
        with self.assertRaises(ValueError):
            art.Design.loads('{"version":1,"parts":[],"colors":{"Alice":{}}}')

    def test_companion_files_and_indices(self):
        path, bmp = desktop.export_mesh(self.folder, "side-table", "box",
                                        desktop.DIMENSIONS["box"], "burnished_brass")
        data = path.read_bytes()
        path.write_bytes(data.replace(b'side-table.bmp', b'../other.bmp'))
        with self.assertRaises(ValueError):
            art.Part.import_mesh(path, "Lobby")
        path.write_bytes(data.replace(b'4;0,1,2,3;', b'4;0,1,2,99999;', 1))
        with self.assertRaises(ValueError):
            art.Part.import_mesh(path, "Lobby")
        path.write_bytes(data)
        bmp.write_bytes(b"partial")
        with self.assertRaises(ValueError):
            art.Part.import_mesh(path, "Lobby")

    def test_return_points_without_custom_art(self):
        backend = Controller(self.folder / "runtime", self.folder / "saves")
        checkpoint = self.folder / "sample.vwc"
        checkpoint.write_bytes(b"fixture")
        points = self.folder / "gallery.json"
        points.write_bytes(b'{"Bob":[2.5,-1,0,1],"Alice":[0,4,1,0]}')
        backend.save_copy(checkpoint)
        name, = backend.snapshots()
        path = backend.snapshot_path(name)
        self.assertEqual(path.suffix, ".vwlab")
        restore = self.folder / "restore"
        restore.mkdir()
        backend.restore(name, restore / "sample.vwc")
        self.assertEqual((restore / points.name).read_bytes(), points.read_bytes())
        for data in ('{"Visitor":[0,0,0,1]}', '{"Alice":[0,0,0,0]}',
                     '{"Bob":[9,0,1,0]}', '{"Bob":[true,0,0,1]}',
                     '{"Bob":[NaN,0,0,1]}', '{}' + ' '*1024):
            with ZipFile(path, "w") as archive:
                archive.writestr("world.vwc", b"fixture")
                archive.writestr("design.json", backend.design.dumps())
                archive.writestr(points.name, data)
            with self.assertRaises(ValueError):
                backend.load_design(name)

    def test_both_rooms_and_non_destructive_saves(self):
        runtime = self.folder / "runtime"
        saves = self.folder / "saves"
        backend = Controller(runtime, saves)
        checkpoint = self.folder / "test.vwc"
        checkpoint.write_bytes(b"fixture for file handling only")
        backend.save_copy(checkpoint)
        old, = backend.snapshots()
        self.assertEqual((saves / (old + ".vwc")).read_bytes(), checkpoint.read_bytes())
        path, bmp = desktop.export_mesh(self.folder, "ring", "ring",
                                        desktop.DIMENSIONS["ring"], "ashlar_stone")
        design = art.Design()
        design.parts.append(art.Part.import_mesh(path, "Lobby"))
        design.parts.append(art.Part.preset("column", "Gallery", "stained_rose"))
        design.colors["Bob"]["cloak"] = "#163f66"
        backend.design = design
        backend.save_copy(checkpoint)
        new, previous = backend.snapshots()
        self.assertEqual(previous, old)
        path.unlink()
        bmp.unlink()
        reopened = Controller(runtime, saves)
        restored = reopened.load_design(new)
        self.assertEqual(design.dumps(), restored.dumps())
        restored.stage(runtime)
        files = runtime / "content/Client/Shared"
        self.assertIn("art0.bmp", (files / "lobby.x").read_text())
        self.assertNotIn("art1.bmp", (files / "lobby.x").read_text())
        self.assertIn("art1.bmp", (files / "gallery.x").read_text())
        self.assertFalse(reopened.load_design(old).custom())
        target = self.folder / "restored.vwc"
        reopened.restore(new, target)
        self.assertEqual(checkpoint.read_bytes(), target.read_bytes())
        self.assertEqual(checkpoint.read_bytes(), (saves / (old + ".vwc")).read_bytes())
        with self.assertRaises(ValueError):
            reopened.load_design("../test")
        with ZipFile(saves / (new + ".vwlab"), "w") as z:
            z.writestr("world.vwc", "missing design")
        with self.assertRaises(ValueError):
            reopened.load_design(new)


if __name__ == "__main__":
    unittest.main()
