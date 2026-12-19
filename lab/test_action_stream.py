"""Exercise real pipes and command framing without a world or a GUI."""
from contextlib import contextmanager
import json
import os
import unittest

import action_stream


@contextmanager
def channel():
    source, sink = os.pipe()
    with os.fdopen(source, "rb") as reader, os.fdopen(sink, "wb") as writer:
        commands = action_stream.Commands(reader.fileno())
        try:
            yield commands, writer
        finally:
            writer.close()
            commands.reader.join(4)
            if commands.reader.is_alive():
                raise TimeoutError("Pipe reader did not stop at EOF")


class StreamTests(unittest.TestCase):
    def test_burst_keeps_order_before_save(self):
        rows = [{"op": "say", "name": "Bob", "text": f"{i} 🌅\nこんにちは"}
                for i in range(125)]
        rows += [{"op": "profile", "name": "Alice", "text": "last edit"}, {"op": "flush"}]
        with channel() as (commands, writer):
            for row in rows:
                action_stream.send(writer, row)
        self.assertEqual(list(commands.pending()), rows)
        self.assertEqual(list(commands.pending()), [])

    def test_fragmented_command_does_not_block_the_world(self):
        with channel() as (commands, writer):
            writer.write(b'{"op":"wa')
            writer.flush()
            self.assertEqual(list(commands.pending()), [])
            writer.write(b'lk"}\n')
        self.assertEqual(list(commands.pending()), [{"op": "walk"}])

    def test_incomplete_action_cannot_acknowledge_save(self):
        with channel() as (commands, writer):
            writer.write(b'{"op":"flush"}')
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            list(commands.pending())

    def test_malformed_action_stops_before_flush(self):
        with channel() as (commands, writer):
            writer.write(b'{"op":}\n{"op":"flush"}\n')
        with self.assertRaises(json.JSONDecodeError):
            list(commands.pending())
        self.assertEqual(list(commands.pending()), [])


if __name__ == "__main__":
    unittest.main()
