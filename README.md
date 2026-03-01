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

### 3. Connect a Client

Open a WebSocket connection to:

```
ws://localhost:8000/ws
```

---

## API Endpoints

### Health Check

```http
GET /health
```

Check if the server is running and get basic stats.

### Get Current State

```http
GET /state
```

Get a snapshot of the current game state (organisms, scores, time remaining).

### WebSocket

```
ws://localhost:8000/ws
```

Send intents to control your organism:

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
├── main.py              # FastAPI entry point
├── game/
│   ├── state.py         # GameState (central data authority)
│   ├── engine.py        # GameEngine (20 Hz loop)
│   ├── organisms.py     # AquaticOrganism classes
│   └── manager.py       # OrganismManager
├── ws/
│   └── game_ws.py       # WebSocket handlers
└── utils/
    └── __init__.py
```

### Core Principles

1. **Server Authority**: All state mutations happen in GameEngine only.
2. **Intent-Driven**: Clients send intents, server processes them.
3. **Single-Threaded**: GameEngine runs on main event loop. No locks.
4. **Fixed Tick Rate**: 20 Hz (50ms per tick).
5. **Deterministic**: Same intent order → same outcome.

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
