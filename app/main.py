"""
FastAPI Application Entry Point
PondRegulations — Multiplayer Aquatic Ecosystem Simulation

Implements Skills.md Sections 1-2, 15 (Room Lifecycle, Lobby, Game Start)
"""

import asyncio
import logging
import random
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints

from app.game.state import GameState
from app.game.engine import GameEngine, Intent
from app.game.organisms import Plankton, Nekton, Benthos
from app.game.manager import OrganismManager
from app.game.room import room_registry, Player, Room

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="[%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("pond.app")


# =============================================================================
# PYDANTIC REQUEST MODELS (Input Validation)
# =============================================================================


class CreateRoomRequest(BaseModel):
    """Pydantic model for POST /create-room request validation."""
    username: Annotated[str, StringConstraints(min_length=1, max_length=50)]


class JoinRoomRequest(BaseModel):
    """Pydantic model for POST /join-room request validation."""
    room_id: Annotated[str, StringConstraints(min_length=6, max_length=6, pattern=r"^[A-Z0-9]{6}$")]
    username: Annotated[str, StringConstraints(min_length=1, max_length=50)]


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager: startup and shutdown hooks.
    """
    # Startup
    logger.info("Starting PondRegulations...")
    logger.info("Room registry initialized. Waiting for players to create/join rooms...")

    yield  # App is running

    # Shutdown
    logger.info("Shutting down...")

    # Stop all active games gracefully
    for room_id, room in list(room_registry.rooms.items()):
        if room.engine and room.engine.running:
            room.engine.running = False
            logger.info(f"Stopped game engine in room {room_id}")


# Create FastAPI app with lifespan
app = FastAPI(
    title="PondRegulations",
    description="Multiplayer Aquatic Ecosystem Simulation",
    version="1.0.0",
    lifespan=lifespan,
)

# Mount static files for frontend
frontend_dir = Path(__file__).parent.parent / "frontend"
if frontend_dir.exists():
    app.mount("/static", StaticFiles(directory=str(frontend_dir)), name="static")
    logger.info(f"Mounted static files from {frontend_dir}")
else:
    logger.warning(f"Frontend directory not found: {frontend_dir}")


# =============================================================================
# FRONTEND & HEALTH ENDPOINTS
# =============================================================================


@app.get("/")
async def serve_frontend():
    """Serve the frontend HTML page."""
    frontend_path = Path(__file__).parent.parent / "frontend" / "index.html"
    if frontend_path.exists():
        return FileResponse(frontend_path)
    else:
        return JSONResponse(
            {"error": "Frontend not found", "message": "The frontend files are not available."},
            status_code=404
        )


# =============================================================================
# HEALTH & DEBUG ENDPOINTS
# =============================================================================


@app.get("/health")
async def health_check():
    """Health check endpoint. Returns server status and room count."""
    return JSONResponse(
        {
            "status": "ok",
            "rooms_active": len(room_registry.rooms),
            "version": "1.0.0",
        }
    )


@app.get("/rooms")
async def list_rooms():
    """Debug endpoint: list all active rooms."""
    rooms_data = [room.serialize_lobby() for room in room_registry.rooms.values()]
    return {
        "count": len(rooms_data),
        "rooms": rooms_data,
    }


# =============================================================================
# ROOM MANAGEMENT ENDPOINTS (Skills.md 15.3-15.4)
# =============================================================================


@app.post("/create-room")
async def create_room(request: CreateRoomRequest):
    """
    POST /create-room

    Create a new game room with the requester as the lobby leader.

    Request:
        {
            "username": "Alice"
        }

    Response:
    {
        "ok": true,
        "room_id": "PJW92X",
        "leader": true,
        "username": "Alice"
    }

    From Skills.md Section 15.3.
    """
    username = request.username

    # Create new room with this player as leader
    room = room_registry.create_room(username)

    logger.info(f"Room created: {room.room_id} (leader: {username})")

    return {
        "ok": True,
        "room_id": room.room_id,
        "leader": True,
        "username": username,
        "join_url": f"ws://localhost:8000/ws/{room.room_id}",
    }


@app.post("/join-room")
async def join_room(request: JoinRoomRequest):
    """
    POST /join-room

    Player attempts to join an existing room.

    Request:
    {
        "room_id": "PJW92X",
        "username": "Bob"
    }

    Response (success):
    {
        "ok": true,
        "room_id": "PJW92X",
        "username": "Bob",
        "leader": false,
        "player_count": 12
    }

    Response (failure):
    {
        "ok": false,
        "reason": "game_in_progress" | "room_not_found" | "room_full"
    }

    From Skills.md Section 15.4.
    """
    room_id = request.room_id.upper()
    username = request.username

    # Step 1: Verify room exists
    room = room_registry.get_room(room_id)
    if not room:
        return JSONResponse(
            {"ok": False, "reason": "room_not_found"},
            status_code=404,
        )

    # Step 2: Check room status (reject if game in progress)
    if room.status == "INGAME":
        return JSONResponse(
            {"ok": False, "reason": "game_in_progress"},
            status_code=409,
        )

    # Step 3: Check room capacity
    if room.get_player_count() >= 50:
        return JSONResponse(
            {"ok": False, "reason": "room_full"},
            status_code=409,
        )

    # Step 4: Add player
    player = Player(username)
    room.add_player(player)

    logger.info(f"Player {username} joined room {room_id}")

    return {
        "ok": True,
        "room_id": room_id,
        "username": username,
        "leader": room.is_leader(username),
        "player_count": room.get_player_count(),
    }


# =============================================================================
# WEBSOCKET ENDPOINT (Skills.md 15.5)
# =============================================================================


@app.websocket("/ws/{room_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str):
    """
    WebSocket endpoint for a specific room.

    Receives intents from clients and broadcasts game state.
    Handles lobby flow and admin commands from the leader.

    From Skills.md Section 15.5-15.9.
    """
    room_id = room_id.upper()

    # Step 1: Verify room exists
    room = room_registry.get_room(room_id)
    if not room:
        await websocket.close(code=4004, reason="room_not_found")
        logger.warning(f"WebSocket attempt to non-existent room: {room_id}")
        return

    # Step 2: Check room status (must be in LOBBY, not INGAME)
    if room.status == "INGAME":
        await websocket.close(code=4003, reason="game_in_progress")
        return

    # Step 3: Accept the WebSocket connection
    await websocket.accept()

    # Step 4: Wait for initial message with username
    try:
        init_msg = await websocket.receive_json()
        username = init_msg.get("username", "").strip()

        if not username:
            await websocket.send_json({"error": "invalid_username"})
            await websocket.close(code=4001, reason="invalid_username")
            return
    except Exception as e:
        logger.error(f"Error receiving init message: {e}")
        await websocket.close(code=1011, reason="error")
        return

    # Step 5: Get or create player in room
    if username not in room.players:
        player = Player(username)
        room.add_player(player)
    else:
        player = room.players[username]

    # Step 6: Store WebSocket connection on player
    player.websocket = websocket

    # Step 7: Notify player of successful connection
    await websocket.send_json(
        {
            "type": "connected",
            "room_id": room_id,
            "username": username,
            "leader": room.is_leader(username),
            "player_count": room.get_player_count(),
        }
    )

    logger.info(f"WebSocket connected: {username} in room {room_id}")

    # Broadcast lobby state to all players
    await broadcast_to_room(room, room.serialize_lobby())

    # Step 8: Main message loop
    try:
        while True:
            msg = await websocket.receive_json()

            if not msg:
                continue

            msg_type = msg.get("type")

            # Leader-only: admin_start
            # From Skills.md 15.6 (leader authentication)
            if msg_type == "admin_start":
                if not room.is_leader(username):
                    # Silently ignore non-leader attempts
                    continue

                # Start the game sequence
                await start_game_in_room(room)

                # After game starts, switch to game intent handling
                if room.status == "INGAME" and room.engine:
                    await handle_game_intents(websocket, room, player)

                    # If game ends, exit this loop
                    if room.status == "FINISHED":
                        break

            # Regular gameplay intents (only during INGAME)
            elif msg_type in ["move", "consume", "reproduce", "photosynthesize"]:
                if room.status != "INGAME" or not room.engine:
                    await websocket.send_json(
                        {"error": "game_not_started", "message": "Game has not started"}
                    )
                    continue

                # Enqueue intent to game engine
                if player.controlled_organism_id:
                    if msg_type == "move":
                        logger.info(
                            f"MOVE_RX room={room.room_id} user={username} "
                            f"org={player.controlled_organism_id} "
                            f"dx={float(msg.get('dx', 0.0)):.2f} dy={float(msg.get('dy', 0.0)):.2f}"
                        )
                    intent = Intent(
                        type=msg_type,
                        organism_id=player.controlled_organism_id,
                        organism_group=player.group_selected or "",
                        target_id=msg.get("target_id"),
                        target_group=msg.get("target_group"),
                        dx=float(msg.get("dx", 0.0)),
                        dy=float(msg.get("dy", 0.0)),
                    )
                    await room.engine.add_intent(intent)

            # Other message types (ignore silently)
            else:
                # Unknown message, ignore
                pass

    except WebSocketDisconnect:
        logger.info(f"Player {username} disconnected from room {room_id}")
        room.remove_player(username)

        # Broadcast updated lobby state
        if room.status == "LOBBY":
            await broadcast_to_room(room, room.serialize_lobby())

        # Clean up empty rooms
        room_registry.cleanup_empty_rooms()


# =============================================================================
# GAME START SEQUENCE (Skills.md 15.8)
# =============================================================================


async def start_game_in_room(room: Room):
    """
    Authoritative game start sequence for a room.

    Steps from Skills.md Section 15.8:
    1. Lock the room
    2. Initialize GameState
    3. Force group distribution
    4. Spawn bot organisms
    5. Assign players to organisms
    6. Start the game loop

    This function is atomic and authoritative.
    """
    logger.info(f"Starting game in room {room.room_id}")

    # Validation: minimum players (from Skills.md 15.7)
    if room.get_player_count() < 5:
        await broadcast_to_room(
            room,
            {
                "type": "error",
                "message": f"Minimum 5 players required, have {room.get_player_count()}",
            },
        )
        logger.warning(
            f"Game start attempted in {room.room_id} with "
            f"{room.get_player_count()} players (min 5)"
        )
        return

    # Step 1: Lock the room
    room.status = "INGAME"
    room.started_at = time.time()  # Use time.time() to match GameEngine clock
    logger.info(f"Room {room.room_id} locked: no new joins allowed")

    # Step 2: Initialize GameState
    room.game_state = GameState()
    room.game_state.start_time = time.time()  # Must match GameEngine's time.time()
    room.game_state.is_active = True

    # Step 3: Force group distribution (Skills.md 15.8 Step 3)
    players_list = list(room.players.values())
    group_distribution = distribute_players_to_groups(players_list)

    # Step 4: Spawn bot organisms (Skills.md 15.8 Step 4)
    spawn_bot_organisms(room)

    # Step 5: Assign players to organisms (Skills.md 15.8 Step 5)
    assign_players_to_organisms(room, group_distribution)

    # Initialize player tracking for respawn system
    for player in room.players.values():
        if player.group_selected:
            room.game_state.players_by_group[player.group_selected].add(player)

    # Step 6: Start the game loop (Skills.md 15.8 Step 6)
    room.engine = GameEngine(room.game_state)
    engine_task = asyncio.create_task(room.engine.process_intents())
    room.background_tasks.append(engine_task)
    
    # Start background tasks for game monitoring
    end_monitor_task = asyncio.create_task(game_end_monitor(room))
    room.background_tasks.append(end_monitor_task)
    
    broadcaster_task = asyncio.create_task(state_broadcaster(room))
    room.background_tasks.append(broadcaster_task)
    
    bot_task = asyncio.create_task(bot_ai_loop(room))
    room.background_tasks.append(bot_task)

    logger.info(f"Game loop started in room {room.room_id}")

    # MEDIUM #1: Send per-player game start messages with actual organism IDs
    # Each player receives their own organism ID (or null if spectating)
    for username, player in room.players.items():
        game_started_msg = {
            "type": "game_started",
            "room_id": room.room_id,
            "message": "Game has begun! You have 5 minutes to accumulate energy.",
            "your_organism_id": player.controlled_organism_id,
            # If controlled_organism_id is null, player is spectating and cannot send intents
        }
        if player.websocket:
            try:
                await player.websocket.send_json(game_started_msg)
            except Exception as e:
                logger.error(f"Error sending game_started to {username}: {e}")


def distribute_players_to_groups(players: list[Player]) -> dict[str, list[Player]]:
    """
    Evenly distribute players across three groups.

    Ensures each group gets roughly equal players.
    Uses round-robin assignment.

    From Skills.md Section 15.8 Step 3.
    """
    random.shuffle(players)

    groups = {
        "plankton": [],
        "nekton": [],
        "benthos": [],
    }

    group_names = ["plankton", "nekton", "benthos"]

    for i, player in enumerate(players):
        group = group_names[i % 3]
        player.group_selected = group
        groups[group].append(player)

    logger.info(
        f"Groups distributed: "
        f"plankton={len(groups['plankton'])}, "
        f"nekton={len(groups['nekton'])}, "
        f"benthos={len(groups['benthos'])}"
    )

    return groups


def spawn_bot_organisms(room: Room):
    """
    Spawn bot organisms for each group.

    Bots are uncontrolled organisms that participate in the ecosystem.
    Uses OrganismManager for consistent organism creation and state management.
    Each bot gets a random species from its group; species defines size, speed,
    cost_to_reproduce, sexual. All spawn with identical STARTING_ENERGY.

    From Skills.md Section 15.8 Step 4.
    """
    for group_name in ["plankton", "nekton", "benthos"]:
        for _ in range(Room.BOTS_PER_GROUP):
            # Create bot organism via OrganismManager (species=None → random)
            organism = OrganismManager.spawn_organism(
                game_state=room.game_state,
                group=group_name,
                controller=None,  # None = Bot
                species=None,  # Random species from group
            )

            # Set random position (keep within bounds to prevent edge clipping)
            organism.x = random.uniform(0, room.game_state.world_width - 1)
            organism.y = random.uniform(0, room.game_state.world_height - 1)

    logger.info(f"Spawned {Room.BOTS_PER_GROUP * 3} bot organisms in room {room.room_id}")


def assign_players_to_organisms(
    room: Room, group_distribution: dict[str, list[Player]]
):
    """
    Assign each player to control an organism from their group.

    If organisms don't exist (bots disabled), create them.
    Players are matched with organisms (first available for MVP).

    From Skills.md Section 15.8 Step 5.
    """
    for group_name, players in group_distribution.items():
        # Get all organisms in this group (if any exist)
        org_ids = list(room.game_state.organisms_by_group[group_name])

        for i, player in enumerate(players):
            # If organism exists, assign it
            if i < len(org_ids):
                org_id = org_ids[i]
                organism = room.game_state.organisms[org_id]
                organism.controller = player
                player.controlled_organism_id = org_id
            else:
                # No organism exists - create one for this player
                organism = OrganismManager.spawn_organism(
                    game_state=room.game_state,
                    group=group_name,
                    controller=player,  # Assign controller immediately
                    species=None,  # Random species from group
                )
                # Set random position (keep within bounds to prevent edge clipping)
                organism.x = random.uniform(0, room.game_state.world_width - 1)
                organism.y = random.uniform(0, room.game_state.world_height - 1)
                player.controlled_organism_id = organism.id

    player_count = sum(len(players) for players in group_distribution.values())
    logger.info(
        f"Assigned {player_count} players to organisms in room {room.room_id}"
    )


# =============================================================================
# GAMEPLAY INTENT HANDLING (During INGAME)
# =============================================================================


async def handle_game_intents(websocket: WebSocket, room: Room, player: Player):
    """
    Handle gameplay intents after game has started.

    Receives move, consume, reproduce, photosynthesize intents.
    Validates then forwards to GameEngine queue.

    This is separate from admin commands.
    """
    try:
        while room.status == "INGAME" and room.engine and room.engine.running:
            try:
                msg = await asyncio.wait_for(
                    websocket.receive_json(), timeout=0.5
                )
            except asyncio.TimeoutError:
                # No message, check if game is still running
                continue

            if not msg:
                continue

            msg_type = msg.get("type")

            # Intent types
            if msg_type in ["move", "consume", "reproduce", "photosynthesize"]:
                # Validation: spectating players cannot send intents
                if not player.controlled_organism_id:
                    continue

                # Validation: organism must exist and be alive
                organism = room.game_state.organisms.get(player.controlled_organism_id)
                if not organism or not organism.alive:
                    continue

                # Validation: organism's group must match player's selected group
                if organism.group_belonging != player.group_selected:
                    continue

                # Validation: photosynthesize only allowed for plankton
                if msg_type == "photosynthesize" and organism.group_belonging != "plankton":
                    continue

                # All validations passed: create and enqueue intent
                intent = Intent(
                    type=msg_type,
                    organism_id=player.controlled_organism_id,
                    organism_group=player.group_selected or "",
                    target_id=msg.get("target_id"),
                    target_group=msg.get("target_group"),
                    dx=float(msg.get("dx", 0.0)),
                    dy=float(msg.get("dy", 0.0)),
                )
                await room.engine.add_intent(intent)

            else:
                # Unknown type, ignore
                pass

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"Error in game intent handler: {e}", exc_info=True)


# =============================================================================
# BACKGROUND GAME MONITORING TASKS
# =============================================================================


async def reset_room_to_lobby(room: Room):
    """
    Reset a room from FINISHED state back to LOBBY state.
    
    Handles:
    1. Cancel all background tasks cleanly
    2. Clear game state and engine
    3. Reset player assignments
    4. Clear spectator and reproduction queues
    5. Broadcast lobby state
    
    From Skills.md Section 15.10.
    """
    logger.info(f"Resetting room {room.room_id} to LOBBY")
    
    # Step 1: Cancel background tasks
    for task in room.background_tasks:
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
    room.background_tasks.clear()
    
    # Step 2: Clear game state and engine
    room.game_state = None
    room.engine = None
    
    # Step 3: Reset player assignments
    for player in room.players.values():
        player.group_selected = None
        player.controlled_organism_id = None
        player.total_energy_gained = 0.0
    
    # Step 4: Reset room status transitions
    room.status = "LOBBY"
    room.started_at = None
    room.ended_at = None
    
    logger.info(f"Room {room.room_id} reset to LOBBY with {room.get_player_count()} players")
    
    # Step 5: Broadcast lobby state
    await broadcast_to_room(room, room.serialize_lobby())


async def game_end_monitor(room: Room):
    """
    Monitor game state and handle game end.
    
    Runs alongside GameEngine and detects when the 300-second game duration expires.
    When game ends:
    1. Compute final scores
    2. Calculate winner
    3. Broadcast final results
    4. Set room status to FINISHED
    
    This task runs until the game naturally ends (no manual stop).
    """
    while room.status == "INGAME" and room.game_state:
        # Check if game is over
        if not room.game_state.is_active or not room.engine.running:
            # Game has ended
            logger.info(f"Game ended in room {room.room_id}")
            
            # Compute final results
            final_scores = room.game_state.shared_total_energy.copy()
            
            # Determine winner (group with highest energy)
            winning_group = max(
                final_scores,
                key=final_scores.get
            )
            
            # Compute game duration
            elapsed = time.time() - room.game_state.start_time
            
            # Broadcast final message to all players
            await broadcast_to_room(
                room,
                {
                    "type": "game_over",
                    "scores": final_scores,
                    "winner": winning_group,
                    "duration": elapsed,
                    "message": f"Game Over! Group '{winning_group}' wins with {final_scores[winning_group]:.1f} energy!"
                }
            )
            
            # Update room status
            room.status = "FINISHED"
            logger.info(f"Room {room.room_id} status set to FINISHED")
            
            # Clear spectator queues on game end
            for group in room.game_state.waiting_players_by_group:
                room.game_state.waiting_players_by_group[group].clear()
            
            # Wait a moment before reset (allows players to see final scores)
            await asyncio.sleep(5.0)
            
            # Reset room back to LOBBY for next game
            await reset_room_to_lobby(room)
            
            break
        
        # Check every 100ms
        await asyncio.sleep(0.1)


async def state_broadcaster(room: Room):
    """
    Periodically broadcast game state to all players.
    
    Runs alongside GameEngine and sends snapshots of the current game state.
    This allows players to see:
    - All organism positions, sizes, energy
    - Group energy scores (shared_total_energy)
    - Current tick and time remaining
    - Dead organisms available for scavenging
    
    Frequency: Every 2 ticks (~100ms at 20 Hz) for bandwidth efficiency.
    
    Spectating players receive the same broadcasts; intents are filtered
    in the WebSocket handler (they have no organism to control).
    """
    tick_counter = 0
    broadcast_interval = 2  # Broadcast every 2 ticks
    
    while room.status == "INGAME" and room.game_state and room.engine:
        # Broadcast every N ticks for bandwidth efficiency
        if tick_counter % broadcast_interval == 0 and room.game_state.is_active:
            state_snapshot = room.game_state.serialize()
            await broadcast_to_room(room, {
                "type": "state_update",
                **state_snapshot
            })
        
        tick_counter += 1
        
        # Sleep for ~50ms (one tick at 20 Hz)
        await asyncio.sleep(0.05)
        
        # Stop if game ended
        if not room.game_state.is_active or room.status != "INGAME":
            break


async def bot_ai_loop(room: Room):
    """
    MEDIUM #3: Bot AI Loop - Makes ecosystem alive.
    
    Runs alongside GameEngine and allows bot organisms to act autonomously.
    
    Behavior:
    - Runs while room.status == "INGAME"
    - Iterates every 0.5-1.0 seconds
    - For each bot organism (controller is None):
      - Randomly chooses ONE intent type (move, consume, reproduce)
      - Creates Intent object
      - Enqueues via room.engine.add_intent()
    
    Rules:
    - Bots obey same rules as players (energy cost, size checks, etc.)
    - No pathfinding or vision system
    - No state memory between decisions
    - Random behavior only (simple, MVP-level AI)
    """
    while room.status == "INGAME" and room.game_state and room.engine:
        # Iterate over all organisms in the game
        for organism_id, organism in list(room.game_state.organisms.items()):
            # Only process bot organisms (controller is None)
            if organism.controller is None and organism.alive:
                # Randomly choose an intent type
                intent_type = random.choice(["move", "consume", "reproduce"])
                
                if intent_type == "move":
                    # Random direction and magnitude
                    dx = random.uniform(-100, 100)
                    dy = random.uniform(-100, 100)
                    intent = Intent(
                        type="move",
                        organism_id=organism_id,
                        organism_group=organism.group_belonging,
                        dx=dx,
                        dy=dy,
                    )

                elif intent_type == "consume":
                    # Find nearby organisms we can eat (within range and smaller/equal size)
                    max_consume_range = 150.0
                    possible_targets = []
                    
                    for target_id, target_org in room.game_state.organisms.items():
                        if target_id == organism_id or not target_org.alive:
                            continue
                        
                        # Distance check
                        dx = target_org.x - organism.x
                        dy = target_org.y - organism.y
                        distance = (dx * dx + dy * dy) ** 0.5
                        
                        if distance > max_consume_range:
                            continue
                        
                        # Size check: can only eat smaller or equal
                        if target_org.size > organism.size:
                            continue
                        
                        possible_targets.append(target_id)
                    
                    if possible_targets:
                        target_id = random.choice(possible_targets)
                        target_org = room.game_state.organisms[target_id]
                        intent = Intent(
                            type="consume",
                            organism_id=organism_id,
                            organism_group=organism.group_belonging,
                            target_id=target_id,
                            target_group=target_org.group_belonging,
                        )
                    else:
                        # No valid targets, try something else
                        intent = Intent(
                            type="photosynthesize",
                            organism_id=organism_id,
                            organism_group=organism.group_belonging,
                        )

                else:  # reproduce
                    # Use species-derived cost_to_reproduce
                    if organism.energy >= organism.cost_to_reproduce:
                        intent = Intent(
                            type="reproduce",
                            organism_id=organism_id,
                            organism_group=organism.group_belonging,
                        )
                    else:
                        # Insufficient energy, move instead
                        dx = random.uniform(-100, 100)
                        dy = random.uniform(-100, 100)
                        intent = Intent(
                            type="move",
                            organism_id=organism_id,
                            organism_group=organism.group_belonging,
                            dx=dx,
                            dy=dy,
                        )
                
                # Enqueue intent to game engine
                await room.engine.add_intent(intent)
        
        # Sleep 0.5-1.0 seconds before next bot decision cycle
        sleep_duration = random.uniform(0.5, 1.0)
        await asyncio.sleep(sleep_duration)
        
        # Stop if game ended
        if not room.game_state.is_active or room.status != "INGAME":
            break


# =============================================================================
# BROADCAST UTILITIES
# =============================================================================


async def broadcast_to_room(room: Room, data: dict):
    """
    Broadcast a message to all connected players in a room.

    Errors are logged but don't crash the broadcast.
    """
    disconnected_players = []

    for username, player in room.players.items():
        if player.websocket:
            try:
                await player.websocket.send_json(data)
            except Exception as e:
                logger.error(f"Error broadcasting to {username} in {room.room_id}: {e}")
                disconnected_players.append(username)

    # Clean up disconnected players
    for username in disconnected_players:
        room.remove_player(username)


# =============================================================================
# ENTRY POINT
# =============================================================================


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        log_level="info",
    )
