"""
Room: Container for one game session.
One Room = One Game = One GameEngine.
Implements Skills.md Section 15.
"""

import random
import time
from typing import Optional
from app.game.state import GameState
from app.game.engine import GameEngine


class Player:
    """
    Represents a human player in a room.
    From Skills.md Section 15.11.
    """

    def __init__(self, username: str):
        self.username: str = username
        self.total_energy_gained: float = 0.0  # Tracks cumulative energy gained (for leaderboards)
        self.group_selected: Optional[str] = None  # "plankton", "nekton", "benthos"
        self.controlled_organism_id: Optional[int] = None
        self.websocket = None  # FastAPI WebSocket (set on connection)


class Room:
    """
    Container for one game instance.
    One Room = One Game = One GameEngine.
    From Skills.md Section 15.2.
    """

    # Bot count per group (from Skills.md Step 4)
    BOTS_PER_GROUP = 15

    def __init__(self, room_id: str, leader_name: str):
        # Identity
        self.room_id: str = room_id
        self.leader_name: str = leader_name

        # Status control (Skills.md 15.2)
        self.status: str = "LOBBY"  # "LOBBY", "INGAME", "FINISHED"

        # Player management
        self.players: dict[str, Player] = {}

        # Game engine and state
        # Only created when game starts
        self.game_state: Optional[GameState] = None
        self.engine: Optional[GameEngine] = None

        # Background task tracking for cleanup
        self.background_tasks: list = []

        # Metadata
        self.created_at: float = time.time()
        self.started_at: Optional[float] = None
        self.ended_at: Optional[float] = None

    def is_leader(self, username: str) -> bool:
        """Check if a player is the room leader."""
        return username == self.leader_name

    def add_player(self, player: Player) -> bool:
        """
        Add a player to the room.
        Returns True if successful, False if room is full.
        """
        if len(self.players) >= 50:
            return False

        self.players[player.username] = player
        return True

    def remove_player(self, username: str) -> bool:
        """
        Remove a player from the room.
        If leader leaves, transfer leadership to the oldest player.
        From Skills.md 15.3.
        """
        if username not in self.players:
            return False

        self.players.pop(username)

        # If leader left and players remain, reassign leadership
        if self.is_leader(username):
            if self.players:
                # Transfer to first remaining player (simplest approach)
                self.leader_name = next(iter(self.players.keys()))
            else:
                # No players left, mark for deletion
                self.status = "EMPTY"

        return True

    def get_player_count(self) -> int:
        """Get the number of players currently in the room."""
        return len(self.players)

    def serialize_lobby(self) -> dict:
        """
        Serialize lobby state for broadcast.
        Sent to all players to show who is in the room.
        """
        return {
            "type": "lobby_update",
            "room_id": self.room_id,
            "leader": self.leader_name,
            "status": self.status,
            "player_count": self.get_player_count(),
            "players": {
                username: {
                    "username": username,
                    "group": player.group_selected or "unassigned",
                }
                for username, player in self.players.items()
            },
            "created_at": self.created_at,
        }


class RoomRegistry:
    """
    Global registry of all active rooms.
    Handles room creation, lookup, and cleanup.
    From Skills.md 15.1-15.2.
    """

    def __init__(self):
        self.rooms: dict[str, Room] = {}

    def generate_room_id(self) -> str:
        """
        Generate a random 6-character room code (A-Z, 0-9).
        Example: PJW92X
        From Skills.md 15.3.
        """
        chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        return "".join(random.choice(chars) for _ in range(6))

    def create_room(self, leader_name: str) -> Room:
        """
        Create a new room with the given leader.
        The leader becomes the first player.
        Returns the created Room.
        From Skills.md 15.3.
        """
        room_id = self.generate_room_id()

        # Ensure uniqueness
        while room_id in self.rooms:
            room_id = self.generate_room_id()

        room = Room(room_id, leader_name)

        # Add leader as first player
        leader_player = Player(leader_name)
        room.add_player(leader_player)

        self.rooms[room_id] = room
        return room

    def get_room(self, room_id: str) -> Optional[Room]:
        """Get a room by ID. Returns None if not found."""
        return self.rooms.get(room_id)

    def delete_room(self, room_id: str) -> bool:
        """Delete a room from the registry."""
        if room_id in self.rooms:
            self.rooms.pop(room_id)
            return True
        return False

    def cleanup_empty_rooms(self):
        """
        Remove rooms that are marked as EMPTY or FINISHED with no players.
        Called periodically to maintain clean state.
        """
        to_delete = [
            room_id
            for room_id, room in self.rooms.items()
            if (room.status == "EMPTY") or (
                room.status == "FINISHED" and room.get_player_count() == 0
            )
        ]
        for room_id in to_delete:
            self.delete_room(room_id)


# Global singleton room registry
# One instance per server, persists for lifetime
room_registry = RoomRegistry()
