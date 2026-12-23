import json
import unittest
from minecraft_interface.player import ROOT, validate, verify


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "tests/fixtures/player.json").read_text())
        self.request = dict(action="walk", direction="auto", blocks=5)
        self.result = dict(movement={"direction": "north"}, state={"position": [0, 64, -4.96]})
        self.events = [{"event": "login"}, {"event": "ready", "state": {"position": [0, 64, 0]}},
                       {"event": "end", "result": self.result}]

    def test_config(self):
        validate(self.config)
        for change in ({"password": "x"}, {"version": "26.4.1"}, {"port": 0}):
            with self.assertRaises(ValueError):
                validate(self.config | change)

    def test_movement(self):
        self.assertTrue(verify(self.request, self.events))
        self.assertFalse(verify(self.request | {"direction": "east"}, self.events))

    def test_wrong_position(self):
        self.result["state"]["position"] = [2, 64, -5]
        self.assertFalse(verify(self.request, self.events))

    def test_missing_login(self):
        with self.assertRaises(ValueError):
            verify(self.request, self.events[1:])

    def test_blocked(self):
        self.result["failure"] = "no-clear-route"
        self.assertFalse(verify(self.request, self.events))

    def test_inspect(self):
        self.events[-1]["result"] = {"inspected": True}
        self.assertTrue(verify({"action": "inspect"}, self.events))

    def test_survey_requires_location_and_complete_grid(self):
        self.events[1]["dimension"] = "overworld"
        sample = {"center": [0, 64, 0], "rows": ["." * 11] * 11}
        self.events[-1]["result"] = {"survey": sample}
        request = {"action": "survey"}
        self.assertTrue(verify(request, self.events))
        for change in ({"center": [1, 64, 0]}, {"rows": []}, {"rows": ["x" * 11] * 11}):
            self.events[-1]["result"]["survey"] = sample | change
            self.assertFalse(verify(request, self.events))

    def test_verify_navigation(self):
        request = dict(action="navigate", plan=dict(path=[(0, 0), (0, -1)], y=64))
        self.events[1]["dimension"] = "overworld"
        self.result["movement"] = {"steps": 1}
        self.result["state"]["position"] = [.5, 64, -.51]
        self.assertTrue(verify(request, self.events))
        self.result["state"]["position"] = [.5, 64, -.8]
        self.assertFalse(verify(request, self.events))
        self.result["state"]["position"] = [.5, 64, -.51]
        self.events[1]["dimension"] = "nether"
        self.assertFalse(verify(request, self.events))

    def test_vertical_arrival(self):
        request = dict(action="up", direction="west")
        self.events[1]["state"].update(position=[15.5, 63, -1.5], health=20)
        self.result.update(movement={"change": 1}, state=dict(position=[14.5, 64, -1.5], health=20))
        self.assertTrue(verify(request, self.events))
        self.result["state"]["position"][1] = 63
        self.assertFalse(verify(request, self.events))
