"""Deterministic Lab pipe tests. Native launch is covered by the desktop checks."""
import io
import json
import queue
import subprocess
import unittest
import time
from unittest.mock import Mock, patch

from live_walk import LiveWalk, encode, pump, dispatch_move, read_moves
from tour import Tour


class Capture(io.BytesIO):
    def close(self):
        self.saved = self.getvalue()
        super().close()


class PipeTests(unittest.TestCase):
    def setUp(self):
        self.pair = [["Lobby", 1, 3, 0, -1], ["Gallery", -2, 3, 1, 0]]
        self.walk = LiveWalk(None)
        self.walk.process = Mock()
        self.walk.thread = Mock()
        self.walk.pending = queue.Queue(maxsize=1)

    def test_lag_drops_intermediate_positions(self):
        self.walk.observe(self.pair)
        for i in range(1000):
            self.pair[1][1] = (i % 15)-7
            self.walk.observe(self.pair)
        self.assertEqual(json.loads(self.walk.pending.get_nowait()), self.pair)
        self.walk.observe(self.pair)
        self.assertTrue(self.walk.pending.empty())
        self.pair[1][3] = -1
        self.walk.observe(self.pair)
        self.assertEqual(json.loads(self.walk.pending.get_nowait()), self.pair)

    def test_header_and_only_movement_data(self):
        people = [dict(name=name, room="Lobby", x=0, z=2, facing=[0,-1],
                       description="Private", chat="Hello") for name in ("Visitor","Bob","Alice")]
        t = Tour()
        t.observe(people)
        out = Capture()
        q = queue.Queue()
        q.put(encode(self.pair))
        q.put(None)
        pump(out, b'{"parts":[]}', encode(t.steps[-1][1]), q)
        self.assertTrue(out.closed)
        lines = out.saved.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[:2], [b"OVW-LIVE/1", b'{"parts":[]}'])
        self.assertEqual(json.loads(lines[2]), [["Lobby", 0, 2, 0, -1]] * 2)
        self.assertEqual(json.loads(lines[3]), self.pair)

    def test_user_close_and_repeated_shutdown(self):
        proc = self.walk.process
        proc.poll.return_value = 0
        q = self.walk.pending
        self.walk.observe(self.pair)
        self.assertEqual(self.walk.poll(), 0)
        self.assertIsNone(q.get_nowait())
        self.walk.close()
        self.assertIsNone(self.walk.process)
        self.assertIsNone(self.walk.poll())
        proc.kill.assert_not_called()

    def test_busy_child_cleanup(self):
        proc = self.walk.process
        proc.wait.side_effect = [subprocess.TimeoutExpired('walk', 0.6), 1]
        self.walk.close()
        proc.kill.assert_called_once()
        self.assertIsNone(self.walk.process)

    def test_pipe_closed_during_launch(self):
        out = Capture()
        out.close()
        pump(out, b'{}', encode(self.pair), queue.Queue())

    def test_missing_viewer_keeps_lab_optional(self):
        walk = LiveWalk(None)
        with self.assertRaises(FileNotFoundError):
            walk.open(None, self.pair)
        self.assertIsNone(walk.process)


    def test_only_matching_worker_enables_movement(self):
        for version in (None, "OVW-MOVE/1", "OVW-MOVE/2"):
            with self.subTest(version=version), patch("live_walk.subprocess.Popen") as launch, \
                    patch("live_walk.threading.Thread"):
                walk = LiveWalk("kit/runtime")
                walk.available = Mock(return_value=True)
                design = Mock()
                design.dumps.return_value = "{}"
                walk.open(design, self.pair, version)
                active = version == "OVW-MOVE/2"
                args = [walk.binary, "--live"] + (["--guard-move"] if active else [])
                self.assertEqual(launch.call_args.args[0], args)
                self.assertEqual(walk.inbox is not None, active)
                self.assertEqual(walk.reader is not None, active)
                self.assertEqual(launch.call_args.kwargs["stdout"],
                                 subprocess.PIPE if active else subprocess.DEVNULL)
                walk.close()
                self.assertIsNone(walk.inbox)

    def move(self, line, people=None, *, stale=False):
        if people is None:
            people = [dict(name="Bob", room="Gallery", x=-2., z=3., facing=[1., 0.], portals=["ToLobby"])]
        inbox = queue.Queue(maxsize=1)
        read_moves(io.BytesIO(line), inbox)
        if stale:
            _, fields = inbox.get_nowait()
            inbox.put((time.monotonic() - 5, fields))
        send = Mock()
        self.assertEqual(dispatch_move(inbox, people, send), send.called)
        self.assertTrue(inbox.empty())
        return send

    def test_movement_uses_requested_player_and_map_step(self):
        self.move(b"OVW-MOVE/2 Bob Gallery -2 3 1 0 Down\n").assert_called_once_with(
            "step", "Bob", dx=0, dz=-1, origin=self.pair[1])
        self.move(b"OVW-MOVE/2 Alice Lobby 0.33333334 0 0 -1 Right\n",
                  [dict(name="Alice", room="Lobby", x=1/3, z=0, facing=[0, -1])]).assert_called_once_with(
            "step", "Alice", dx=1, dz=0, origin=["Lobby", 0.33333334, 0, 0, -1])

    def test_portal_requires_current_door(self):
        key = b"OVW-MOVE/2 Bob Gallery -2 3 1 0 Portal\n"
        self.move(key).assert_called_once_with("portal", "Bob", door="ToLobby", origin=self.pair[1])
        self.move(key, [dict(name="Bob", room="Gallery", x=-2, z=3, facing=[1, 0],
                             portals=["ToGallery"])]).assert_not_called()

    def test_rejects_stale_input_and_changed_or_missing_actor(self):
        key = b"OVW-MOVE/2 Bob Gallery -2 3 1 0 Left\n"
        self.move(key, stale=True).assert_not_called()
        self.move(key, []).assert_not_called()
        self.move(key.replace(b"Gallery", b"Lobby")).assert_not_called()
        self.move(key.replace(b"-2", b"1")).assert_not_called()
        self.move(key.replace(b"3 ", b"2 ")).assert_not_called()
        self.move(key.replace(b"1 0 ", b"0 1 ")).assert_not_called()
        self.move(key, [dict(name="Bob", room="Gallery", x=-2, z=3)]).assert_not_called()

    def test_movement_rejects_other_operations_or_invalid_lines(self):
        key = b"OVW-MOVE/2 Bob Gallery -2 3 1 0 Left\n"
        for data in (key[:-1], key.replace(b"Bob", b"Visitor"), key.replace(b"Left", b"Say"),
                     key.replace(b"Left", b"Profile"), key.replace(b"/2", b"/1"),
                     b"OVW-MOVE/1 Bob Gallery -2 3 Left\n", key.replace(b"1 0 ", b"0 0 "),
                     key.replace(b"-2", b"NaN"), key.replace(b"Left", b"Left Right"),
                     b"X" * 290 + key):
            self.move(data).assert_not_called()

    def test_burst_cannot_queue_a_walk(self):
        key = b"OVW-MOVE/2 Bob Gallery -2 3 1 0 Left\n"
        self.move(key * 500).assert_called_once_with("step", "Bob", dx=-1, dz=0, origin=self.pair[1])

    def test_exit_discards_old_moves(self):
        self.walk.inbox = queue.Queue(maxsize=1)
        read_moves(io.BytesIO(b"OVW-MOVE/2 Bob Gallery -2 3 1 0 Left\n"), self.walk.inbox)
        self.walk.reader = Mock()
        self.walk.process.poll.return_value = 0
        self.assertFalse(self.walk.dispatch([], Mock()))
        self.assertEqual(self.walk.poll(), 0)
        self.assertIsNone(self.walk.inbox)
        self.assertIsNone(self.walk.reader)


if __name__ == "__main__":
    unittest.main()
