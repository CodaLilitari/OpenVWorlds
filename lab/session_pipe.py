"""Framed pipes between the Lab controller and its private Rust session."""
import json
import re
import math
import subprocess
import threading
import time

from action_stream import valid_origin


def finish_viewer(viewer, leave_marker):
    """Confirm a clean exit before acknowledging the viewer to the host."""
    try:
        code = viewer.wait(6)
    except subprocess.TimeoutExpired:
        # CLOSE-VIEW goes through the host. A timeout alone cannot tell us
        # whether it published the signal. Check before cleanup changes it.
        try:
            leave_marker.stat()
            detail = "The close signal was present."
        except FileNotFoundError:
            detail = "The close signal was missing."
        except OSError:
            detail = "Lab could not check the close signal."
        viewer.kill()
        viewer.wait(5)
        raise RuntimeError(f"The 3D view did not close in 6 seconds. {detail} "
                           "No new copy was saved.") from None
    if code:
        raise RuntimeError(f"The 3D view closed with error {code}. No new copy was saved.")


def valid_update(state):
    """The map and transcript consume complete snapshots, never partial logins."""
    if not (isinstance(state, dict) and state.get("status") == "ready"
            and isinstance(state.get("message"), str)
            and isinstance(state.get("players"), list) and isinstance(state.get("chat"), list)):
        return False
    people = ("Alice", "Bob", "Visitor")
    rooms = ("Lobby", "Gallery")
    seen = set()
    for player in state["players"]:
        if (not isinstance(player, dict) or player.get("name") not in people
                or player["name"] in seen or player.get("room") not in rooms):
            return False
        for axis in ("x", "z"):
            number = player.get(axis)
            if type(number) not in (int, float) or not (-1e38 <= number <= 1e38 and math.isfinite(number)):
                return False
        if player["name"] != "Visitor":
            if not (isinstance(player.get("description"), str) and isinstance(player.get("portals"), list)
                    and all(isinstance(p, str) for p in player["portals"])):
                return False
        seen.add(player["name"])
    return {"Alice", "Bob"} <= seen and all(
        isinstance(row, dict) and row.get("who") in people and row.get("room") in rooms
        and isinstance(row.get("text"), str) for row in state["chat"])


class Replies:
    """One instance per session. Only a matching flush and stop can authorize a copy."""

    def __init__(self, publish):
        self.publish = publish
        self.count = 0
        self.port = None
        self.connected = False
        self.flushing = False
        self.closing = False
        self.confirmed = False
        self.done = False

    def receive(self, record):
        if self.done or not record.endswith(b"\n"):
            raise ValueError("Extra or incomplete server response")
        line = record.rstrip(b"\r\n")
        if line.startswith(b"OVW/2 ERROR "):
            raise RuntimeError(line[12:].decode("utf8", errors="replace")[:300])
        if self.closing and not self.flushing and line == b"OVW/2 CLOSED":
            self.done = True
        elif self.port is None:
            match = re.fullmatch(rb"OVW/2 READY ([1-9][0-9]{0,4})", line)
            if not match or int(match[1]) > 65535:
                raise ValueError("Unexpected session startup response")
            self.port = int(match[1])
        elif line.startswith(b"OVW/2 STATE "):
            state = json.loads(line[12:])
            if not valid_update(state):
                raise ValueError("Unexpected player update")
            self.publish(state)
            self.connected = True
        elif (self.flushing and not self.confirmed and
              line == f"OVW/2 FLUSHED {self.count}".encode()):
            self.confirmed = True
        elif (self.closing and self.confirmed and
              line == f"OVW/2 STOPPED {self.count}".encode()):
            self.done = True
        else:
            raise ValueError("Unexpected or mismatched session receipt")


def world_action(action):
    """One ASCII line per edit. Rust validates the action before forwarding it."""
    name, op = action["name"], action["op"]
    if name not in ("Alice", "Bob"):
        raise ValueError("Unknown player")
    if op == "step":
        direction = {(-1, 0): "Left", (1, 0): "Right", (0, 1): "Up", (0, -1): "Down"}
        dx, dz = action["dx"], action["dz"]
        if type(dx) is not int or type(dz) is not int:
            raise ValueError("Expected integer steps")
        payload = direction.get((dx, dz))
        if payload is None:
            raise ValueError("Unknown step")
    elif op == "walk":
        pair = action["x"], action["z"]
        if not all(type(a) in (int, float) and -8 <= a <= 8 for a in pair):
            raise ValueError("Unknown position")
        payload = f"{pair[0]} {pair[1]}"
    elif op == "portal":
        payload = action["door"]
        if payload not in ("ToGallery", "ToLobby"):
            raise ValueError("Unknown door")
    elif op in ("say", "profile"):
        text = action["text"]
        if not isinstance(text, str) or len(text) > 400 or "\0" in text:
            raise ValueError("Invalid text")
        payload = text.encode("utf8").hex()
    else:
        raise ValueError("Unknown command")
    if "origin" in action:
        if op not in ("step", "portal") or not valid_origin(action["origin"]):
            raise ValueError("Invalid Walk origin")
        payload += " IF " + " ".join(map(str, action["origin"]))
    return f"OVW/2 ACT {name} {op.upper()} {payload}".encode("ascii")


class SessionPipe:
    world = False

    def __init__(self, root, env, manager, publish):
        self.world = (root / "world-state").is_file()
        self.replies = Replies(publish)
        self.error = None
        mode = "--session-manager-v2" if manager else "--session-v2"
        self.process = subprocess.Popen([root / "openvworlds-host.exe", mode], cwd=root, env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        self.reader = threading.Thread(target=self._read, name="Rust session replies")
        self.reader.start()

    def _read(self):
        try:
            with self.process.stdout as stream:
                for line in stream:
                    self.replies.receive(line)
        except Exception as exc:
            self.error = exc

    def _send(self, data):
        self.process.stdin.write(data + b"\n")
        self.process.stdin.flush()

    def check(self):
        if self.error is not None:
            raise self.error
        if self.process.poll() is not None or not self.reader.is_alive():
            raise RuntimeError("The local session ended unexpectedly")

    def start(self, stopping):
        deadline = time.monotonic() + 20
        while not self.replies.connected:
            self.check()
            if stopping.wait(.05):
                return None
            if time.monotonic() >= deadline:
                target = "both players to sign in" if self.replies.port else "the local world"
                raise TimeoutError(f"Timed out waiting for {target}")
        return self.replies.port

    def send(self, action):
        if self.replies.flushing or action["op"] not in ("say", "walk", "portal", "profile", "step"):
            raise ValueError("Unexpected player action")
        if self.world:
            self._send(world_action(action))
        else:
            self._send(b"OVW/2 DO " + json.dumps(action, allow_nan=False).encode("ascii"))
        self.replies.count += 1

    def flush(self, pulse):
        self.replies.flushing = True
        self._send(f"OVW/2 FLUSH {self.replies.count}".encode())
        deadline = time.monotonic() + 20
        while not self.replies.confirmed:
            self.check()
            if time.monotonic() >= deadline:
                raise RuntimeError("Could not confirm pending edits. No new copy was saved.")
            pulse.touch()
            time.sleep(.03)

    def close(self, finish_viewer=None):
        self.replies.closing = True
        try:
            if self.process.poll() is None:
                if finish_viewer is None:
                    self._send(b"OVW/2 CLOSE")
                else:
                    self._send(b"OVW/2 CLOSE-VIEW")
                    finish_viewer()
                    self._send(b"OVW/2 VIEW-CLOSED")
        except BrokenPipeError:
            pass
        finally:
            try:
                self.process.stdin.close()
            except BrokenPipeError:
                pass
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(5)
                raise RuntimeError("The session did not close. No new copy was saved.")
        self.reader.join(timeout=2)
        if self.error is not None:
            raise self.error
        if self.process.returncode or self.reader.is_alive() or not self.replies.done:
            raise RuntimeError("Session shutdown was not confirmed. No copy was saved.")
