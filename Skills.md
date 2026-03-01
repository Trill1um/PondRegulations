# PondRegulations — Skills & Core Mechanics

**Version:** 1.2  
**Last Updated:** March 1, 2026 (Species-Based Organism System)  
**Game Type:** Multiplayer WebSocket-based Aquatic Ecosystem Simulation

---

## Table of Contents

1. [Game Overview](#1-game-overview)
2. [Architecture Principles](#2-architecture-principles)
3. [Core Data Models](#3-core-data-models)
   - 3.1a [Species System](#31a-species-system)
4. [Game Flow](#4-game-flow)
5. [Authoritative Consumption Rules](#5-authoritative-consumption-rules)
6. [Death & Scavenging](#6-death--scavenging)
7. [Reproduction System](#7-reproduction-system)
8. [Movement Rules](#8-movement-rules)
9. [Intent Processing](#9-intent-processing)
10. [WebSocket Protocol](#10-websocket-protocol)
11. [Game Loop & Timing](#11-game-loop--timing)
12. [Scoring & Victory Conditions](#12-scoring--victory-conditions)
13. [Determinism & Debugging](#13-determinism--debugging)
14. [Explicit Non-Goals (MVP)](#14-explicit-non-goals-mvp)

---

## 1. Game Overview

### Summary
**PondRegulations** is a 5-minute, server-authoritative multiplayer game where up to **50 players** control aquatic organisms across three ecological groups. Players compete by consuming energy through group-specific mechanics. The group with the highest `total_shared_energy` at game end wins.

### Key Features
- **Max Players:** 50
- **Game Duration:** 5 minutes (300 seconds)
- **Groups:** Plankton, Nekton, Benthos
- **Bot System:** Uncontrolled organisms act as autonomous bots
- **No Persistence:** Fresh game → Game over → Repeat

---

## 2. Architecture Principles

### Server Authority
The server is **fully authoritative**. Clients are **never trusted**.

```
Client (Browser)
    │
    │ WebSocket (JSON Intents)
    ▼
WebSocket Handler (PlayerController)
    │
    ▼
GameEngine.intent_queue
    │
    ▼
GameEngine Loop (20Hz tick)
    │
    ▼
GameState Mutation
    │
    ▼
Broadcast Snapshot → All Clients
```

### Core Rules
1. **Only GameEngine mutates GameState**
2. **WebSockets only enqueue intents**
3. **No locks inside gameplay logic** (single-threaded engine)
4. **Bots use same intent system as players**
5. **Organisms are data, not actors**

---

## 3. Core Data Models

### 3.1 AquaticOrganism

```python
class AquaticOrganism:
    """
    Base class for all organisms in the pond.
    Organisms do NOT act — they are data + rules.
    """
    
    # Instance Properties
    controller: Player | None  # None = Bot
    size: float
    group_belonging: str  # "plankton", "nekton", "benthos"
    species: str
    sexual: bool  # True = sexual, False = asexual
    energy: float
    cost_to_reproduce: float
    speed: float
    dx: float  # velocity component x
    dy: float  # velocity component y
    x: float  # position x
    y: float  # position y
    id: int  # unique organism ID
    alive: bool  # True unless in dead_organisms
    
    def __init__(
        self,
        controller: Player | None,
        size: float,
        group_belonging: str,
        species: str,
        sexual: bool,
        energy: float,
        cost_to_reproduce: float,
        speed: float,
        dx: float = 0.0,
        dy: float = 0.0
    ):
        self.controller = controller
        self.size = size
        self.group_belonging = group_belonging
        self.species = species
        self.sexual = sexual
        self.energy = energy
        self.cost_to_reproduce = cost_to_reproduce
        self.speed = speed
        self.dx = dx
        self.dy = dy
        self.alive = True
```

#### Group-Specific Subclasses

**Plankton**
- Can photosynthesize (consume with `target=None`)
- Can consume smaller organisms

**Nekton**
- Can only consume other organisms (Plankton, Nekton, or Benthos)
- Must be larger than target

**Benthos**
- Can scavenge dead organisms (no size requirement)
- Can consume living organisms if larger

### 3.1a Species System

Every `AquaticOrganism` has:
- `group_belonging` ∈ `{"plankton", "nekton", "benthos"}`
- `species` ∈ predefined species key for that group

**Species define (immutable, data only):**
- `size` (float)
- `speed` (float)
- `cost_to_reproduce` (float)
- `sexual` (boolean)
- `role` (string) — ecological role (display/flavor)

**Energy rules (STRICT):**
- ✅ ALL organisms spawn with the **SAME** starting energy (`STARTING_ENERGY = 100.0`)
- ❌ Species MUST NOT affect starting energy
- ✅ Species DO affect reproduction cost, size, speed, and behavior

**Species immutability:** Species are defined at spawn and never change.

**Data model:**

```python
@dataclass(frozen=True)
class Species:
    key: str
    display_name: str
    size: float
    speed: float
    cost_to_reproduce: float
    sexual: bool
    role: str
```

**Presets:** 15 species across 3 groups (5 plankton, 5 nekton, 5 benthos). See `app/game/species.py` for full `SPECIES_PRESETS`.

**Helper:** `get_random_species(group: str) -> Species` selects a random species from the group.

### 3.2 Player

```python
class Player:
    """
    Represents a human player connected via WebSocket.
    """
    username: str
    total_energy_consumed: float
    group_selected: str  # "plankton", "nekton", "benthos"
    websocket: WebSocket  # FastAPI WebSocket connection
```

### 3.3 Intent

```python
from dataclasses import dataclass
from typing import Literal, Optional

@dataclass
class Intent:
    """
    Represents a player or bot action request.
    All gameplay actions go through intents.
    """
    type: Literal["move", "consume", "reproduce", "kill", "photosynthesize"]
    organism_id: int
    organism_group: str
    target_id: Optional[int] = None
    target_group: Optional[str] = None
    dx: float = 0.0
    dy: float = 0.0
```

### 3.4 GameState

```python
import time

class GameState:
    """
    Central authority for all game data.
    Only GameEngine may mutate this.
    """
    
    def __init__(self):
        # Primary storage: ID → organism
        self.organisms: dict[int, AquaticOrganism] = {}
        
        # Secondary indexes (fast group queries)
        self.organisms_by_group: dict[str, set[int]] = {
            "plankton": set(),
            "nekton": set(),
            "benthos": set(),
        }
        
        # Dead organisms that can be scavenged
        self.dead_organisms: dict[int, AquaticOrganism] = {}
        
        # Group shared energy (scoring)
        self.shared_total_energy: dict[str, float] = {
            "plankton": 0.0,
            "nekton": 0.0,
            "benthos": 0.0
        }
        
        # Reproduction matching queue: species → waiting organism IDs
        self.aqua_tinder_queue: dict[str, list[int]] = {}
        
        # ID management
        self.next_organism_id: int = 1
        
        # Game timing
        self.start_time: float = time.time()
        self.is_active: bool = True
        
        # World bounds (optional for MVP)
        self.world_width: float = 1000.0
        self.world_height: float = 1000.0
```

---

## 4. Game Flow

### Phase 1: Game Start (t = 0s)
1. Players join via WebSocket
2. Players select group (Plankton, Nekton, or Benthos)
3. Players are assigned an organism (or spawned into world)
4. Remaining organisms become bots
5. `GameState.start_time` is set
6. `GameEngine.process_intents()` begins

### Phase 2: Active Gameplay (t = 0s → 300s)
- **Plankton:** Photosynthesize + consume smaller organisms
- **Nekton:** Hunt and consume organisms
- **Benthos:** Wait for deaths, then scavenge OR hunt weaker benthos

### Phase 3: Game End (t = 300s)
1. `GameEngine` stops processing intents
2. Calculate winner: `max(shared_total_energy.values())`
3. Broadcast final scores
4. Reset `GameState`
5. Allow new players to join for next round

---

## 5. Authoritative Consumption Rules

### 5.1 Overview

`process_consume(organism_id, target_id)` is executed **only** inside the `GameEngine` loop.

- No organism mutates state directly
- No WebSocket handler mutates state
- All validation + resolution happens here

### 5.2 Preconditions (ALL must pass)

1. `organism_id` exists and is alive
2. `target_id` exists (alive OR dead)
3. `organism_id != target_id`
4. **Size Rule:**
   - `organism.size > target.size` (for living targets)
   - **Exception:** Benthos may consume dead organisms **regardless of size**
5. Target not already being consumed this tick

**If any precondition fails → intent is discarded silently.**

### 5.3 Energy Transfer Formula (Canonical)

Energy taken depends on:
- Size ratio
- Target's current energy
- Standard damage factor

#### Definitions

```python
size_ratio = organism.size / target.size
base_damage_factor = 0.50
energy_taken = size_ratio * base_damage_factor * target.current_energy
```

#### Example Calculation

```python
organism.size = 50
target.size = 40
target.energy = 100

size_ratio = 50 / 40 = 1.25
energy_taken = 1.25 × 0.50 × 100 = 62.5
```

### 5.4 Energy Application Rules

```python
# Clamp energy taken to available energy
energy_taken = min(energy_taken, target.current_energy)

# Apply transfer
target.energy -= energy_taken
organism.energy += energy_taken

# Update group shared energy (scoring)
GameState.shared_total_energy[organism.group_belonging] += energy_taken
```

### 5.5 Death Resolution

If after transfer:

```python
if target.energy <= 0:
    target.alive = False
    target.controller = None  # Disconnect player if controlled
    
    # Remove from active organisms
    GameState.organisms.pop(target.id)
    GameState.organisms_by_group[target.group_belonging].discard(target.id)
    
    # Move to dead organisms (scavengeable)
    GameState.dead_organisms[target.id] = target
```

**⚠️ Dead organisms retain residual energy** (can be > 0 initially)

---

## 6. Death & Scavenging

### 6.1 Dead Organism Properties

```python
alive = False
controller = None
energy >= 0  # May have residual energy
```

- Exists only in `GameState.dead_organisms`
- Cannot move
- Cannot reproduce
- Can only be consumed by Benthos

### 6.2 Benthos Scavenge Rules

Benthos may call `process_consume` on:

1. **Dead organisms** — without size comparison
2. **Alive organisms** — only if `benthos.size > target.size`

### 6.4 Player Respawn System

When a player's controlled organism dies, the system immediately attempts reassignment:

#### Immediate Reassignment (If Bot Available)

When a player's organism dies:

1. **Available Bot Check:** The system looks for an unclaimed bot organism in the same group
2. **If found:** 
   - Bot's `controller` is set to the player
   - Player's `controlled_organism_id` is updated to the new organism
   - Player continues playing immediately with no interruption

```python
available_bot = game_state.get_available_bot(group)
if available_bot:
    available_bot.controller = player
    player.controlled_organism_id = available_bot.id
    # Player continues playing
```

#### Waiting Queue (If No Bot Available)

If no unclaimed bots remain in the group:

1. **Player enters waiting state:**
   - Player added to `game_state.waiting_players_by_group[group]`
   - Player's `controlled_organism_id` set to `None`
   - Player becomes spectator (intents are silently ignored)

2. **Awaiting Respawn:**
   - As other players die, their organisms may become available bots again
   - First player in waiting queue is assigned next available bot in their group (FIFO)

```python
# If no bot available
game_state.add_waiting_player(player, group)
player.controlled_organism_id = None

# When new bot becomes available:
waiting_player = game_state.waiting_players_by_group[group].pop(0)
waiting_player.controlled_organism_id = new_available_bot.id
new_available_bot.controller = waiting_player
```

#### Group Extinction Detection

If a group has no living organisms AND no waiting players:

```python
living_count = len(game_state.organisms_by_group[group])
waiting_count = len(game_state.waiting_players_by_group[group])

if living_count == 0 and waiting_count == 0:
    logger.warning(f"group_extinct group={group}")
```

The group can no longer participate but the game continues (other groups may still compete).

---

## 7. Reproduction System

### 7.1 Energy Requirement

```python
organism.energy >= organism.cost_to_reproduce
```

If not met → reproduction intent **discarded**.

### 7.2 Asexual Reproduction

**Rules:**
1. Energy cost deducted
2. New organism spawned:
   - Same species
   - Same group
   - `controller = None` (Bot)
   - `energy = STARTING_ENERGY` (identical for all organisms)
3. Parent remains alive

**Implementation:**

```python
if not organism.sexual:
    organism.energy -= organism.cost_to_reproduce
    child_id = OrganismManager.spawn_offspring(parent_id=organism.id)
    return {"ok": True, "mode": "asexual", "child_id": child_id}
```

### 7.3 Sexual Reproduction (Aqua Tinder)

#### Queue Behavior

```python
aqua_tinder_queue[species] = [organism_id_1, organism_id_2, ...]
```

- Only sexual organisms may enter
- Queue is **per species**

#### Matching Rules

Both organisms must have:
1. Same species
2. Same group
3. `alive = True`
4. Sufficient energy (`>= cost_to_reproduce`)

#### On Match

```python
# Both parents pay cost
parent.energy -= parent.cost_to_reproduce
mate.energy -= mate.cost_to_reproduce

# Spawn offspring
child_id = OrganismManager.spawn_offspring(
    parent_id=parent.id,
    mate_id=mate.id
)

# Remove both from queue
aqua_tinder_queue[species].remove(parent.id)
aqua_tinder_queue[species].remove(mate.id)
```

#### If No Match

```python
# Organism waits in queue
if organism.id not in aqua_tinder_queue[species]:
    aqua_tinder_queue[species].append(organism.id)

return {"ok": True, "status": "queued"}
```

Reproduction intent resolves **only after match**.

### 7.4 Offspring Properties

```python
child = AquaticOrganism(
    controller=None,  # Bot
    size=(parent.size + mate.size) / 2,  # Average
    group_belonging=parent.group_belonging,
    species=parent.species,
    sexual=True,  # If parents are sexual
    energy=STARTING_ENERGY,  # Same for all organisms
    cost_to_reproduce=(parent.cost_to_reproduce + mate.cost_to_reproduce) / 2,
    speed=(parent.speed + mate.speed) / 2,
    dx=0.0,
    dy=0.0
)
```

---

## 8. Movement Rules

### 8.1 Movement Intent

Client sends:

```json
{
    "type": "move",
    "organism_id": 12,
    "dx": 0.8,
    "dy": -0.6
}
```

### 8.2 Input Normalization

```python
# Clamp raw input
dx = max(-1.0, min(1.0, dx))
dy = max(-1.0, min(1.0, dy))

# Normalize (prevent diagonal speed boost)
mag_sq = dx * dx + dy * dy
if mag_sq > 1e-9:
    mag = mag_sq ** 0.5
    dx /= mag
    dy /= mag
else:
    dx, dy = 0.0, 0.0
```

### 8.3 Position Update

```python
# Store velocity
organism.dx = dx
organism.dy = dy

# Update position
organism.x += dx * organism.speed
organism.y += dy * organism.speed

# Clamp to world bounds
organism.x = max(0.0, min(GameState.world_width, organism.x))
organism.y = max(0.0, min(GameState.world_height, organism.y))
```

### 8.4 Simplifications (MVP)

- **No collision resolution**
- **No physics**
- **No inertia**
- Direct velocity application

---

## 9. Intent Processing

### 9.1 Intent Queue Constraints

```python
max_intents_per_tick = 200
tick_rate = 20  # Hz
tick_duration = 1.0 / tick_rate  # 0.05s
```

- Intents are processed **FIFO**
- Intents that fail validation are **dropped**

### 9.1a Pre-Enqueue Validation

The WebSocket handler validates all intents BEFORE enqueueing:

**All Five Checks Must Pass:**
1. Player has `controlled_organism_id` (spectators ignored silently)
2. Organism exists in `game_state.organisms`  
3. Organism is alive: `organism.alive == True`
4. Organism group matches: `organism.group_belonging == player.group_selected`
5. Intent type is allowed: only plankton can send `photosynthesize` intents

**Validation Failures:**
- Invalid intents silently dropped (no exceptions, no errors sent to client)
- Logged at DEBUG level only (prevents console spam)
- GameEngine assumes all received intents are valid (no double-checking)
- O(1) cost: all validation is dict lookups with no loops

### 9.2 No Locks on Organisms

The `GameEngine` loop is **single-writer**:

- No `asyncio.Lock` per organism
- No resource locks inside consume
- Determinism is achieved via:
  - Single-threaded intent resolution
  - Fixed tick loop

### 9.2a Bot AI Loop

Bot organisms (those with `controller == None`) autonomously generate intents every 0.5-1.0 seconds:

**Decision Making:**
- Runs in parallel with GameEngine (via `asyncio.create_task()`)
- Iterates through all organisms every 0.5-1.0 seconds
- For each bot organism, randomly chooses ONE intent type:
  - `move`: Random direction (-100 to +100 on both axes)
  - `consume`: Pick random target from alive organisms (if available)
  - `reproduce`: Attempt if organism has sufficient energy; fallback to `photosynthesize`

**Energy Awareness:**
```python
# Bot uses species-derived cost_to_reproduce
if organism.energy >= organism.cost_to_reproduce:
    # Reproduce intent
else:
    # Fallback to photosynthesize
```

**Bot Behavior Characteristics:**
- No pathfinding or vision system (picks random targets)
- No memory between decisions (stateless)
- Simple, MVP-level AI
- Bots obey same rules as player intents (validation, energy cost, size checks)
- Intents are enqueued via same queue as player intents

```python
async def bot_ai_loop(room: Room):
    while room.status == "INGAME":
        for organism_id, organism in list(room.game_state.organisms.items()):
            if organism.controller is None and organism.alive:
                intent_type = random.choice(["move", "consume", "reproduce"])
                # ... generate and enqueue intent ...
        
        await asyncio.sleep(random.uniform(0.5, 1.0))
```

### 9.3 GameEngine Loop

```python
class GameEngine:
    def __init__(self):
        self.running = True
        self.intent_queue: asyncio.Queue[Intent] = asyncio.Queue()
    
    async def add_intent(self, intent: Intent):
        await self.intent_queue.put(intent)
    
    async def process_intents(self, tick_hz=20):
        tick = 1.0 / tick_hz
        
        while self.running:
            t0 = time.perf_counter()
            
            # Process up to 200 intents per tick
            for _ in range(200):
                try:
                    intent = self.intent_queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
                
                # Route intent to appropriate handler
                match intent.type:
                    case "move":
                        await OrganismManager.process_move(
                            intent.organism_id, intent.dx, intent.dy
                        )
                    case "consume":
                        await OrganismManager.process_consume(
                            intent.organism_id, intent.target_id
                        )
                    case "kill":
                        await OrganismManager.process_kill_organism(
                            intent.organism_id, intent.target_id
                        )
                    case "reproduce":
                        await OrganismManager.reproduce(intent.organism_id)
                    case "photosynthesize":
                        # Plankton-specific
                        await OrganismManager.photosynthesize(intent.organism_id)
            
            # Broadcast state snapshot to all clients
            await ConnectionManager.broadcast(GameState.serialize())
            
            # Maintain tick rate
            elapsed = time.perf_counter() - t0
            sleep_time = max(0, tick - elapsed)
            await asyncio.sleep(sleep_time)
```

---

## 10. WebSocket Protocol

### 10.1 Connection Endpoint

```python
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

app = FastAPI()

@app.websocket("/ws/game")
async def game_socket(ws: WebSocket):
    await ws.accept()
    
    player = Player(username="anon", group_selected="plankton")
    
    try:
        while True:
            msg = await ws.receive_json()
            
            # Validate and create intent
            intent = Intent(
                type=msg["type"],
                organism_id=msg["organism_id"],
                organism_group=msg.get("organism_group", ""),
                target_id=msg.get("target_id"),
                target_group=msg.get("target_group"),
                dx=msg.get("dx", 0.0),
                dy=msg.get("dy", 0.0),
            )
            
            # Enqueue (non-blocking)
            await game_engine.add_intent(intent)
    
    except WebSocketDisconnect:
        print(f"Player {player.username} disconnected")
        # Mark player's organism as bot
        # Remove from connection manager
```

### 10.2 Client Intent Messages

#### Move Intent

```json
{
    "type": "move",
    "organism_id": 42,
    "dx": 1.0,
    "dy": 0.0
}
```

#### Consume Intent

```json
{
    "type": "consume",
    "organism_id": 42,
    "target_id": 15
}
```

#### Reproduce Intent

```json
{
    "type": "reproduce",
    "organism_id": 42
}
```

#### Photosynthesize Intent (Plankton only)

```json
{
    "type": "photosynthesize",
    "organism_id": 42
}
```

### 10.3 Server Broadcast Messages

```json
{
    "tick": 1234,
    "time_remaining": 245.3,
    "organisms": [
        {
            "id": 42,
            "x": 500.0,
            "y": 300.0,
            "size": 25.0,
            "energy": 150.0,
            "group": "plankton",
            "alive": true
        }
    ],
    "shared_energy": {
        "plankton": 15000.0,
        "nekton": 12000.0,
        "benthos": 8000.0
    }
}
```

### 10.4 State Broadcaster Task

The `state_broadcaster()` runs alongside the GameEngine and sends periodic snapshots to all connected players:

**Frequency:** Every 2 ticks (~100ms at 20 Hz) for bandwidth efficiency

**Broadcast Content:**
- All organism positions, sizes, and energy levels
- Dead organisms (available for scavenging)
- Current tick count
- Time remaining in game
- Group shared energy scores

**Implementation:**

```python
async def state_broadcaster(room: Room):
    """
    Periodically broadcast game state to all players.
    """
    tick_counter = 0
    broadcast_interval = 2  # Every 2 ticks
    
    while room.status == "INGAME":
        if tick_counter % broadcast_interval == 0 and room.game_state.is_active:
            state_snapshot = room.game_state.serialize()
            await broadcast_to_room(room, {
                "type": "state_update",
                **state_snapshot
            })
        
        tick_counter += 1
        await asyncio.sleep(0.05)  # 50ms = one tick at 20 Hz
```

**Player Visibility:**
- All players (including spectators in waiting queue) receive the same broadcasts
- Spectators can watch the game but cannot send intents
- No player state filtering; all organism data is visible to all players

---

## 11. Game Loop & Timing

### 11.1 Startup and Task Management

The GameEngine and monitoring tasks are started when the game begins:

```python
asyncio.create_task(room.engine.process_intents())
asyncio.create_task(game_end_monitor(room))
asyncio.create_task(state_broadcaster(room))
asyncio.create_task(bot_ai_loop(room))
```

All background tasks are tracked in `room.background_tasks` for clean cancellation during room reset.

### 11.2 Time Synchronization

All timing uses `time.time()` for consistent reference across GameEngine and game initialization:

```python
room.game_state.start_time = time.time()  # Set at game start
elapsed = time.time() - room.game_state.start_time  # Checked each engine tick
```

### 11.3 Tick Rate

- **20 Hz** (50ms per tick = 0.05s)
- Deterministic timing
- Fixed time step simulation

### 11.4 Game Duration

```python
GAME_DURATION = 300  # seconds (5 minutes)

# GameEngine checks each tick:
elapsed = time.time() - self.game_state.start_time
if elapsed >= GAME_DURATION:
    self.game_state.is_active = False
    self.running = False
```

---

## 12. Scoring & Victory Conditions

### 12.1 Scoring System

Each group accumulates energy in `shared_total_energy`:

```python
GameState.shared_total_energy = {
    "plankton": 0.0,
    "nekton": 0.0,
    "benthos": 0.0
}
```

**Energy is added when:**
- An organism consumes another organism
- Plankton photosynthesize

### 12.2 Victory Condition

At `t = 300s`:

```python
winning_group = max(
    GameState.shared_total_energy,
    key=GameState.shared_total_energy.get
)
```

### 12.3 End Game Sequence

1. Stop intent processing
2. Freeze GameState
3. Calculate winner
4. Broadcast final scores:

```json
{
    "game_over": true,
    "winner": "plankton",
    "final_scores": {
        "plankton": 25000.0,
        "nekton": 18000.0,
        "benthos": 15000.0
    }
}
```

5. Reset GameState for next round

---

## 13. Determinism & Debugging

### 13.1 Determinism Guarantees

Game simulation is **deterministic** given same intent order:

- Single-threaded engine
- Fixed tick rate
- FIFO intent processing
- No random state (except initial spawn positions)

### 13.2 Implemented Logging

Comprehensive logging is integrated throughout the GameEngine for event tracking and debugging:

```python
# Intent processing (DEBUG level)
[tick=1234] intent=move organism_id=42 dx=1.0 dy=0.0
[tick=1234] intent=consume organism_id=42 target_id=15

# Event logging (INFO level)
[tick=1234] event=organism_died id=15 group=nekton
[tick=1235] event=reproduction parent_id=42 child_id=51 mode=asexual
[tick=1240] event=scavenge benthos_id=30 target_id=15 energy_taken=25.0
[tick=1250] event=photosynthesize organism_id=5 energy_gained=12.5
```

**Logging is performed for:**
- Movement intents (DEBUG)
- Consumption attempts and results (INFO)
- Reproduction (asexual & sexual matching) (INFO)
- Scavenging events (INFO)
- Photosynthesis events (INFO)
- Organism death events (INFO)
- Game lifecycle events (INFO)

### 13.3 Debug Endpoints (Optional)

```python
@app.get("/debug/state")
async def debug_state():
    return {
        "organisms_count": len(GameState.organisms),
        "dead_count": len(GameState.dead_organisms),
        "shared_energy": GameState.shared_total_energy,
        "time_elapsed": time.time() - GameState.start_time
    }
```

---

## 14. Explicit Non-Goals (MVP)

The following are **intentionally excluded** from the MVP:

- ❌ **No persistence** (database)
- ❌ **No reconnection recovery**
- ❌ **No rollback** (time-travel debugging)
- ❌ **No latency compensation** (client-side prediction)
- ❌ **No anti-cheat** (input validation only)
- ❌ **No authentication** (usernames are ephemeral)
- ❌ **No matchmaking** (first-come-first-served)
- ❌ **No spectator mode**
- ❌ **No replays**

---

## Summary

**PondRegulations** is a:

- **Server-authoritative**
- **Intent-driven**
- **Tick-based**
- **Ecosystem simulation**

## 15. Server Cold Start, Lobby, and Room Lifecycle

This section defines how PondRegulations handles server startup, room creation, lobby management, leader authority, player assignment, and game initialization.

This is **canonical behavior** and must be followed by all backend implementations.

### 15.1 Server Cold Start (No Players)

#### Initial State

When the backend server is deployed and running:

- **No games are active**
- **No players are connected**
- **No GameEngine loops are running**

The server maintains a **room registry**:

```python
rooms: dict[str, Room] = {}
```

The server is always **"idle-ready"** and waits for players to create or join rooms.

### 15.2 Room Model (Authoritative Game Container)

Each game session exists inside a **Room**.

```python
class Room:
    """
    Container for one game instance.
    One Room = One Game = One GameEngine
    """
    
    def __init__(self, room_id: str, leader_name: str):
        self.room_id: str = room_id
        self.leader_name: str = leader_name
        
        # username → Player
        self.players: dict[str, Player] = {}
        
        # "LOBBY" | "INGAME" | "FINISHED"
        self.status: str = "LOBBY"
        
        # Dedicated engine per room
        self.engine: GameEngine = GameEngine()
        
        # Dedicated state per room
        self.game_state: GameState = GameState()
```

#### Design Rules

1. **One Room = One Game**
2. **One GameEngine per Room**
3. **No shared global GameState between rooms**
4. **Room status controls access and behavior**

### 15.3 Room Creation (Lobby Leader)

#### Endpoint

```http
POST /create-room
Content-Type: application/json

{
    "username": "Alice"
}
```

#### Behavior

1. The server generates a random **6-character room code**
   - Example: `PJW92X`

2. The requester becomes:
   - The **first player**
   - The **lobby leader**

3. A new `Room` is created and stored in `rooms`

4. The response returns the room code:

```json
{
    "room_id": "PJW92X",
    "leader": true,
    "username": "Alice"
}
```

#### Leadership Rules

The **leader** is authoritative for lobby actions.

**Only the leader may:**
- Start the game
- Transfer leadership (optional feature)

**If the leader disconnects:**
- Leadership is transferred to the **oldest connected player**
- If no players remain → **room is destroyed**

### 15.4 Invite Link & Join Flow

#### Invite Link

The frontend generates a shareable URL:

```
https://yourgame.com/join/PJW92X
```

#### Join Attempt Rules

When a player attempts to join:

1. **If `room_id` does not exist** → reject with `"room_not_found"`
2. **If `room.status == "INGAME"`** → reject with `"game_in_progress"`
3. **If `len(room.players) >= 50`** → reject with `"room_full"`
4. **Otherwise** → allow join

**Rejected joins must return a clear reason.**

#### Join Endpoint

```http
POST /join-room
Content-Type: application/json

{
    "room_id": "PJW92X",
    "username": "Bob"
}
```

#### Success Response

```json
{
    "ok": true,
    "room_id": "PJW92X",
    "username": "Bob",
    "leader": false,
    "player_count": 12
}
```

#### Failure Response

```json
{
    "ok": false,
    "reason": "game_in_progress"
}
```

### 15.5 WebSocket Room Routing

Each room has a **dedicated WebSocket namespace**.

```python
@app.websocket("/ws/{room_id}")
async def game_socket(ws: WebSocket, room_id: str):
    """
    WebSocket handler for a specific room.
    """
```

#### Connection Validation Flow

```python
# Step 1: Verify room_id exists
room = rooms.get(room_id)
if room is None:
    await ws.close(code=4004, reason="room_not_found")
    return

# Step 2: Check room status
if room.status == "INGAME":
    await ws.close(code=4003, reason="game_in_progress")
    return

# Step 3: Accept WebSocket
await ws.accept()

# Step 4: Assign username
# (Could be passed via query param or first message)
username = f"Player_{len(room.players) + 1}"

# Step 5: Determine leadership
is_leader = (username == room.leader_name)

# Step 6: Create player and add to room
player = Player(
    username=username,
    total_energy_consumed=0.0,
    group_selected="",  # Assigned later
    websocket=ws
)
room.players[username] = player

# Step 7: Notify all players of new join
await broadcast_lobby_state(room)
```

### 15.6 Strong but Simple Leader Authentication

Leader authority is enforced by **connection identity**, not credentials.

#### Rules

The **leader** is defined by:

```python
room.leader_name
```

**Only the WebSocket associated with `leader_name` may issue:**

```json
{
    "type": "admin_start"
}
```

**All other clients sending `admin_start`:**
- Are **ignored silently**
- Do **not crash the room**

This is **sufficient security for a classroom MVP**.

#### Implementation

```python
async def handle_message(room: Room, player: Player, msg: dict):
    if msg["type"] == "admin_start":
        # Verify leadership
        if player.username != room.leader_name:
            # Silent ignore
            return
        
        # Proceed with game start
        await start_game(room)
```

### 15.7 Minimum Players Requirement

The game **cannot start** unless:

```python
len(room.players) >= 5
```

If the leader attempts to start early:

```json
{
    "error": "Not enough players (minimum is 5)"
}
```

### 15.8 Game Start Sequence (Authoritative)

When the leader sends:

```json
{
    "type": "admin_start"
}
```

The backend performs the following steps **atomically**:

---

#### Step 1: Lock the Room

```python
room.status = "INGAME"
```

- **No new players may join**
- **WebSocket joins are rejected**

---

#### Step 2: Initialize GameState

Reset `GameState` inside the room's `GameEngine`:

```python
room.game_state = GameState()
room.game_state.start_time = time.time()
room.game_state.is_active = True
```

---

#### Step 3: Force Group Distribution (Backend-Only)

**Players do NOT freely choose groups.**

##### Rules

Let:

```python
P = len(room.players)
min_per_group = max(1, P // 3)
```

Each group must have **at least `min_per_group` players**.

A player cannot join a group if doing so would:
1. Prevent another group from reaching its minimum
2. Exceed group capacity

This guarantees **balanced ecosystems**.

##### Example Distribution Logic

```python
def distribute_players_to_groups(players: list[Player]) -> dict[str, list[Player]]:
    """
    Evenly distribute players across three groups.
    """
    random.shuffle(players)
    
    groups = {
        "plankton": [],
        "nekton": [],
        "benthos": []
    }
    
    group_names = ["plankton", "nekton", "benthos"]
    
    for i, player in enumerate(players):
        group = group_names[i % 3]
        groups[group].append(player)
        player.group_selected = group
    
    return groups
```

---

#### Step 4: Spawn Bot Organisms

For each group:

Spawn a **fixed number of bot organisms**.

Example baseline:

```python
BOTS_PER_GROUP = 15
```

All bots use species-based stats. Each bot gets a random species from its group; all spawn with identical `STARTING_ENERGY`:

```python
from app.game.manager import OrganismManager

for group_name in ["plankton", "nekton", "benthos"]:
    for _ in range(BOTS_PER_GROUP):
        organism = OrganismManager.spawn_organism(
            game_state=room.game_state,
            group=group_name,
            controller=None,  # Bot
            species=None,  # Random species from group
        )
        organism.x = random.uniform(0, room.game_state.world_width)
        organism.y = random.uniform(0, room.game_state.world_height)
```

---

#### Step 5: Assign Players to Organisms

For each player:

1. **Randomly select a bot organism** from their assigned group
2. **Transfer control:**

```python
organism.controller = player
```

3. **Remove bot status**
4. **Player now controls that organism**

##### Implementation

```python
def assign_players_to_organisms(room: Room, group_distribution: dict[str, list[Player]]):
    """
    Assign each player to control a bot organism from their group.
    """
    for group_name, players in group_distribution.items():
        # Get all bot organisms in this group
        bot_ids = [
            org_id for org_id in room.game_state.organisms_by_group[group_name]
            if room.game_state.organisms[org_id].controller is None
        ]
        
        # Shuffle for random assignment
        random.shuffle(bot_ids)
        
        for player in players:
            if not bot_ids:
                # Not enough bots (shouldn't happen if spawn logic is correct)
                raise ValueError(f"Not enough bots in {group_name}")
            
            org_id = bot_ids.pop()
            organism = room.game_state.organisms[org_id]
            
            # Transfer control
            organism.controller = player
            player.controlled_organism_id = org_id
```

---

#### Step 6: Start the Game Loop

```python
asyncio.create_task(room.engine.process_intents(room.game_state))
```

From this moment:

- **Game runs for 5 minutes**
- **All actions go through intents**
- **GameEngine becomes the sole state mutator**

---

#### Full Start Sequence Code

```python
async def start_game(room: Room):
    """
    Authoritative game start sequence.
    """
    # Validation
    if len(room.players) < 5:
        await broadcast_error(room, "Not enough players (minimum is 5)")
        return
    
    # Step 1: Lock the room
    room.status = "INGAME"
    
    # Step 2: Initialize GameState
    room.game_state = GameState()
    room.game_state.start_time = time.time()
    room.game_state.is_active = True
    
    # Step 3: Force group distribution
    players = list(room.players.values())
    group_distribution = distribute_players_to_groups(players)
    
    # Step 4: Spawn bot organisms
    for group_name in ["plankton", "nekton", "benthos"]:
        for _ in range(BOTS_PER_GROUP):
            spawn_bot_organism(room.game_state, group_name)
    
    # Step 5: Assign players to organisms
    assign_players_to_organisms(room, group_distribution)
    
    # Step 6: Start the game loop
    asyncio.create_task(room.engine.process_intents(room.game_state))
    
    # Broadcast game start
    await broadcast_game_started(room)
```

### 15.9 Active Gameplay Phase

During active gameplay:

1. **Players send intents via WebSocket**
2. **Bots generate intents** via the `bot_ai_loop()` (see Section 9.2a)
3. **`shared_total_energy` is tracked continuously as players consume energy**
4. **Late join attempts are rejected**
5. **GameEngine processes intents at 20 Hz tick rate**
6. **State broadcaster sends snapshots every ~100ms (2 ticks)**

### 15.10 Game End Handler

The `game_end_monitor()` task monitors game duration and handles game completion:

**Monitoring Logic:**

```python
async def game_end_monitor(room: Room):
    """
    Monitor game state and handle automated game end sequence.
    """
    while room.status == "INGAME":
        # Check if game is over (duration expired or engine stopped)
        if not room.game_state.is_active or not room.engine.running:
            # Game has ended naturally (300 seconds elapsed)
            
            # Step 1: Calculate final scores
            final_scores = room.game_state.shared_total_energy.copy()
            
            # Step 2: Determine winner
            winning_group = max(final_scores, key=final_scores.get)
            elapsed = time.time() - room.game_state.start_time
            
            # Step 3: Broadcast final results
            await broadcast_to_room(room, {
                "type": "game_over",
                "scores": final_scores,
                "winner": winning_group,
                "duration": elapsed
            })
            
            # Step 4: Set room status to FINISHED
            room.status = "FINISHED"
            
            # Step 5: Clear spectator waiting queues
            for group in room.game_state.waiting_players_by_group:
                room.game_state.waiting_players_by_group[group].clear()
            
            # Step 6: Display pause (5 seconds) for players to see final scores
            await asyncio.sleep(5.0)
            
            # Step 7: Auto-reset room to LOBBY for next game
            await reset_room_to_lobby(room)
            
            break
        
        # Check every 100ms
        await asyncio.sleep(0.1)
```

**Auto-Reset on Game End:**
- Automatically transitions from FINISHED → LOBBY
- Players remain in room and can start next game without rejoining
- No manual reset required

### 15.11 Room Reset Sequence

The `reset_room_to_lobby()` function resets a finished game back to lobby:

```python
async def reset_room_to_lobby(room: Room):
    """
    Reset room from FINISHED state back to LOBBY state.
    Ensures clean state for next game.
    """
    # Step 1: Cancel all background tasks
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
    
    # Step 4: Transition room status
    room.status = "LOBBY"
    
    # Step 5: Broadcast lobby state to refresh clients
    await broadcast_to_room(room, room.serialize_lobby())
```

**Reset Guarantees:**
- All background tasks cleanly cancelled (game_end_monitor, state_broadcaster, bot_ai_loop)
- GameState and GameEngine destroyed (no state leakage)
- Players reset to unassigned state but remain in room
- Room ready for new game start

### 15.12 Player Model (Final Reference)

```python
class Player:
    """
    Represents a human player in a room.
    """
    username: str
    total_energy_consumed: float
    group_selected: str  # "plankton", "nekton", "benthos"
    websocket: WebSocket
    controlled_organism_id: int | None  # Set during game start
```

### 15.13 Connection Manager (Per Room)

```python
class ConnectionManager:
    """
    Manages WebSocket connections for a specific room.
    """
    def __init__(self):
        self.connections: dict[str, WebSocket] = {}  # username → ws
    
    async def connect(self, username: str, ws: WebSocket):
        self.connections[username] = ws
    
    def disconnect(self, username: str):
        self.connections.pop(username, None)
    
    async def broadcast(self, data: dict):
        """
        Send data to all connected players in this room.
        """
        disconnected = []
        for username, ws in self.connections.items():
            try:
                await ws.send_json(data)
            except Exception:
                disconnected.append(username)
        
        # Clean up dead connections
        for username in disconnected:
            self.disconnect(username)
```

### Notes for Implementers

1. **All lobby logic is outside GameEngine**
2. **GameEngine knows nothing about rooms or players**
3. **Room is the boundary between:**
   - Networking / orchestration
   - Simulation / rules

4. **Each room is isolated** — one room crashing does not affect others

---

## Summary

**PondRegulations** is a:

- **Server-authoritative**
- **Intent-driven**
- **Tick-based**
- **Room-based multiplayer**
- **Ecosystem simulation**

This document defines **canonical behavior** and must be treated as the **source of truth** for all backend implementation decisions.

---

**End of Document**
