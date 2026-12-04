"""M3 interface. Pass M1 commands and an M2 state snapshot to execute()."""
from threading import RLock
from time import perf_counter
import math

from .arena_mapping import coordinates

# Limited demo deck. Extend with team-verified costs for your selected deck.
COSTS = {
    "Valkyrie": 4,
    "Fireball": 4,
    "Knight": 3,
    "Archers": 3,
    "Mini P.E.K.K.A.": 4,
    "Minions": 3,
    "Arrows": 3,
    "Giant": 5,
    "Musketeer": 4
}


class Simulator:
    """Records deployments in a local arena. No device input is sent."""

    def __init__(self):
        self.deployments = []

    def deploy(self, card, slot, position):
        self.deployments.append({"card": card, "slot": slot, "position": position})


class ActionEngine:
    def __init__(self, backend=None, costs=None):
        self.backend = backend if backend is not None else Simulator()
        self.costs = dict(COSTS if costs is None else costs)
        self.lock = RLock()

    def execute(self, commands, state):
        """Return ordered results. Stop a sequence on its first failed command.

        State hand order MUST match screen slots from left to right.
        Used slots stay unavailable until the next fresh M2 snapshot.
        Caller owns snapshot freshness and must avoid duplicate submissions.
        """
        if isinstance(commands, dict):
            commands = [commands]
        if not isinstance(commands, list):
            raise ValueError("Commands must be a dictionary or ordered list")
        if not isinstance(state, dict):
            raise ValueError("State must be a dictionary")
        hand = state.get("hand")
        elixir = state.get("elixir")
        if not isinstance(hand, list) or len(hand) != 4 or not all(isinstance(c, str) for c in hand):
            raise ValueError("State hand must contain four card names in slot order")
        if isinstance(elixir, bool) or not isinstance(elixir, (int, float)) or not math.isfinite(elixir) or not 0 <= elixir <= 10:
            raise ValueError("Elixir must be a finite number from 0 to 10")
        with self.lock:
            available = list(hand)
            results = []
            stopped = False
            for command in commands:
                start = perf_counter()
                card = command.get("card") if isinstance(command, dict) else None
                result = {"card": card, "status": "failed"}
                try:
                    if stopped:
                        result["status"] = "skipped"
                        raise ValueError("Previous command failed")
                    if not isinstance(command, dict) or command.get("action") != "deploy":
                        raise ValueError("Expected a deploy command")
                    if not isinstance(card, str) or card not in self.costs:
                        raise ValueError("Unknown card cost")
                    location = command.get("location")
                    if not isinstance(location, str):
                        raise ValueError("Location is required")
                    position = coordinates(location)
                    if card not in available:
                        raise ValueError("Card unavailable in the current hand")
                    cost = self.costs[card]
                    if not isinstance(cost, (int, float)) or not math.isfinite(cost) or not 0 <= cost <= 10:
                        raise ValueError("Invalid configured card cost")
                    if elixir < cost:
                        raise ValueError("Insufficient elixir")
                    slot = available.index(card)
                    self.backend.deploy(card, slot, position)
                    elixir -= cost
                    available[slot] = None
                    result.update(status="success", slot=slot, position=list(position), remaining_elixir=elixir)
                except Exception as error:
                    result["reason"] = str(error)
                    stopped = True
                result["latency_ms"] = round((perf_counter() - start) * 1000, 3)
                results.append(result)
            return results
