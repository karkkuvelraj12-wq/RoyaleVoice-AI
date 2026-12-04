import unittest
from controller import ActionEngine


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.engine = ActionEngine()
        self.state = {"elixir": 10, "hand": ["Valkyrie", "Fireball", "Knight", "Archers"]}
        self.command = {"card": "Valkyrie", "location": "middle", "action": "deploy"}

    def test_sequence(self):
        second = dict(self.command, card="Fireball", location="right bridge")
        result = self.engine.execute([self.command, second], self.state)
        self.assertEqual([r["status"] for r in result], ["success", "success"])
        self.assertEqual(result[-1]["remaining_elixir"], 2)
        self.assertEqual(self.state["elixir"], 10)

    def test_insufficient_elixir_stops_sequence(self):
        self.state["elixir"] = 3
        result = self.engine.execute([self.command, self.command], self.state)
        self.assertEqual([r["status"] for r in result], ["failed", "skipped"])
        self.assertEqual(self.engine.backend.deployments, [])

    def test_used_card_unavailable(self):
        result = self.engine.execute([self.command, self.command], self.state)
        self.assertEqual(result[1]["status"], "failed")

    def test_invalid_location(self):
        result = self.engine.execute(dict(self.command, location="unknown"), self.state)
        self.assertEqual(result[0]["status"], "failed")
        self.assertEqual(self.engine.backend.deployments, [])

    def test_invalid_state(self):
        with self.assertRaises(ValueError):
            self.engine.execute(self.command, dict(self.state, elixir=float("nan")))

    def test_backend_failure(self):
        class BrokenBackend:
            def deploy(self, *args):
                raise RuntimeError("Test backend failure")
        result = ActionEngine(BrokenBackend()).execute([self.command, self.command], self.state)
        self.assertEqual([r["status"] for r in result], ["failed", "skipped"])


if __name__ == "__main__":
    unittest.main()
