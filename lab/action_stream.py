"""Ordered desktop commands on the private worker's standard input."""
import json
import math
import os
import queue
import threading


WALK_VERSION = "OVW-MOVE/2"


def valid_origin(pose):
    """Walk sends only the room, position and unit heading it actually displayed."""
    return (isinstance(pose, list) and len(pose) == 5 and pose[0] in ("Lobby", "Gallery")
            and all(type(v) in (int, float) and -8 <= v <= 8 for v in pose[1:])
            and abs(math.hypot(*pose[3:]) - 1.) <= .001)


def same_pose(origin, current):
    # The viewer uses single precision, the native vectors are read as doubles.
    return (valid_origin(origin) and valid_origin(current) and origin[0] == current[0]
            and all(abs(a-b) <= 1e-6 for a, b in zip(origin[1:], current[1:])))


def send(stream, command):
    # Each command is a single ASCII line, even for multi-line Unicode chat.
    stream.write(json.dumps(command, allow_nan=False).encode("ascii") + b"\n")
    stream.flush()


class Commands:
    """Keep blocking pipe reads off the thread that pumps COM messages."""

    def __init__(self, fd):
        self.inbox = queue.SimpleQueue()
        self.reader = threading.Thread(target=self._receive, args=(fd,), daemon=True)
        self.reader.start()

    def _receive(self, fd):
        try:
            # Own a separate stream so a pending read never locks sys.stdin.
            with os.fdopen(os.dup(fd), "rb") as pipe:
                for line in pipe:
                    if not line.endswith(b"\n"):
                        raise ValueError("Incomplete desktop command")
                    self.inbox.put(json.loads(line))
            self.inbox.put(None)
        except Exception as error:
            self.inbox.put(error)

    def pending(self):
        """Yield complete commands in order, without waiting for more input."""
        while True:
            try:
                item = self.inbox.get_nowait()
            except queue.Empty:
                return
            if isinstance(item, Exception):
                raise item
            if item is None:
                return
            yield item
