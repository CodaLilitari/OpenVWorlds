"""Minimal, local movement history for the two map players in OpenVWorlds Lab."""
from collections import deque
from datetime import datetime
import json
from math import hypot, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
import time


class Tour:
    """Keep only the latest observed pose changes until an explicit save."""
    def __init__(self):
        self.steps = deque(maxlen=512)

    def observe(self, players):
        # Take only these fields. Chat, descriptions and Visitor do not belong
        # in a portable movement file. Older workers do not send facing.
        pair = {p["name"]: p for p in players if p["name"] in ("Alice", "Bob")}
        poses = []
        for name in ("Alice", "Bob"):
            player = pair.get(name)
            if not player or player.get("room") not in ("Lobby", "Gallery"):
                return
            direction = player.get("facing")
            if not isinstance(direction, (list, tuple)) or len(direction) != 2:
                return
            x, z = player.get("x"), player.get("z")
            dx, dz = direction
            if not all(type(n) in (int, float) and isfinite(n) and abs(n) <= 8 for n in (x, z, dx, dz)):
                return
            if abs(hypot(dx, dz) - 1) > .001:
                return
            poses.append([player["room"], x, z, dx, dz])
        if not self.steps or self.steps[-1][1] != poses:
            ms = time.monotonic_ns() // 1_000_000
            if self.steps:
                ms = max(ms, self.steps[-1][0] + 1)
            self.steps.append((ms, poses))

    def save(self, design, saves):
        if not self.steps:
            raise ValueError("Wait for Alice and Bob to appear on the map.")
        folder = Path(saves) / "Tours"
        folder.mkdir(parents=True, exist_ok=True)
        start = self.steps[0][0]
        frames = [[ms-start, *pair] for ms, pair in self.steps]
        data = json.dumps(dict(version=1, design=json.loads(design.dumps()), frames=frames),
                          separators=(",", ":"), allow_nan=False).encode("utf-8")
        target = folder / datetime.now().strftime("Tour %Y-%m-%d %H-%M-%S-%f.vwtour")
        with TemporaryDirectory(dir=folder) as tmp:
            stage = Path(tmp)/"tour"
            stage.write_bytes(data)
            if target.exists():
                raise FileExistsError("A tour with that name already exists.")
            stage.rename(target)  # Same-volume Windows rename rejects a collision.
        return target
