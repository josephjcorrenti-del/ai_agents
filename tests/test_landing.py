import unittest

from minecraft_interface.player import verify


def step(x, z, y=64):
    """A step down to the west, ending at the given position."""
    before = dict(position=[-78.5, 65, -700.5], health=20, hunger=20, inventory=[])
    after = dict(before, position=[x, y, z])
    return verify(dict(action="down", direction="west"), [
        dict(event="login"), dict(event="ready", dimension="overworld", state=before),
        dict(event="end", result=dict(movement=dict(change=-1), state=after))])


class LandingTests(unittest.TestCase):
    def test_accepts_every_landing_the_adapter_accepts(self):
        self.assertTrue(step(-79.6985, -700.5077))  # Seen live, 0.1987 from the middle.
        self.assertTrue(step(-79.69, -700.69))

    def test_refuses_a_body_outside_the_landing_block(self):
        self.assertFalse(step(-79.75, -700.5))
        self.assertFalse(step(-79.5, -700.5, 65))


if __name__ == "__main__":
    unittest.main()
