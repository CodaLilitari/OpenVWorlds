"""V2 controller receipts and room chat, without starting Rust, COM, or Tk."""
import io
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

here = Path(__file__).resolve().parent
tools = here.parent / "engine/tools"
sys.path[:0] = [str(here), str(tools / "runtimecheck"), str(tools / "agent")]
from session_pipe import Replies, SessionPipe, finish_viewer, world_action


class WorldActions(unittest.TestCase):
    def test_walk_viewer_origin_reaches_typed_commands_only_on_steps_and_portals(self):
        pose = ["Gallery", -2.5, 3, 0, -1]
        for args,expected in [
            (dict(op="step", dx=-1, dz=0), b"STEP Left"),
            (dict(op="portal", door="ToLobby"), b"PORTAL ToLobby"),
        ]:
            self.assertEqual(world_action(dict(name="Bob", origin=pose, **args)),
                             b"OVW/2 ACT Bob " + expected + b" IF Gallery -2.5 3 0 -1")
        for invalid in (None, pose[:3], ["Lobby", 0, 0, 0, 0], ["Lobby", True, 0, 0, -1],
                        ["Gallery", 0, float("nan"), 0, -1], ["unknown", 0, 0, 0, -1]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                world_action(dict(name="Alice", op="step", dx=0, dz=1, origin=invalid))
        with self.assertRaises(ValueError):
            world_action(dict(name="Alice", op="say", text="hi", origin=pose))

    def test_single_line_and_round_trip(self):
        for text in ("", ' "🌅"\\\r\n雪 ', "✨" * 400):
            record = world_action(dict(name="Alice", op="profile", text=text))
            prefix = b"OVW/2 ACT Alice PROFILE "
            self.assertTrue(record.startswith(prefix))
            self.assertTrue(record.isascii())
            self.assertNotIn(b"\n", record)
            self.assertEqual(bytes.fromhex(record[len(prefix):].decode()).decode(), text)

    def test_known_actions(self):
        for op, args, suffix in [
            ("portal", dict(door="ToLobby"), b"PORTAL ToLobby"),
            ("step", dict(dx=-1, dz=0), b"STEP Left"),
            ("step", dict(dx=0, dz=1), b"STEP Up"),
            ("walk", dict(x=-3.25, z=1), b"WALK -3.25 1"),
        ]:
            self.assertEqual(world_action(dict(name="Bob", op=op, **args)),
                             b"OVW/2 ACT Bob " + suffix)

    def test_invalid_actions(self):
        for action in [
            dict(op="step", dx=0, dz=0), dict(op="step", dx=True, dz=0),
            dict(op="step", dx=1, dz=-1), dict(op="walk", x=9, z=0),
            dict(op="walk", x=float("nan"), z=0), dict(op="portal", door="Lobby"),
            dict(op="say", text="A" * 401), dict(op="profile", text="a\0b"),
            dict(op="step", dx=0, dz=2), dict(op="quit"),
        ]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                world_action(dict(name="Bob", **action))
        with self.assertRaises(ValueError):
            world_action(dict(name="Visitor", op="say", text="Hi"))



def state():
    return dict(status="ready", message="Connected on this PC", players=[
        dict(name="Alice", room="Lobby", x=-1.5, z=3, description="", portals=["ToGallery"]),
        dict(name="Bob", room="Gallery", x=1.5, z=3, description="Hi!", portals=["ToLobby"]),
    ], chat=[dict(who="Alice", room="Lobby", text="🌅\nOVW/2 FLUSHED 2")])


def frame(update):
    return b"OVW/2 STATE " + json.dumps(update).encode("ascii") + b"\n"


class ReplyTests(unittest.TestCase):
    def setUp(self):
        self.updates = []
        self.reply = Replies(self.updates.append)

    def ready(self):
        self.reply.receive(b"OVW/2 READY 65535\r\n")
        self.assertEqual(self.reply.port, 65535)
        self.assertFalse(self.reply.connected)

    def reject(self, *records):
        for record in records:
            with self.subTest(record=record), self.assertRaises(ValueError):
                self.reply.receive(record)

    def test_startup_requires_complete_v2_ready_with_one_valid_port(self):
        self.reject(b"OVW/1 READY 1000\n", b"OVW/2 READY 123", b"OVW/2 READY 0\n",
                    b"OVW/2 READY 0123\n", b"OVW/2 READY 65536\n", b"OVW/2 READY 1 2\n",
                    frame(state()), b"OVW/2 FLUSHED 0\n", b"OVW/2 CLOSED\n")
        self.assertIsNone(self.reply.port)
        self.assertEqual(self.updates, [])
        self.ready()
        self.reject(b"OVW/2 READY 65535\n")

    def test_state_and_chat_cannot_acknowledge_an_edit(self):
        self.ready()
        self.reply.count = 2
        self.reply.flushing = True
        update = state()
        update["players"].append(dict(name="Visitor", room="Lobby", x=0, z=2))
        self.reply.receive(frame(update))
        self.assertEqual(self.updates, [update])
        self.assertTrue(self.reply.connected)
        self.assertFalse(self.reply.confirmed)
        self.assertFalse(self.reply.done)

    def test_invalid_state_never_reaches_the_gui(self):
        self.ready()
        missing = state()
        del missing["message"]
        bad_player = state()
        del bad_player["players"][0]["portals"]
        duplicate = state()
        duplicate["players"][1]["name"] = "Alice"
        wrong_room = state()
        wrong_room["chat"][0]["room"] = "Unknown"
        invalid = [None, [], {"flushed": True}, missing, bad_player,
                   duplicate, wrong_room,
                   dict(state(), status="error"), dict(state(), players=[]),
                   dict(state(), players=[None, {}]), dict(state(), chat=[{"text": "no room"}])]
        for value in ("zero", True, float("nan"), float("inf")):
            bad_position = state()
            bad_position["players"][1]["x"] = value
            invalid.append(bad_position)
        self.reject(b"OVW/2 STATE {broken}\n", *(frame(update) for update in invalid))
        self.assertEqual(self.updates, [])
        self.assertFalse(self.reply.connected)

    def test_flush_and_stop_must_each_match_once_in_order(self):
        self.ready()
        self.reply.count = 2
        self.reject(b"OVW/2 FLUSHED 2\n", b"OVW/2 STOPPED 2\n")
        self.reply.flushing = True
        self.reject(b"OVW/2 FLUSHED 1\n", b"OVW/2 FLUSHED 02\n", b"OVW/2 STOPPED 2\n")
        self.assertFalse(self.reply.confirmed)
        self.reply.receive(b"OVW/2 FLUSHED 2\r\n")
        self.assertTrue(self.reply.confirmed)
        self.reject(b"OVW/2 FLUSHED 2\n", b"OVW/2 STOPPED 2\n")
        self.reply.closing = True
        self.reject(b"OVW/2 CLOSED\n", b"OVW/2 STOPPED 3\n", b"OVW/2 STOPPED 2")
        self.assertFalse(self.reply.done)
        self.reply.receive(frame(state()))  # Worker can publish a final update after APPLIED.
        self.reply.receive(b"OVW/2 STOPPED 2\n")
        self.assertTrue(self.reply.done)
        self.reject(b"OVW/2 STOPPED 2\n", frame(state()))

    def test_zero_edits_still_require_a_matching_flush_to_save(self):
        self.ready()
        self.reply.flushing = True
        self.reply.receive(b"OVW/2 FLUSHED 0\n")
        self.reply.closing = True
        self.reply.receive(b"OVW/2 STOPPED 0\n")
        self.assertTrue(self.reply.confirmed and self.reply.done)

    def test_cancel_during_startup_does_not_authorize_a_save(self):
        self.reply.closing = True
        self.reply.receive(b"OVW/2 CLOSED\n")
        self.assertTrue(self.reply.done)
        self.assertFalse(self.reply.confirmed)

    def test_error_after_flush_prevents_successful_close(self):
        self.ready()
        self.reply.flushing = True
        self.reply.receive(b"OVW/2 FLUSHED 0\n")
        self.reply.closing = True
        with self.assertRaisesRegex(RuntimeError, "server failed"):
            self.reply.receive(b"OVW/2 ERROR server failed\n")
        self.assertFalse(self.reply.done)

    def test_send_counts_only_framed_commands_and_stops_at_flush(self):
        self.ready()
        pipe = SessionPipe.__new__(SessionPipe)
        pipe.process = SimpleNamespace(stdin=io.BytesIO())
        pipe.replies = self.reply
        action = dict(op="say", name="Bob", text="Hi 🌅\nOVW/2 CLOSE")
        pipe.send(action)
        for invalid in (dict(op="flush"), dict(op="walk", x=float("nan"))):
            with self.assertRaises(ValueError):
                pipe.send(invalid)
        self.reply.flushing = True
        with self.assertRaises(ValueError):
            pipe.send(action)
        self.assertEqual(self.reply.count, 1)
        self.assertEqual(pipe.process.stdin.getvalue(), b"OVW/2 DO " + json.dumps(action).encode("ascii") + b"\n")

    def test_walk_origin_survives_both_session_routes_as_one_ordered_action(self):
        action = dict(op="portal", name="Alice", door="ToGallery", origin=["Lobby", 1, 2, 0, -1])
        for typed in (True, False):
            pipe = SessionPipe.__new__(SessionPipe)
            pipe.world = typed
            pipe.process = SimpleNamespace(stdin=io.BytesIO())
            pipe.replies = Replies(self.updates.append)
            pipe.send(action)
            line = pipe.process.stdin.getvalue()
            self.assertEqual(pipe.replies.count, 1)
            if typed:
                self.assertEqual(line, b"OVW/2 ACT Alice PORTAL ToGallery IF Lobby 1 2 0 -1\n")
            else:
                self.assertTrue(line.startswith(b"OVW/2 DO "))
                self.assertEqual(json.loads(line[9:]), action)

    def test_viewer_must_leave_before_closing_server(self):
        for timeout in (False, True):
            pipe = SessionPipe.__new__(SessionPipe)
            pipe.replies = Replies(self.updates.append)
            pipe.replies.done = True
            pipe.reader, pipe.process, pipe.error = Mock(), Mock(returncode=0), None
            pipe.process.poll.return_value = None
            pipe.reader.is_alive.return_value = False
            writes = []
            pipe.process.stdin.write.side_effect = writes.append

            def finish():
                self.assertEqual(writes, [b"OVW/2 CLOSE-VIEW\n"])
                if timeout:
                    raise RuntimeError("viewer timeout")

            if timeout:
                with self.assertRaisesRegex(RuntimeError, "viewer timeout"):
                    pipe.close(finish)
                self.assertEqual(len(writes), 1)
            else:
                pipe.close(finish)
                self.assertEqual(writes[-1], b"OVW/2 VIEW-CLOSED\n")
            pipe.process.stdin.close.assert_called_once()
            pipe.process.wait.assert_called_once()

    def test_failed_viewer_cannot_confirm_shutdown(self):
        pipe = SessionPipe.__new__(SessionPipe)
        pipe.replies = self.reply
        pipe.process = Mock()
        pipe.process.poll.return_value = None
        viewer = Mock()
        viewer.wait.return_value = 17
        with self.assertRaisesRegex(RuntimeError, "3D view.*17.*No new copy"):
            pipe.close(lambda: finish_viewer(viewer, Mock()))
        pipe.process.stdin.write.assert_called_once_with(b"OVW/2 CLOSE-VIEW\n")
        pipe.process.stdin.close.assert_called_once()
        pipe.process.wait.assert_called_once()
        viewer.kill.assert_not_called()

    def test_viewer_timeout_records_signal_before_cleanup(self):
        for marker_error, expected in ((None, "signal was present"),
                                       (FileNotFoundError(), "signal was missing"),
                                       (PermissionError(), "could not check")):
            with self.subTest(expected=expected):
                viewer, marker = Mock(), Mock()
                viewer.wait.side_effect = [subprocess.TimeoutExpired("viewer", 6), 1]
                marker.stat.side_effect = marker_error
                viewer.kill.side_effect = lambda: marker.stat.assert_called_once()
                with self.assertRaisesRegex(RuntimeError, "6 seconds.*" + expected + ".*No new copy"):
                    finish_viewer(viewer, marker)
                viewer.kill.assert_called_once()
                self.assertEqual([c.args for c in viewer.wait.call_args_list], [(6,), (5,)])

    def test_clean_viewer_release_needs_no_forced_cleanup(self):
        viewer, marker = Mock(), Mock()
        viewer.wait.return_value = 0
        finish_viewer(viewer, marker)
        viewer.wait.assert_called_once_with(6)
        viewer.kill.assert_not_called()
        marker.stat.assert_not_called()

    def test_shutdown_checks_exit_and_entire_reply_stream(self):
        stopped = b"OVW/2 STOPPED 0\n"
        for output, exit_code, failure in ((stopped, 0, None), (stopped, 1, RuntimeError),
                                           (b"", 0, RuntimeError), (stopped * 2, 0, ValueError)):
            with self.subTest(output=output, exit_code=exit_code):
                pipe = SessionPipe.__new__(SessionPipe)
                pipe.error = None
                pipe.replies = Replies(self.updates.append)
                pipe.replies.receive(b"OVW/2 READY 1234\n")
                pipe.replies.receive(frame(state()))
                pipe.replies.flushing = True
                pipe.replies.receive(b"OVW/2 FLUSHED 0\n")
                pipe.process = Mock(stdout=io.BytesIO(output), returncode=exit_code)
                pipe.process.poll.return_value = None
                pipe.reader = Mock()
                pipe.reader.is_alive.return_value = False
                # Consume the last records after CLOSE, before the reader join returns.
                pipe.reader.join.side_effect = lambda timeout: pipe._read()
                if failure:
                    with self.assertRaises(failure):
                        pipe.close()
                else:
                    pipe.close()
                pipe.process.stdin.write.assert_called_once_with(b"OVW/2 CLOSE\n")


def said(who, text):
    return dict(kind="said", who=who, text=text)


@unittest.skipUnless(sys.platform == "win32", "The worker imports Windows runtime bindings")
class WorkerTests(unittest.TestCase):
    def setUp(self):
        import worker
        self.worker = worker
        self.chat = worker.Transcript()

    def test_out_of_order_observers_preserve_submission_order_and_original_room(self):
        bob = Mock()
        bob.status.side_effect = [{"room": "Lobby"}, {"room": "Gallery"}]
        self.worker.act(bob, dict(op="say", name="Bob", text="before"), self.chat)
        self.chat.submitted("Alice", "reply", "Lobby")
        self.worker.act(bob, dict(op="say", name="Bob", text="after"), self.chat)
        self.assertEqual(self.chat.visible(), [])
        self.chat.observe("Alice", "Lobby", [said("Bob", "before"), said("Alice", "reply")], True)
        self.assertEqual(self.chat.visible(), [dict(who="Alice", text="reply", room="Lobby")])
        self.chat.observe("Bob", "Gallery", [said("Bob", "before"), said("Bob", "after")], True)
        self.assertEqual(self.chat.visible(), [
            dict(who="Bob", text="before", room="Lobby"),
            dict(who="Alice", text="reply", room="Lobby"),
            dict(who="Bob", text="after", room="Gallery")])

    def test_repeated_lines_match_one_self_echo_each_across_rooms(self):
        for room in ("Lobby", "Gallery"):
            self.chat.submitted("Bob", "again", room)
        echo = said("Bob", "again")
        self.chat.observe("Alice", "Lobby", [echo], True)
        self.chat.observe("Bob", "Gallery", [dict(echo, kind="whisper")], True)
        self.assertEqual(self.chat.visible(), [])
        self.chat.observe("Bob", "Gallery", [echo], True)
        self.assertEqual([r["room"] for r in self.chat.visible()], ["Lobby"])
        self.chat.observe("Bob", "Gallery", [echo, echo], True)
        self.assertEqual([r["room"] for r in self.chat.visible()], ["Lobby", "Gallery"])

    def test_snapshot_counts_visitor_speech_once_per_room(self):
        def player(room, text):
            view = dict(room=dict(name=room), me=dict(position=[1, 1, 3], description=""),
                        people=[], portals=[], events=[said("Visitor", text)])
            return SimpleNamespace(look=lambda: view)

        users = dict(Alice=player("Lobby", "one"), Bob=player("Lobby", "one"))
        snap = self.worker.snapshot(users, self.chat)
        self.assertEqual(snap["chat"], [dict(who="Visitor", text="one", room="Lobby")])
        users = dict(Alice=player("Lobby", "two"), Bob=player("Gallery", "three"))
        snap = self.worker.snapshot(users, self.chat)
        self.assertEqual([(r["text"], r["room"]) for r in snap["chat"]],
                         [("one", "Lobby"), ("two", "Lobby"), ("three", "Gallery")])

    def test_transcript_keeps_latest_hundred_rows(self):
        for i in range(105):
            self.chat.submitted("Alice", str(i), "Lobby")
            self.chat.observe("Alice", "Lobby", [said("Alice", str(i))], True)
        self.assertEqual([r["text"] for r in self.chat.visible()], [str(i) for i in range(5, 105)])

    def test_delayed_echo_for_clipped_message_cannot_confirm_later_room(self):
        for _ in range(2):
            self.chat.submitted("Alice", "same", "Lobby")
        for i in range(98):
            self.chat.submitted("Bob", str(i), "Lobby")
        self.chat.submitted("Bob", "same", "Lobby")
        self.chat.submitted("Alice", "same", "Gallery")
        # Alice's first two echoes belong to clipped Lobby lines. Bob's is independent.
        bob = dict(who="Bob", text="same", room="Lobby")
        self.chat.observe("Bob", "Lobby", [said("Bob", "same")], True)
        for _ in range(2):
            self.chat.observe("Alice", "Gallery", [said("Alice", "same")], True)
            self.assertEqual(self.chat.visible(), [bob])
        self.chat.observe("Alice", "Gallery", [said("Alice", "same")], True)
        self.assertEqual(self.chat.visible(), [bob, dict(who="Alice", text="same", room="Gallery")])

    def test_invalid_walk_cannot_be_counted_as_applied(self):
        person = Mock()
        for x, z in ((8.01, 0), (0, -8.01), (float("nan"), 1), (0, float("inf"))):
            with self.subTest(x=x, z=z), self.assertRaises(ValueError):
                self.worker.act(person, dict(op="walk", x=x, z=z), self.chat)
        person.walk_to.assert_not_called()
        self.worker.act(person, dict(op="walk", x=8, z=-8), self.chat)
        person.walk_to.assert_called_once_with(8, -8)


if __name__ == "__main__":
    unittest.main()
