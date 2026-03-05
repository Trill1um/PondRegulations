# PondRegulations

A multiplayer WebSocket-based aquatic ecosystem simulation game.

**Version:** 1.0  
**Game Type:** Multiplayer real-time strategy  
**Duration:** 5 minutes per game  
**Max Players:** 50

---

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the Server

```bash
uvicorn app.main:app --reload
```

The server will start at `http://127.0.0.1:8000`

### 3. Play Using the Web Frontend

#### Option A: Single Browser (Demo Mode)

1. Open `http://127.0.0.1:8000` in your browser
2. Enter a username and click **Create New Room**
3. Note the 6-character room code (e.g., `PJW92X`)
4. Open 4+ more browser tabs/windows to `http://127.0.0.1:8000`
5. In each tab, enter a different username and click **Join Existing Room**
6. Enter the room code from step 3
7. Once you have 5+ players, the leader (first player) can click **Start Game**
8. Control your organism using the buttons or keyboard shortcuts (WASD/Arrows, R, P)

#### Option B: Multiple Players (LAN Demo)

1. Start the server on one machine (host)
2. Each player opens `http://<host-ip>:8000` in their browser
3. First player creates a room, shares the room code
4. Other players join using that code
5. Leader starts when 5+ players are ready

---

## Web Frontend Features

The browser-based frontend provides:

- **Home Screen**: Create or join rooms
- **Lobby**: See all players, room code, and wait for game start
- **Game Screen**: Live game visualization with:
  - Real-time organism list
  - Group energy scores
  - Timer countdown
  - Your organism stats
  - Movement and action controls
  - Event log
- **Game Over**: Final scores and automatic return to lobby

### Keyboard Shortcuts (During Game)

- **W / ↑**: Move up
- **S / ↓**: Move down
- **A / ←**: Move left
- **D / →**: Move right
- **R**: Reproduce
- **P**: Photosynthesize (Plankton only)

---

## API Endpoints (For Custom Clients)

### Create Room

```http
POST /create-room
Content-Type: application/json

{
  "username": "Alice"
}
```

**Response:**
```json
{
  "ok": true,
  "room_id": "PJW92X",
  "leader": true,
  "username": "Alice",
  "join_url": "ws://localhost:8000/ws/PJW92X"
}
```

### Join Room

```http
POST /join-room
Content-Type: application/json

{
  "room_id": "PJW92X",
  "username": "Bob"
}
```

**Response (Success):**
```json
{
  "ok": true,
  "room_id": "PJW92X",
  "username": "Bob",
  "leader": false,
  "player_count": 2
}
```

**Response (Failure):**
```json
{
  "ok": false,
  "reason": "room_not_found" | "game_in_progress" | "room_full"
}
```

### Health Check

```http
GET /health
```

**Response:**
```json
{
  "status": "ok",
  "rooms_active": 3,
  "version": "1.0.0"
}
```

### List Rooms (Debug)

```http
GET /rooms
```

Returns all active rooms and their player counts.

---

## WebSocket Protocol

### Connection

```
ws://localhost:8000/ws/{ROOM_ID}
```

After connecting, immediately send:

```json
{
  "username": "YourUsername"
}
```

### Server → Client Messages

#### Connected
```json
{
  "type": "connected",
  "room_id": "PJW92X",
  "username": "Alice",
  "leader": true,
  "player_count": 5
}
```

#### Lobby Update
```json
{
  "type": "lobby_update",
  "room_id": "PJW92X",
  "leader": "Alice",
  "player_count": 5,
  "players": { ... }
}
```

#### Game Started
```json
{
  "type": "game_started",
  "room_id": "PJW92X",
  "your_organism_id": 42,
  "message": "Game has begun!"
}
```

#### State Update (Every ~100ms)
```json
{
  "type": "state_update",
  "tick": 234,
  "time_elapsed": 11.7,
  "time_remaining": 288.3,
  "organisms": [
    {
      "id": 42,
      "x": 150.5,
      "y": 200.3,
      "size": 5.0,
      "energy": 120.5,
      "group": "plankton",
      "species": "Diatom",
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

#### Game Over
```json
{
  "type": "game_over",
  "winner": "plankton",
  "scores": {
    "plankton": 25000.0,
    "nekton": 18000.0,
    "benthos": 15000.0
  },
  "duration": 300.0
}
```

### Client → Server Intents

#### Start Game (Leader Only)
```json
{
  "type": "admin_start"
}
```

#### Move
```json
{
  "type": "move",
  "dx": 1.0,
  "dy": 0.0
}
```

#### Consume
```json
{
  "type": "consume",
  "target_id": 15
}
```

#### Reproduce
```json
{
  "type": "reproduce"
}
```

#### Photosynthesize (Plankton Only)
```json
{
  "type": "photosynthesize"
}
```

---

## Game Mechanics

### Organisms & Groups

- **Plankton**: Photosynthesizers. Can generate energy and consume smaller organisms.
- **Nektos**: Hunters. Must consume other organisms (must be larger than target).
- **Benthos**: Scavengers. Can eat dead organisms (no size restriction) or smaller living organisms.

### Scoring

Each group accumulates `shared_total_energy`. The group with the highest energy at game end wins.

### Game Duration

5 minutes (300 seconds)

---

## Architecture

### Project Structure

```
app/
├── main.py              # FastAPI entry point, room management, WebSocket
├── game/
│   ├── state.py         # GameState (central data authority)
│   ├── engine.py        # GameEngine (20 Hz loop)
│   ├── organisms.py     # AquaticOrganism classes
│   ├── species.py       # Species definitions
│   ├── room.py          # Room & Player models
│   └── manager.py       # OrganismManager
├── ws/
│   └── game_ws.py       # Legacy WebSocket handlers (unused)
└── utils/
    └── __init__.py
frontend/
├── index.html           # Web frontend UI
├── app.js               # Frontend JavaScript logic
└── styles.css           # Styling
```

### Core Principles

1. **Server Authority**: All state mutations happen in GameEngine only.
2. **Intent-Driven**: Clients send intents, server processes them.
3. **Room-Based**: Each game is isolated in its own room with unique code.
4. **Fixed Tick Rate**: 20 Hz (50ms per tick).
5. **Deterministic**: Same intent order → same outcome.
6. **Respawn System**: Dead players automatically respawn when organisms reproduce.

---

## Logging

The server logs events to console:

```
[pond.app] INFO: Starting PondRegulations...
[pond.app] INFO: Spawned 15 initial organisms
[pond.ws] DEBUG: [abc12345] Enqueued: <Intent type=move ...>
```

---

## Development Notes

- No persistence (games reset on server restart)
- No authentication (first-come-first-served)
- No rollback or time-travel debugging
- Bugs are learning opportunities!

---

## References

See `Skills.md` for full game specification.
See `AquaticEcology.md` for ecosystem mechanics.
