"""Lab → Walk artwork and poses, with optional private movement requests back."""
import json
from pathlib import Path
import queue
import re
import time
import subprocess
import threading

from action_stream import WALK_VERSION, same_pose


def encode(pair):
    return json.dumps(pair, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"


def pump(pipe, design, initial, pending):
    # The pipe can block during a window drag. Never write from Tk's event loop.
    try:
        with pipe:
            pipe.write(b"OVW-LIVE/1\n")
            pipe.write(design)
            pipe.write(b"\n")
            pipe.write(initial)
            pipe.flush()
            while (packet := pending.get()) is not None:
                pipe.write(packet)
                pipe.flush()
    except (OSError, ValueError):
        # A user closing Walk drops the read end even in mid-write.
        return


# The viewer never supplies a destination, player profile or arbitrary operation.
# The Lab owns the current scene and resolves its own portal when the key arrives.
_REQUEST = re.compile(WALK_VERSION.encode("ascii") + rb" (Alice|Bob) (Lobby|Gallery) "
                      + rb"(-?[0-9](?:\.[0-9]+)?) " * 4
                      + rb"(Left|Right|Up|Down|Portal)\n")
_STEPS = {"Left": (-1, 0), "Right": (1, 0), "Up": (0, 1), "Down": (0, -1)}


def read_moves(pipe, inbox):
    """Process-private return pipe. Never let a slow Lab queue a long walk."""
    try:
        with pipe:
            while line := pipe.readline(288):
                match = _REQUEST.fullmatch(line)
                if not match:
                    return
                try:
                    inbox.put_nowait((time.monotonic(), match.groups()))
                except queue.Full:
                    continue
    except (OSError, ValueError):
        return


def dispatch_move(inbox, players, send):
    try:
        timestamp, fields = inbox.get_nowait()
    except queue.Empty:
        return False
    name, room, x, z, hx, hz, operation = (s.decode("ascii") for s in fields)
    person = next((p for p in players if p["name"] == name), None)
    facing = person and person.get("facing")
    origin = [room, float(x), float(z), float(hx), float(hz)]
    if (time.monotonic() - timestamp > 1.5 or not isinstance(facing, (tuple, list))
            or not same_pose(origin, [person["room"], person["x"], person["z"], *facing])):
        return False
    if operation == "Portal":
        door = "ToGallery" if room == "Lobby" else "ToLobby"
        if door not in person["portals"]:
            return False
        send("portal", name, door=door, origin=origin)
    else:
        dx, dz = _STEPS[operation]
        send("step", name, dx=dx, dz=dz, origin=origin)
    return True


class LiveWalk:
    def __init__(self, source):
        self.binary = Path(source).parent / "openvworlds-walk.exe" if source else None
        self.process = self.thread = self.pending = self.last = None
        self.reader = self.inbox = None

    def available(self):
        return bool(self.binary and self.binary.is_file())

    @property
    def can_move(self):
        return self.inbox is not None

    def open(self, design, pair, origin_version=None):
        if self.process is not None:
            return
        if not self.available():
            raise FileNotFoundError("Keep openvworlds-walk.exe beside the Lab.")
        data = design.dumps().encode("utf-8")
        packet = encode(pair)
        # Only a matching runtime with the guard marker and worker capability
        # can accept movement. An older kit remains usable as a live viewer.
        guarded = origin_version == WALK_VERSION
        args = [self.binary, "--live"]
        if guarded:
            args.append("--guard-move")
        proc = subprocess.Popen(args, cwd=self.binary.parent,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE if guarded else subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, close_fds=True)
        self.process = proc
        self.pending = queue.Queue(maxsize=1)
        self.last = packet
        self.thread = threading.Thread(target=pump, args=(proc.stdin, data, packet, self.pending),
                                       name="Live Walk", daemon=True)
        try:
            if guarded:
                self.inbox = queue.Queue(maxsize=1)
                self.reader = threading.Thread(target=read_moves, args=(proc.stdout, self.inbox),
                                               name="Walk input", daemon=True)
                self.reader.start()
            self.thread.start()
        except RuntimeError:
            proc.stdin.close()
            proc.kill()
            proc.wait(timeout=2)
            if self.reader is not None and self.reader.ident is not None:
                self.reader.join(timeout=0.3)
            elif proc.stdout is not None:
                proc.stdout.close()
            self.reader = self.inbox = None
            self.process = self.thread = self.pending = self.last = None
            raise

    def _replace(self, packet):
        # Tk is the only producer. A slow window only needs the latest pose.
        try:
            self.pending.get_nowait()
        except queue.Empty:
            pass
        self.pending.put_nowait(packet)

    def observe(self, pair):
        if self.process is not None:
            packet = encode(pair)
            if packet != self.last:
                self._replace(packet)
                self.last = packet

    def dispatch(self, players, send):
        if self.inbox is not None and self.process.poll() is None:
            return dispatch_move(self.inbox, players, send)
        return False

    def poll(self):
        if self.process is None:
            return None
        code = self.process.poll()
        if code is not None:
            self.close()
        return code

    def close(self):
        proc = self.process
        if proc is None:
            return
        self._replace(None)
        try:
            proc.wait(timeout=0.6)
        except subprocess.TimeoutExpired:
            # The child has no writable document. A modal dialog may delay EOF.
            proc.kill()
            proc.wait(timeout=2)
        self.thread.join(timeout=0.3)
        if self.reader is not None:
            self.reader.join(timeout=0.3)
        self.reader = self.inbox = None
        self.process = self.thread = self.pending = self.last = None
