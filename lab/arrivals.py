"""Private Lab return points. The stock login always re-enters the Lobby."""
import json
import math

MAX_BYTES = 1024
FILE = "gallery.json"


def read(data):
    if len(data) > MAX_BYTES:
        raise ValueError("Gallery return points are too large.")
    points = json.loads(data)
    if not isinstance(points, dict) or not points.keys() <= {"Alice", "Bob"}:
        raise ValueError("Unknown Gallery visitor.")
    for pose in points.values():
        if (not isinstance(pose, list) or len(pose) != 4 or
                any(type(v) not in (float, int) or not -8 <= v <= 8 for v in pose) or
                not math.isclose(math.hypot(*pose[2:]), 1., abs_tol=.001)):
            raise ValueError("Invalid Gallery position or direction.")
    return points
