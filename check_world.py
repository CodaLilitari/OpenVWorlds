"""Drive a trusted Lab package through the matching VWorlds Revival controller.

Built with Virtual Worlds technology developed by Microsoft Research and
contributors (http://www.vworlds.org/). See license.txt.
"""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
import tempfile
import time
from zipfile import ZipFile


def expect(condition, message):
    if not condition:
        raise RuntimeError(message)


def wait(controller, expected):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        state = controller.poll()
        expect(state["status"] != "error", state["message"])
        if state["status"] == "ready":
            actual = {p["name"]: (p["room"], round(p["x"], 3), round(p["z"], 3))
                      for p in state["players"]}
            if actual == expected:
                print(actual, flush=True)
                return state
        time.sleep(0.05)
    raise TimeoutError(f"Expected {expected}. Last state {state}")


def check(source, runtime, scratch):
    sys.path.insert(0, str(source))
    controller = runpy.run_path(str(source / "lab.pyw"))["LocalWorld"]
    expect((runtime / "world-state").read_bytes().strip() == b"OVW-WORLD/1",
           "Extract a complete Lab package with typed world support")
    for name in ("openvworlds-host.exe", "runtime.exe", "vwsystem.dll"):
        print(name, sha256((runtime / name).read_bytes()).hexdigest(), flush=True)

    @contextmanager
    def session(saved=None):
        instance = controller(runtime, saves)
        expect(instance.session_host, "Expected a v2 Rust host")
        try:
            instance.start(saved)
            yield instance
        finally:
            instance.close()

    def save(expected, suffix):
        previous = set(lab.snapshots())
        lab.restart(save=True)
        state = wait(lab, expected)
        expect(not state["chat"], "Transcript leaked across restart")
        key, = set(lab.snapshots()) - previous
        path = lab.snapshot_path(key)
        expect(path.suffix == suffix, f"Unexpected storage format for {key}")
        copies.append((key, expected, sha256(path.read_bytes()).digest()))
        return path

    with tempfile.TemporaryDirectory(dir=scratch, prefix="world-") as work:
        saves = Path(work)
        copies = []
        with session() as lab:
            wait(lab, {"Alice": ("Lobby", -1.5, 3.0), "Bob": ("Lobby", 1.5, 3.0)})
            # Deliberately queue seven keys before waiting for a snapshot.
            for dx, dz in [(1, 0)] * 4 + [(0, -1)] * 3:
                lab.send("step", "Alice", dx=dx, dz=dz)
            lab.send("portal", "Bob", door="ToGallery")
            lab.send("walk", "Bob", x=1.25, z=2.5)
            save({"Alice": ("Lobby", 0.5, 1.5), "Bob": ("Gallery", 1.25, 2.5)}, ".vwlab")
            lab.send("portal", "Alice", door="ToGallery")
            lab.send("walk", "Alice", x=3.5, z=-1.75)
            lab.send("step", "Bob", dx=-1, dz=0)
            both = save({"Alice": ("Gallery", 3.5, -1.75), "Bob": ("Gallery", 0.75, 2.5)}, ".vwlab")
            with ZipFile(both) as archive:
                points = json.loads(archive.read("gallery.json"))
                expect(set(points) == {"Alice", "Bob"}, "Incomplete return points")
            for who in ("Alice", "Bob"):
                lab.send("portal", who, door="ToLobby")
            lab.send("walk", "Alice", x=-2.5, z=0.25)
            lab.send("walk", "Bob", x=3.5, z=-0.5)
            save({"Alice": ("Lobby", -2.5, 0.25), "Bob": ("Lobby", 3.5, -0.5)}, ".vwc")
        for key, expected, digest in copies:
            with session(key) as reopened:
                wait(reopened, expected)
                path = reopened.snapshot_path(key)
            expect(sha256(path.read_bytes()).digest() == digest, "Saved file changed")
        print("PASS queued keys, split rooms, two return points, native Lobby and three clean reopens")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="The folder lab of this repository")
    parser.add_argument("runtime", type=Path, help="Extracted trusted Lab runtime folder")
    parser.add_argument("scratch", type=Path, help="Existing directory outside source control")
    args = parser.parse_args()
    scratch = args.scratch.resolve(strict=True)
    if any((p / ".git").exists() for p in (scratch, *scratch.parents)):
        parser.error("Use an external scratch directory")
    tempfile.tempdir = str(scratch)
    check(args.source.resolve(strict=True), args.runtime.resolve(strict=True), scratch)
