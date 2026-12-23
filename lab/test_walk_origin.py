"""Player worker checks on the ordered stream, with no world or network."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

here = Path(__file__).resolve().parent
tools = here.parent / "engine/tools"
sys.path[:0] = [str(here), str(tools / "runtimecheck"), str(tools / "agent")]


@unittest.skipUnless(sys.platform == "win32", "The worker imports Windows runtime bindings")
class WalkOrigin(unittest.TestCase):
    def setUp(self):
        import worker
        self.act = worker.act
        self.session = Mock()
        self.position = [1.0, 1.0, 0.01]
        self.heading = [1.0, 0.0, 0.0]
        self.session.backend.get_vector.side_effect = (
            lambda who, prop: self.position if prop == "Position" else self.heading)
        self.status = dict(connected=True, user="Bob", room="Lobby")
        self.session.status.return_value = self.status
        self.pose = ["Lobby", 1.0, 0.01, 1.0, 0.0]
        self.step = dict(op="step", name="Bob", dx=1, dz=0, origin=self.pose)
        self.portal = dict(op="portal", name="Bob", door="ToGallery", origin=self.pose)

    def test_older_pose_has_no_effect_after_map_portal_or_walk(self):
        with patch("worker.runtime.visit") as visit:
            # The map portal gets to the worker first. The viewer was in Lobby.
            self.act(self.session, dict(op="portal", name="Bob", door="ToGallery"), None)
            visit.assert_called_once()
            self.status["room"] = "Gallery"
            self.act(self.session, self.step, None)
            self.session.walk_to.assert_not_called()
            # Still in Lobby, but a map command has already moved the avatar.
            self.status["room"] = "Lobby"
            self.position[0] = -1.
            self.act(self.session, self.portal, None)
            self.act(self.session, self.step, None)
            visit.assert_called_once()
            self.session.walk_to.assert_not_called()
            # Map key repeats keep stepping from the actual position.
            self.act(self.session, dict(op="step", name="Bob", dx=0, dz=-1), None)
            self.session.walk_to.assert_called_once_with(-1., -.49)

    def test_orientation_identity_and_connection_must_match(self):
        with patch("worker.runtime.visit") as visit:
            self.heading[:] = [0., 0., -1.]
            self.act(self.session, self.step, None)
            self.act(self.session, self.portal, None)
            self.heading[:] = [1., 0., 0.]
            self.status["user"] = "Alice"
            self.act(self.session, self.step, None)
            self.status.update(connected=False, user="Bob")
            self.act(self.session, self.step, None)
            self.session.walk_to.assert_not_called()
            visit.assert_not_called()

    def test_matching_pose_handles_roundoff_and_allows_the_current_action(self):
        self.position[2] = .00999999977
        self.act(self.session, self.step, None)
        self.session.walk_to.assert_called_once_with(1.5, self.position[2])
        with patch("worker.runtime.visit") as visit:
            self.act(self.session, self.portal, None)
            visit.assert_called_once_with(self.session, "ToGallery", "Gallery")

    def test_guard_only_on_walk_steps_and_portals(self):
        with self.assertRaises(ValueError):
            self.act(self.session, dict(op="profile", name="Bob", text="x", origin=self.pose), None)
        self.session.set_property.assert_not_called()
        self.act(self.session, dict(op="profile", name="Bob", text="unchanged"), None)
        self.session.set_property.assert_called_once_with(None, "Description", "unchanged")


if __name__ == "__main__":
    unittest.main()
