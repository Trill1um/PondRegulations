"""
GameState: Central authority for all game data.
Only GameEngine may mutate this.
"""

import time

from app.game.organisms import AquaticOrganism


class GameState:
    """
    Central authority for all game data.
    Only GameEngine may mutate this class.
    """

    def __init__(self):
        # Primary storage: ID → organism
        self.organisms: dict[int, "AquaticOrganism"] = {}

        # Secondary indexes (fast group queries)
        self.organisms_by_group: dict[str, set[int]] = {
            "plankton": set(),
            "nekton": set(),
            "benthos": set(),
        }

        # Dead organisms that can be scavenged
        self.dead_organisms: dict[int, "AquaticOrganism"] = {}

        # Group shared energy (scoring)
        self.shared_total_energy: dict[str, float] = {
            "plankton": 0.0,
            "nekton": 0.0,
            "benthos": 0.0,
        }

        # Reproduction matching queue: species → waiting organism IDs
        self.aqua_tinder_queue: dict[str, list[int]] = {}

        # ID management
        self.next_organism_id: int = 1

        # Game timing
        self.start_time: float = time.time()
        self.is_active: bool = True

        # World bounds
        self.world_width: float = 1000.0
        self.world_height: float = 1000.0

        # Tick counter
        self.tick: int = 0

        # Player tracking for respawn system
        # waiting_players_by_group: players waiting for organism after death
        self.waiting_players_by_group: dict[str, list] = {
            "plankton": [],
            "nekton": [],
            "benthos": [],
        }
        # players_by_group: all players assigned to each group (for extinction detection)
        self.players_by_group: dict[str, set] = {
            "plankton": set(),
            "nekton": set(),
            "benthos": set(),
        }

    def reset(self):
        """Reset game state for a new round."""
        self.__init__()

    def serialize(self) -> dict:
        """
        Serialize game state for WebSocket broadcast.
        """
        elapsed = time.time() - self.start_time
        time_remaining = max(0, 300 - elapsed)

        organisms_data = []
        for org in self.organisms.values():
            organisms_data.append({
                "id": org.id,
                "x": org.x,
                "y": org.y,
                "size": org.size,
                "energy": org.energy,
                "group": org.group_belonging,
                "species": org.species,
                "alive": org.alive,
            })

        return {
            "tick": self.tick,
            "time_elapsed": elapsed,
            "time_remaining": time_remaining,
            "organisms": organisms_data,
            "shared_energy": self.shared_total_energy.copy(),
            "is_active": self.is_active,
        }

    def get_available_bot(self, group: str) -> "AquaticOrganism | None":
        """
        Find first unclaimed bot organism in a group.
        A bot is any alive organism with no controller.
        """
        for org_id in self.organisms_by_group[group]:
            org = self.organisms[org_id]
            if org.alive and org.controller is None:
                return org
        return None

    def add_waiting_player(self, player, group: str):
        """
        Add a player to the waiting queue for a group.
        Called when their organism dies and no bots are available.
        """
        if player not in self.waiting_players_by_group[group]:
            self.waiting_players_by_group[group].append(player)

    def pop_waiting_player(self, group: str):
        """
        Remove and return the first waiting player for a group (FIFO).
        Called when a new organism is spawned.
        """
        if self.waiting_players_by_group[group]:
            return self.waiting_players_by_group[group].pop(0)
        return None
    
