"""Lab session recorder regression tests. No native runtime required."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from tour import Tour


class Design:
    def dumps(self):
        return '{"version":2,"parts":[]}'


class Tours(unittest.TestCase):
    def setUp(self):
        self.t = Tour()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.alice = dict(name="Alice", room="Lobby", x=1, z=-1, facing=[0, -1], profile="private")
        self.people = [dict(name="Visitor"), dict(self.alice, name="Bob", x=-2), self.alice]

    def test_requires_both_valid_positions_and_facing(self):
        for fields in [dict(facing=None), dict(facing=[0, 0]), dict(facing=[0, 1, 0]),
                       dict(name="Other"), dict(room="Home"), dict(x=9), dict(z=True),
                       dict(x=float('nan')), dict(z=float('inf'))]:
            self.t.observe(self.people[:2] + [dict(self.alice, **fields)])
        with self.assertRaises(ValueError):
            self.t.save(Design(), self.folder)
        self.assertEqual([], list(self.folder.iterdir()))

    @patch('tour.time.monotonic_ns', return_value=7000000)
    def test_facing_room_time_privacy(self, clock):
        self.t.observe(self.people)
        self.t.observe(self.people[::-1])
        self.alice['facing'] = [1, 0]
        self.t.observe(self.people)
        self.alice.update(room='Gallery', z=3)
        clock.return_value += 9000000
        self.t.observe(self.people)
        path = self.t.save(Design(), self.folder)
        self.assertEqual(path.parent, self.folder/'Tours')
        self.assertEqual(path.suffix, '.vwtour')
        bob = ['Lobby', -2, -1, 0, -1]
        self.assertEqual(json.loads(path.read_bytes()), dict(version=1, design=json.loads(Design().dumps()),
            frames=[[0, ['Lobby', 1, -1, 0, -1], bob], [1, ['Lobby', 1, -1, 1, 0], bob],
                    [9, ['Gallery', 1, 3, 1, 0], bob]]))

    def test_rolling_limit_and_collision(self):
        for n in range(515):
            self.alice['x'] = n/100
            self.t.observe(self.people)
        with patch('tour.datetime') as dt:
            dt.now.return_value.strftime.return_value = 'same.vwtour'
            path = self.t.save(Design(), self.folder)
            previous = path.read_bytes()
            self.alice['x'] = 0
            self.t.observe(self.people)
            with self.assertRaises(FileExistsError):
                self.t.save(Design(), self.folder)
        self.assertEqual(path.read_bytes(), previous)
        frames = json.loads(previous)['frames']
        self.assertEqual((len(frames), frames[0][0], frames[0][1][1], frames[-1][1][1]), (512, 0, .03, 5.14))


if __name__ == '__main__':
    unittest.main()
