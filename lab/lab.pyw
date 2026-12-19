"""OpenVWorlds Lab, temporary local sessions using the VWorlds Revival runtime."""
import json
from datetime import datetime
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import os
from zipfile import BadZipFile, ZipFile, ZIP_STORED

import action_stream
import arrivals
import artwork
import design_preview
import room_ui
import session_pipe


def server_port(reply):
    """Only accept the v1 readiness record written by the local supervisor."""
    match = re.fullmatch(rb"OVW/1 READY ([1-9][0-9]{0,4})\n", reply)
    if not match or int(match[1]) > 65535:
        raise ValueError("Unexpected local server response. Check the Lab version.")
    return int(match[1])


def wait_ready(marker, rust, check_server, stopping):
    """The rename can become visible before Windows allows opening the file."""
    deadline = time.monotonic() + (20 if rust else 16)
    while not stopping.is_set():
        check_server()
        try:
            if rust:
                return server_port(marker.read_bytes())
            if marker.is_file():
                return True
        except (FileNotFoundError, PermissionError) as exc:
            # The next poll checks for a crashed worker or a cancelled session.
            if time.monotonic() >= deadline and isinstance(exc, PermissionError):
                raise
        if time.monotonic() >= deadline:
            raise TimeoutError("The local server did not start")
        stopping.wait(.05)
    return None


def viewer_command(root, port, explorer):
    if not explorer:
        return [root / "openvworlds_view.exe", str(port)]
    return [root / "renderhost.exe", "--autoconnect", "--server", f"127.0.0.1:{port}",
            "--world", "RuntimeCheck", "--user", "Visitor", "--avatar", "default.spr",
            "--lab-session"]


class LocalWorld:
    demo_name = "Gallery demo"

    def __init__(self, source, saves=None):
        self.source = source
        self.saves = saves or source.parent / "Lab saves"
        self.has_viewer = (source / "openvworlds_view.exe").is_file()
        self.has_explorer = self.has_viewer and all(
            (source / file).is_file() for file in ("renderhost.exe", "objexplr.dll"))
        self.explorer = self.has_explorer and "--explorer" in sys.argv
        self.rust_host = ("--python-host" not in sys.argv and
                          (source / "openvworlds-host.exe").is_file())
        self.session_host = (self.rust_host and "--server-v1" not in sys.argv and
                             (source / "session-v2").is_file())
        self.has_manager = self.rust_host and (source / "openvworlds_server.exe").is_file()
        self.manager = self.has_manager and "--server-manager" in sys.argv
        self.preview_model = self.preview_source = None
        self.selected = self.last_saved = None
        self.design = artwork.Design()
        self.save_note = ""
        self.saving = threading.Event()
        self.view_status = ""
        self.requests = queue.Queue()
        self.updates = queue.Queue()
        self.thread = None
        self.stopping = threading.Event()
        self.state = dict(status="idle", players=[], chat=[], message="")
        self.generation = 0

    def snapshots(self):
        if not self.saves.is_dir():
            return []
        return sorted((p.stem for p in self.saves.iterdir()
                       if re.fullmatch(r"Lab \d{4}-\d\d-\d\d \d\d-\d\d-\d\d-\d{6}", p.stem)
                       and p.suffix.lower() in (".vwc", ".vwlab")
                       and p.is_file() and not p.is_symlink()), reverse=True)

    def samples(self):
        names = ["New sample", *self.snapshots()]
        path = self.source.parent / "Examples/Gallery.vwlab"
        if path.is_file() and not path.is_symlink():
            names.append(self.demo_name)
        return names

    def snapshot_path(self, selected):
        if selected == self.demo_name and selected in self.samples():
            return self.source.parent / "Examples/Gallery.vwlab"
        if selected not in self.snapshots():
            raise ValueError("Saved sample unavailable. Select another copy.")
        matches = [self.saves / (selected + ext) for ext in (".vwc", ".vwlab")]
        matches = [p for p in matches if p.is_file() and not p.is_symlink()]
        if len(matches) != 1:
            raise ValueError("Two copies share this name. Choose another sample.")
        return matches[0]

    def _read_bundle(self, path, target=None):
        # Read fixed members only. Workshop copies have no return points.
        try:
            with ZipFile(path) as archive:
                members = sorted(archive.namelist())
                if (members not in (["design.json", "world.vwc"],
                                    ["design.json", arrivals.FILE, "world.vwc"]) or
                        any(i.compress_type != ZIP_STORED for i in archive.infolist()) or
                        archive.getinfo("design.json").file_size > artwork.MAX_DESIGN or
                        not 0 < archive.getinfo("world.vwc").file_size <= 256*1024*1024):
                    raise ValueError("Incomplete or unsupported Lab copy.")
                data = archive.read("design.json")
                design = artwork.Design.loads(data)
                points = None
                if arrivals.FILE in members:
                    if archive.getinfo(arrivals.FILE).file_size > arrivals.MAX_BYTES:
                        raise ValueError("Gallery return points are too large.")
                    points = archive.read(arrivals.FILE)
                    arrivals.read(points)
                if target is None:
                    self.preview_model, self.preview_source = design_preview.read(
                        self.source, data, design, self.session_host)
                else:
                    with archive.open("world.vwc") as source, target.open("xb") as stream:
                        shutil.copyfileobj(source, stream)
                    if points:
                        with target.with_name(arrivals.FILE).open("xb") as stream:
                            stream.write(points)
                return design
        except (BadZipFile, RuntimeError, EOFError) as exc:
            raise ValueError("Could not open this Lab copy.") from exc

    def load_design(self, selected):
        if selected:
            source = self.snapshot_path(selected)
            if source.suffix.lower() == ".vwlab":
                return self._read_bundle(source)
        self.preview_model = self.preview_source = None
        return artwork.Design()

    def restore(self, selected, checkpoint):
        path = self.snapshot_path(selected)
        if path.suffix.lower() == ".vwc":
            with path.open("rb") as source, checkpoint.open("xb") as stream:
                shutil.copyfileobj(source, stream)
        else:
            self._read_bundle(path, checkpoint)

    def save_copy(self, checkpoint):
        # Save only after a successful server shutdown. A failed write must not
        # replace an existing copy or leave a partial file in the chooser.
        self.saves.mkdir(exist_ok=True)
        poses = checkpoint.with_name(arrivals.FILE)
        points = poses.read_bytes() if poses.is_file() else None
        if points is not None:
            arrivals.read(points)
        custom = self.design.custom() or points is not None
        suffix = ".vwlab" if custom else ".vwc"
        target = self.saves / (datetime.now().strftime("Lab %Y-%m-%d %H-%M-%S-%f") + suffix)
        if checkpoint.stat().st_size == 0:
            raise OSError("Empty world checkpoint")
        with tempfile.TemporaryDirectory(dir=self.saves) as tmp:
            staged = Path(tmp) / "copy"
            if custom:
                if checkpoint.stat().st_size > 256*1024*1024:
                    raise OSError("World is too large for this Lab copy.")
                with ZipFile(staged, "x") as archive:
                    archive.write(checkpoint, "world.vwc")
                    archive.writestr("design.json", self.design.dumps())
                    if points:
                        archive.writestr(arrivals.FILE, points)
            else:
                shutil.copyfile(checkpoint, staged)
            if any(target.with_suffix(ext).exists() for ext in (".vwc", ".vwlab")):
                raise FileExistsError(target)
            staged.rename(target)  # Windows refuses a conflicting destination.
        self.last_saved = target.stem
        self.save_note = "Saved in Lab saves  ·  " + target.stem

    def start(self, selected=None, design=None):
        if self.thread and self.thread.is_alive():
            return
        if selected:
            # Match preview and restore. The bundled example is never a user snapshot.
            self.snapshot_path(selected)
        self.selected = selected
        self.last_saved = None
        self.design = self.load_design(selected) if design is None else design
        self.design.validate()
        if self.design.custom() and not self.has_viewer:
            raise ValueError("Choose the 3D Lab build for this design.")
        self.save_note = self.view_status = ""
        self.stopping.clear()
        self.generation += 1
        self.state = dict(status="starting", players=[], chat=[], message="Creating a private world…")
        self.thread = threading.Thread(target=self.run, name="Local sample")
        self.thread.start()

    def send(self, op, name, **kwargs):
        if self.state["status"] == "ready":
            self.requests.put((self.generation, dict(op=op, name=name, **kwargs)))

    def restart(self, save=False, design=None):
        if self.state["status"] != "ready":
            return
        if design is not None:
            design.validate()
            self.save_note = ""
        self.generation += 1
        if save:
            self.saving.set()
            self.save_note = "Saving your world…"
        self.state = dict(status="starting", players=[], chat=[], message="Reopening the saved world…")
        self.requests.put((self.generation, {"op": "save" if save else "restart", "design": design}))

    def poll(self):
        while True:
            try:
                generation, state = self.updates.get_nowait()
            except queue.Empty:
                return self.state
            if generation == self.generation:
                self.state = state

    def stop(self):
        if self.saving.is_set():
            raise RuntimeError("Wait until the copy has finished saving.")
        self.stopping.set()

    def stopped(self):
        return not (self.thread and self.thread.is_alive())

    def close(self):
        # The window also waits for the save result before closing.
        if self.thread:
            while self.saving.is_set() and self.thread.is_alive():
                self.thread.join(.1)
        self.stopping.set()
        if self.thread:
            self.thread.join()

    def run(self):
        try:
            with tempfile.TemporaryDirectory(prefix="vwcheck-") as tmp:
                root = Path(tmp)
                shutil.copytree(self.source, root, dirs_exist_ok=True)
                for path in ("worlds", "content", "content/Avatar Graphics"):
                    (root / path).mkdir()
                # Only the private session gets the opt-in pose marker.
                (root / "tour-state").touch(exist_ok=False)
                self.host(root)
        except Exception as error:
            self.updates.put((self.generation, dict(status="error", players=[], chat=[],
                                                    message=str(error))))
        finally:
            if self.saving.is_set():
                self.save_note = "Copy failed. No new checkpoint was saved."
                self.saving.clear()

    def host(self, root):
        env = dict(os.environ, VWORLDS_NET_MODE="modern", VWORLDS_NET_BIND="127.0.0.1",
                   PYINSTALLER_RESET_ENVIRONMENT="1", TEMP=str(root), TMP=str(root),
                   TMPDIR=str(root), PYTHONUTF8="1")
        for key in list(env):
            if key.startswith("_PYI_"):
                env.pop(key)
        pulse = root / "heartbeat"
        stop = root / "stop"
        ready = root / ("host-ready" if self.rust_host else "ready")

        def launch(role, port):
            return subprocess.Popen([root / "runtime.exe", role, str(port)], cwd=root,
                                    env=env, stdout=subprocess.PIPE,
                                    stdin=subprocess.PIPE if role == "play-stream" else subprocess.DEVNULL,
                                    stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)

        def finish(proc, timeout=6):
            if proc is None:
                return
            try:
                proc.wait(timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)
                raise RuntimeError(f"{Path(proc.args[0]).name} did not exit within {timeout} seconds")

        def check(proc):
            if proc.poll() is not None:
                raise RuntimeError("World process stopped. " +
                                   proc.stdout.read().decode(errors="replace")[-380:])

        pulse.touch()
        checkpoint = root / "worlds/runtimecheck.vwc"
        if self.selected:
            self.restore(self.selected, checkpoint)
            (root / "resume").touch()
        creator = launch("restore" if self.selected else "create", 0)
        finish(creator, 35)
        if creator.returncode:
            check(creator)
        if not checkpoint.is_file():
            raise RuntimeError("World creation did not produce a checkpoint")
        generation = self.generation
        staged = None if self.design.custom() else self.design
        while not self.stopping.is_set():
            if self.design is not staged:
                self.design.stage(root)
                staged = self.design
            for marker in ("ready", "host-ready", "host-pending"):
                (root / marker).unlink(missing_ok=True)
            stop.unlink(missing_ok=True)
            pulse.touch()
            session = None
            if self.session_host:
                session = session_pipe.SessionPipe(
                    root, env, self.manager,
                    lambda state, epoch=generation: self.updates.put((epoch, state)))
            elif self.rust_host:
                mode = "--manager-v1" if self.manager else "--serve-v1"
                server = subprocess.Popen([root / "openvworlds-host.exe", mode],
                                          cwd=root, env=env, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", 0))
                    port = sock.getsockname()[1]
                server = launch("serve", port)
            clients = reader = viewer = None
            save = False
            self.view_status = ""
            messages = []
            view_ready = root / "view-ready"
            leave_marker = root / "leave"

            def receive(epoch, output, flushed):
                for line in output:
                    try:
                        state = json.loads(line)
                        if state == {"flushed": True}:
                            flushed.set()
                        else:
                            self.updates.put((epoch, state))
                    except ValueError:
                        messages.append(line.decode(errors="replace").strip())
                        del messages[:-6]

            try:
                if session:
                    port = session.start(self.stopping)
                    if port is None:
                        return
                else:
                    result = wait_ready(ready, self.rust_host, lambda: check(server), self.stopping)
                    if result is None:
                        return
                    if self.rust_host:
                        port = result
                    clients = launch("play-stream", port)
                    # One save or restart ends this worker's lifetime. Never
                    # accept an acknowledgement from a previous worker.
                    flushed = threading.Event()
                    reader = threading.Thread(target=receive, args=(generation, clients.stdout, flushed))
                    reader.start()

                while not self.stopping.is_set():
                    if session:
                        session.check()
                    else:
                        check(server)
                        if clients.poll() is not None:
                            reader.join(timeout=1)
                            raise RuntimeError("Local players disconnected. " + " ".join(messages)[-400:])
                    pulse.touch()
                    if viewer is not None:
                        if viewer.poll() is not None:
                            failed = viewer.returncode or not view_ready.exists()
                            self.view_status = "Could not connect the 3D view" if failed else ""
                            viewer = None
                        elif view_ready.exists():
                            self.view_status = "3D view open"
                        elif time.monotonic() > view_deadline:
                            viewer.kill()
                            viewer.wait(5)
                            viewer = None
                            self.view_status = "3D view timed out. Try again."
                    try:
                        epoch, data = self.requests.get(timeout=.25)
                    except queue.Empty:
                        continue
                    if data["op"] in ("restart", "save"):
                        if epoch <= generation:
                            continue
                        save = data["op"] == "save"
                        if data["design"] is not None:
                            self.design = data["design"]
                        generation = epoch
                        if session:
                            session.flush(pulse)
                        else:
                            action_stream.send(clients.stdin, {"op": "flush"})
                            deadline = time.monotonic() + 20
                            while not flushed.wait(.03):
                                if clients.poll() is not None or time.monotonic() >= deadline:
                                    raise RuntimeError("Could not confirm pending edits. No new copy was saved.")
                                pulse.touch()
                        break
                    if epoch != generation:
                        continue
                    if data["op"] == "view":
                        if self.has_viewer and viewer is None:
                            try:
                                view_ready.unlink(missing_ok=True)
                                viewer = subprocess.Popen(
                                    viewer_command(root, port, self.has_explorer and data.get("explorer")),
                                    cwd=root, env=env,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
                                view_deadline = time.monotonic() + 30
                                self.view_status = "Opening 3D…"
                            except OSError:
                                self.view_status = "Could not launch the 3D view"
                        continue
                    if session:
                        session.send(data)
                    else:
                        action_stream.send(clients.stdin, data)
            finally:
                if session:
                    try:
                        session.close((lambda: session_pipe.finish_viewer(viewer, leave_marker))
                                      if viewer is not None else None)
                    finally:
                        if viewer is not None and viewer.poll() is None:
                            session_pipe.finish_viewer(viewer, leave_marker)
                else:
                    try:
                        leave_marker.touch()
                        if clients:
                            try:
                                clients.stdin.close()
                            except BrokenPipeError:
                                # The worker may already have exited. Still join
                                # both processes and check the error below.
                                pass
                        try:
                            if viewer is not None:
                                session_pipe.finish_viewer(viewer, leave_marker)
                        finally:
                            finish(clients)
                        if reader:
                            reader.join(timeout=2)
                    finally:
                        stop.touch()
                        finish(server, 9 if self.rust_host else 6)
                    if server.returncode:
                        check(server)
                    if self.rust_host and server.stdout.read().splitlines() != [b"OVW/1 STOPPED"]:
                        raise RuntimeError("Server shutdown was not confirmed. No copy was saved.")
                    if clients and clients.returncode:
                        detail = " ".join(messages)[-370:]
                        raise RuntimeError(f"The players did not disconnect cleanly ({clients.returncode}). "
                                           f"No new copy was saved. {detail}".strip())
                leave_marker.unlink(missing_ok=True)
            if save:
                try:
                    self.save_copy(checkpoint)
                except OSError as error:
                    self.save_note = "Copy failed  ·  " + str(error)[:75]
                finally:
                    self.saving.clear()
            (root / "resume").touch()


if __name__ == "__main__":
    design = "--smoke-test-design" in sys.argv
    visit = design or "--smoke-test-3d" in sys.argv
    offline = "--smoke-test-designer" in sys.argv
    smoke = visit or offline or "--smoke-test" in sys.argv
    try:
        location = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
        if offline or "--designer" in sys.argv:
            from design_ui import run_standalone
            if smoke:
                with tempfile.TemporaryDirectory(prefix="design-save-test-") as temp:
                    run_standalone(location, Path(temp), smoke=True)
            else:
                run_standalone(location, location / "Lab saves")
        elif smoke:
            with tempfile.TemporaryDirectory(prefix="lab-save-test-") as temp:
                room_ui.run(LocalWorld(location / "runtime", Path(temp)), smoke=True, visit=visit,
                            test_design=design)
        else:
            room_ui.run(LocalWorld(location / "runtime"))
    except Exception:
        if smoke:
            if sys.stderr is not None:
                traceback.print_exc()
            else:
                with tempfile.NamedTemporaryFile(mode="w", prefix="OpenVWorlds-",
                                                 suffix=".log", delete=False) as log:
                    traceback.print_exc(file=log)
            sys.exit(1)
        raise
