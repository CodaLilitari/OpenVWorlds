"""Private, frozen x64 worker for OpenVWorlds Lab. All worlds are disposable."""
from collections import Counter
from itertools import islice
from contextlib import ExitStack
import ctypes as c
import json
import math
from pathlib import Path
import sys
import time

import action_stream
import arrivals
import exercise as runtime
from vworlds_agent import com_dispatch as com
from vworlds_agent.combackend import ComBackend
from vworlds_agent.session import Session


def require_manifest():
    # Check the actual EXE activation context before asking COM for any object.
    # The file beside it is for inspection. The OS uses the embedded resource.
    for progid in ("VWSYSTEM.Client.1", "VWSYSTEM.Server.1", "VWSYSTEM.Room.1",
                   *(m[1] for m in runtime.MODULES)):
        result = (c.c_uint64 * 16)()
        result[0] = c.sizeof(result)
        if not c.windll.kernel32.FindActCtxSectionStringW(0, None, 7, progid, result):
            raise RuntimeError("Missing local COM mapping for " + progid)


def running():
    pulse = Path("heartbeat")
    return (not Path("stop").exists() and pulse.exists()
            and time.time() - pulse.stat().st_mtime < 45)


def serve(port):
    server = com.dispatch("VWSYSTEM.Server.1")
    runtime.check_dll("vwsystem.dll")
    server.Accept(port, 0)
    try:
        Path("ready").touch()
        while running():
            com.pump_messages()
            time.sleep(0.015)
    finally:
        server._call_method("ShutDown")


def place(session, x, z, dx, dz):
    # Transport sets the origin at floor level. Sprites are centered on
    # Position, so stand them one unit above the floor, clear of the camera.
    backend = session.backend
    avatar = backend.user()
    backend.set_vector(avatar, "Position", x, 1., z)
    backend.set_vector(avatar, "Direction", dx, 0., dz)


def matches_origin(session, command):
    """Recheck the selected player after any earlier map commands in this batch."""
    state = session.status()
    if (not state.get("connected") or state.get("user") != command["name"]
            or state.get("room") not in ("Lobby", "Gallery")):
        return False
    backend = session.backend
    avatar = backend.user()
    pos = backend.get_vector(avatar, "Position")
    facing = backend.get_vector(avatar, "Direction")
    if pos is None or facing is None:
        return False
    return action_stream.same_pose(command["origin"],
                                   [state["room"], pos[0], pos[2], facing[0], facing[2]])


def act(session, command, chat):
    op = command["op"]
    if "origin" in command:
        if op not in ("step", "portal") or not action_stream.valid_origin(command["origin"]):
            raise ValueError("Invalid Walk origin")
        if not matches_origin(session, command):
            # Consume exactly one ordered request for the flush receipt. The next
            # snapshot still reports the actual result of any preceding map action.
            return
    if op == "walk":
        x, z = float(command["x"]), float(command["z"])
        if not all(math.isfinite(n) and abs(n) <= 8 for n in (x, z)):
            raise ValueError("Walk coordinates must be between -8 and 8.")
        session.walk_to(x, z)
    elif op == "step":
        dx, dz = command["dx"], command["dz"]
        if type(dx) is not int or type(dz) is not int or abs(dx) + abs(dz) != 1:
            raise ValueError("Expected a single step")
        backend = session.backend
        x, _, z = backend.get_vector(backend.user(), "Position")
        session.walk_to(max(-4., min(4., x + 0.5 * dx)), max(-3., min(3., z + 0.5 * dz)))
    elif op == "portal":
        dest = {"ToGallery": "Gallery", "ToLobby": "Lobby"}[command["door"]]
        if session.status()["room"] != dest:
            runtime.visit(session, command["door"], dest)
            if Path("openvworlds_view.exe").is_file():
                place(session, -1.5 if command["name"] == "Alice" else 1.5, 3., 0., -1.)
    elif op == "say":
        # A second queued action can move the speaker before the next look().
        # Remember the originating room, but require the native OnTell event
        # before making the message visible.
        text = str(command["text"])[:400]
        room = session.status()["room"]
        session.say(text)
        chat.submitted(command["name"], text, room)
    elif op == "profile":
        session.set_property(None, "Description", str(command["text"])[:400])
    else:
        raise ValueError("Unknown command")


def take(path):
    # Windows may briefly hold the destination after the controller renames
    # a completed command. Consume it exactly once, in sequence, before acting.
    deadline = time.monotonic() + 4
    while True:
        try:
            data = json.loads(path.read_bytes())
            path.unlink()
            return data
        except PermissionError:
            if time.monotonic() >= deadline or not running():
                raise
            com.pump_messages()
            time.sleep(.025)


class Transcript:
    """Merge two independent clients without grouping a burst by player."""
    def __init__(self):
        self.rows = []
        self.clipped = Counter()

    def trim(self):
        if len(self.rows) > 100:
            row, heard = self.rows.pop(0)
            if not heard:
                # A late echo may not confirm a newer repeat in another room.
                self.clipped[row["who"], row["text"]] += 1
                if self.clipped.total() > 1000:
                    raise RuntimeError("Too many unconfirmed messages. Restart this local session.")

    def submitted(self, who, text, room):
        self.rows.append((dict(who=who, text=text, room=room), False))
        self.trim()

    def observe(self, name, room, events, first_observer):
        for event in events:
            if event["kind"] != "said":
                continue
            who = event.get("who")
            if who == "Visitor" and first_observer:
                # The separate 3D client has no command in the Lab's queue.
                self.rows.append((dict(who=who, text=event["text"], room=room), True))
                self.trim()
            elif who == name:
                # Match each occurrence, including consecutive identical lines.
                # Ignore the other player's copy of the same room event.
                key = who, event["text"]
                if self.clipped[key]:
                    self.clipped[key] -= 1
                    if not self.clipped[key]:
                        del self.clipped[key]
                    continue
                for index, (line, heard) in enumerate(self.rows):
                    if not heard and line["who"] == who and line["text"] == event["text"]:
                        self.rows[index] = line, True
                        break

    def visible(self):
        return [row for row, heard in self.rows if heard]


def snapshot(users, chat, with_facing=False):
    players = []
    observers = set()
    visitor = None
    for name, user in users.items():
        view = user.look()
        room = view["room"]["name"]
        x, _, z = view["me"]["position"]
        players.append(dict(name=name, room=room, x=x, z=z,
                            description=view["me"]["description"],
                            portals=[p["name"] for p in view["portals"]]))
        if with_facing:
            backend = user.backend
            dx, _, dz = backend.get_vector(backend.user(), "Direction")
            players[-1]["facing"] = [dx, dz]
        for other in view["people"]:
            if other["name"] == "Visitor" and other.get("connected") and other.get("position"):
                vx, _, vz = other["position"]
                visitor = dict(name="Visitor", room=room, x=vx, z=vz)
        chat.observe(name, room, view["events"], room not in observers)
        observers.add(room)
    if visitor:
        players.append(visitor)
    return dict(status="ready", message="Connected on this PC", players=players, chat=chat.visible())


def dress(session, name):
    # OnConnect can run after login and restore SpriteGeometry over the visible
    # model. Match ProfAppear.vbs and set both fields on every new connection.
    avatar = session.backend.user()
    sprite = "nova.spr" if name == "Alice" else "ember.spr"
    profile = avatar.Profile
    key = profile._get_dispid("KeyValue")
    profile._invoke(key, com.DISPATCH_PROPERTYPUT, ("SpriteGeometry", sprite),
                    named_dispid=com.DISPID_PROPERTYPUT, member_name="KeyValue")
    if Path("resume").exists():
        avatar.GeometryName = sprite
    else:
        avatar.InitializeSpriteGraphics(sprite, -1.5 if name == "Alice" else 1.5,
                                        1.0, 3.0, 0.0, 0.0, -1.0)
    # Login can still deliver the old default.spr after the first round trip.
    # Wait for consecutive matching reads before admitting a viewer. Retrying
    # InitializeSpriteGraphics here would also reset the saved coordinates.
    matches = 0
    for _ in range(20):
        session.backend.world._call_method("Synchronize")
        com.pump_messages()
        stored = profile._invoke(key, com.DISPATCH_PROPERTYGET, ("SpriteGeometry",),
                                 member_name="KeyValue")
        current = avatar.GeometryName
        if stored == current == sprite:
            matches += 1
            if matches == 3:
                return
        else:
            matches = 0
            if stored != sprite:
                profile._invoke(key, com.DISPATCH_PROPERTYPUT, ("SpriteGeometry", sprite),
                                named_dispid=com.DISPID_PROPERTYPUT, member_name="KeyValue")
            if current != sprite:
                avatar.GeometryName = sprite
        time.sleep(.075)
    raise RuntimeError(f"Could not restore {name}'s appearance ({stored}, {current})")


def pending(commands):
    if commands is not None:
        for data in commands.pending():
            yield None, data
    else:
        # The standalone compatibility checker still uses the file protocol.
        for path in sorted(Path.cwd().glob("action-*.json")):
            yield path, take(path)


def play(port, commands=None):
    with ExitStack() as stack:
        users = {}
        saved = Path("worlds") / arrivals.FILE
        returns = arrivals.read(saved.read_bytes()) if saved.exists() else {}
        for name in ("Alice", "Bob"):
            session = Session(ComBackend())
            stack.callback(session.close)
            session.connect(world="RuntimeCheck", user=name, server=f"127.0.0.1:{port}")
            runtime.check_dll("vwsystem.dll")
            runtime.check_dll("vwmm.dll")
            if session.backend._listener is None:
                raise RuntimeError("No native speech listener")
            if Path("openvworlds_view.exe").is_file():
                dress(session, name)
            if name in returns:
                if session.status()["room"] != "Gallery":
                    runtime.visit(session, "ToGallery", "Gallery")
                place(session, *returns[name])
            users[name] = session
        # Only the interactive controller requests the extra fields. Keep
        # original state replies byte-compatible with the standalone checker.
        with_facing = Path("tour-state").is_file()
        marker = Path("walk-origin")
        guarded = (with_facing and marker.is_file()
                   and marker.read_bytes().strip() == action_stream.WALK_VERSION.encode("ascii"))
        chat = Transcript()
        applied = 0
        last = None
        while running() and not Path("leave").exists():
            com.pump_messages()
            flush = False
            # Drain the native event rings between bursts, including repeated
            # chat. A pending flush stays behind all preceding actions.
            for path, data in islice(pending(commands), 64):
                if data["op"] == "flush":
                    count = data.get("count")
                    if count is not None and (type(count) is not int or count != applied):
                        raise RuntimeError("Player command count mismatch")
                    rust_positions = count is not None and data.get("positions") is True
                    flush = True
                    barrier = path
                    break
                else:
                    act(users[data["name"]], data, chat)
                    applied += 1
            update = snapshot(users, chat, with_facing)
            if guarded:
                update["walk_origin"] = action_stream.WALK_VERSION
            state = json.dumps(update, allow_nan=False)
            if flush:
                # Only acknowledge after all earlier commands and the next
                # round trip to the world have completed successfully.
                points = {}
                for name, user in users.items():
                    room = user.status()["room"]
                    if room not in ("Gallery", "Lobby"):
                        raise RuntimeError("Unrecognized return room")
                    if room == "Gallery":
                        backend = user.backend
                        avatar = backend.user()
                        x, _, z = backend.get_vector(avatar, "Position")
                        dx, _, dz = backend.get_vector(avatar, "Direction")
                        points[name] = [x, z, dx, dz]
                if rust_positions:
                    # The supervisor must receive both entries before it can
                    # accept APPLIED, including an explicit Lobby return.
                    for name in users:
                        where = "Lobby"
                        if name in points:
                            where = "Gallery " + " ".join(map(str, points[name]))
                        print(f"OVW/2 POINT {name} {where}", flush=True)
                elif points:
                    data = json.dumps(points, allow_nan=False).encode()
                    arrivals.read(data)
                    saved.write_bytes(data)
                else:
                    saved.unlink(missing_ok=True)
                if count is not None:
                    print(f"OVW/2 APPLIED {applied}", flush=True)
                elif barrier is None:
                    print('{"flushed":true}', flush=True)
                else:
                    barrier.with_suffix(".done").touch()
            if state != last:
                print(state, flush=True)
                last = state
            for _ in range(8):
                com.pump_messages()
                time.sleep(.015)


if __name__ == "__main__":
    require_manifest()
    private = runtime.isolate()
    runtime.com, runtime.ComBackend = com, ComBackend
    role, port = sys.argv[1:]
    if role == "create":
        if Path("openvworlds_view.exe").is_file():
            from scenery import decorate
            runtime.create_world(decorate)
        else:
            runtime.create_world()
    elif role == "restore":
        if Path("openvworlds_view.exe").is_file():
            from scenery import assets
            assets()
    elif role == "serve":
        serve(int(port))
    elif role == "play":
        play(int(port))
    elif role == "play-stream":
        play(int(port), action_stream.Commands(sys.stdin.fileno()))
    else:
        raise ValueError(role)
