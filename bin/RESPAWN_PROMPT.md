# Copilot Prompt: Player Organism Death & Respawn System

**Objective:**  
Implement a respawn/spectator system so that when a player's controlled organism dies, the player can continue engaging with the game (either controlling a new organism or spectating while waiting to respawn).

**Context:**  
- Game duration: 5 minutes (300 seconds)
- 3 groups: plankton, nekton, benthos
- Multiple players per group
- Organisms die when energy ≤ 0 (via `_handle_consume` or other mechanisms)
- Each player controls at most one organism at a time
- The game should remain engaging even if a player temporarily loses control

---

## Feature Specification

### 1. Respawn Logic (When Player Organism Dies)

**Trigger:** When an organism is marked dead in `_handle_consume()`:

```python
if target.energy <= 0:
    target.alive = False
    target.controller = None  # ← Player now has no organism
    # ... move to dead_organisms
```

**Action sequence (in order of priority):**

1. **Check for available bot organisms in player's group:**
   - Query: `room.game_state.organisms_by_group[player.group_selected]`
   - Filter: alive organisms where `controller is None` (unclaimed bots)
   - If found: Assign player to first available bot
     - `organism.controller = player`
     - `player.controlled_organism_id = organism.id`
     - Notify player: `{"type": "respawned", "organism_id": organism.id, "reason": "claimed_bot"}`
     - **Done** — Player continues playing immediately

2. **If no bots available, add player to spectator queue:**
   - Add to: `room.spectator_queue[player.group_selected]`
   - Set: `player.controlled_organism_id = None`
   - Notify player: `{"type": "spectating", "reason": "no_bots_available", "group": player.group_selected}`
   - Player remains connected, receives state broadcasts, but cannot send game intents
   - Player waits for a newborn organism

3. **If entire group extinct (no organisms alive or in queue):**
   - All players in that group enter spectator mode
   - Add all to: `room.spectator_queue[group_name]` 
   - Notify all: `{"type": "spectating", "reason": "group_extinct", "group": group_name}`
   - They wait for any player in that group to reproduce

---

### 2. Spectator Queue Data Structure

**Location:** `room.spectator_queue`

**Type:** `dict[str, list[Player]]`

**Example:**
```python
room.spectator_queue = {
    "plankton": [player_alice, player_bob],  # Waiting for newborns
    "nekton": [],
    "benthos": [player_charlie],
}
```

**Initialization:** When room starts game
```python
room.spectator_queue = {
    "plankton": [],
    "nekton": [],
    "benthos": [],
}
```

---

### 3. Respawn on Reproduction

**Trigger:** When a new organism is born:
- In `_asexual_reproduce(parent)` after child is added to `game_state.organisms`
- In `_sexual_reproduce(organism)` after child is created

**Action sequence:**

1. **Check spectator queue for this group:**
   ```python
   group = child.group_belonging
   if room.spectator_queue[group]:  # If waiting players exist
       next_player = room.spectator_queue[group].pop(0)  # FIFO
       child.controller = next_player
       next_player.controlled_organism_id = child.id
       notify_player(next_player, {
           "type": "respawned",
           "organism_id": child.id,
           "reason": "newborn_offspring"
       })
   else:
       # No players waiting, remains a bot
       child.controller = None
   ```

2. **Repeat for each waiting player if multiple newborns born same tick**
   - Each newborn can wake one spectator
   - If waiting_players > newborns, remainder stay queued

---

### 4. Spectator State Handling

**When a player is spectating:**

- **Allowed:**
  - Receive state broadcasts (full GameState snapshots) ✓
  - See all organisms, scores, time remaining ✓
  - Stay WebSocket-connected ✓

- **Disallowed:**
  - Send game intents (move, consume, reproduce, photosynthesize) ✗
  - These should be silently dropped OR return error message

**WebSocket message filtering:**
```python
if player.controlled_organism_id is None:  # Spectator
    if msg_type in ["move", "consume", "reproduce", "photosynthesize"]:
        # Option A: Silently ignore (MVP)
        continue
        # Option B: Notify player
        # await websocket.send_json({"error": "spectating", "message": "..."})
```

---

### 5. Player Disconnect Handling

**When a spectating player disconnects:**
- Remove from `room.spectator_queue[group]`
- If connected again during game, they rejoin as spectator (add to back of queue)

**When a controlling player disconnects:**
- Their organism becomes a bot (controller = None)
- They do NOT auto-rejoin if reconnecting mid-game (keeps things simple for MVP)

---

### 6. WebSocket Message Types (New)

**Server → Client:**

```json
{
  "type": "respawned",
  "organism_id": 42,
  "reason": "claimed_bot | newborn_offspring"
}
```

```json
{
  "type": "spectating",
  "reason": "no_bots_available | group_extinct",
  "group": "plankton"
}
```

---

### 7. Edge Cases & Clarifications

**Q1: What if multiple bots are available? Which one gets assigned?**  
A: The first one found in iteration order (implementation detail). Order doesn't matter for MVP.

**Q2: What if a spectating player's group suddenly has a bot during gameplay?**  
A: Bots are only created via reproduction. The respawn system only checks for bots when a player dies; existing bots are absorbed into the ecosystem as NPCs until a player needs one.

**Q3: What if all organisms die in a group at the exact same tick?**  
A: The `_handle_consume` logic should mark them dead sequentially (FIFO). The last one to die triggers group extinction detection. All players in that group become spectators.

**Q4: Can a newborn organism born to a spectating player immediately serve another spectator?**  
A: Yes. If Player A is spectating and reproduces a bot offspring, that newborn goes to Player A (controller = A). If Player B is also spectating in the same group, Player B stays waiting for the next newborn. (Each newborn = one respawn slot.)

**Q5: Should the spectator queue be cleared when game ends?**  
A: Yes. Every player should be reset when transitioning to FINISHED or when room is reset to LOBBY. Clear all spectator queues.

---

## Implementation Steps (High-Level)

### Step 1: Add spectator queue to Room
```python
class Room:
    def __init__(self, ...):
        # ... existing code
        self.spectator_queue: dict[str, list[Player]] = {}
        
    def init_game(self):
        self.spectator_queue = {
            "plankton": [],
            "nekton": [],
            "benthos": [],
        }
```

### Step 2: Modify `_handle_consume` in GameEngine
- After marking target dead, call new function: `await self._handle_player_death(target, room)`
- This function checks for respawning/spectator logic

### Step 3: Create `_handle_player_death(target, room)` in GameEngine OR in main.py
- This is the respawn logic function (Steps 1-2-3 from section 1 above)
- **Decision:** Should this be in GameEngine or a helper in main.py?
  - **Suggestion:** Keep in main.py as a helper function since it deals with room-level concerns (spectator queue, WebSocket notifications)
  - GameEngine calls: `await handle_player_organism_death(room, dead_organism)`

### Step 4: Modify `_asexual_reproduce` & `_sexual_reproduce`
- After creating child and adding to `game_state.organisms`
- Call: `await self._maybe_respawn_spectator_to_newborn(room, child)`

### Step 5: Modify WebSocket message handler
- Add check: if `player.controlled_organism_id is None`, drop intents

### Step 6: Update game end handler (once you implement it)
- Clear spectator queues when game ends

---

## Suggested Improvements (Not Required for MVP)

1. **Fairness in queue ordering:** Consider randomizing spectator queue on respawn to avoid "same player always gets first dibs"

2. **Spectator idle timeout:** If a player spectates for too long (e.g., > 60 seconds), auto-disconnect them with "idle timeout" message

3. **Queue persistence broadcasts:** Periodically broadcast to spectators their position in queue (e.g., "You are 3rd in line to respawn")

4. **Respawn delay:** Add a 1-2 second delay before a player can take control of a newborn (makes dying feel meaningful, prevents instant re-engage)

5. **Kill streak tracker:** Track which player killed the most organisms (nice stat for scoreboard)

---

## Testing Considerations

1. **Test case:** Player dies, bot available → respawn immediately ✓
2. **Test case:** Player dies, no bot available → add to spectator queue ✓
3. **Test case:** Two players die in same group → both spectate ✓
4. **Test case:** Spectating player's group reproduces → first spectator respawns ✓
5. **Test case:** Entire group extinct → all players spectate, wait for reproduction ✓
6. **Test case:** Spectator sends move intent → silently dropped ✓
7. **Test case:** Game ends → spectator queues cleared, player cannot respawn ✓

---

## Summary

This system ensures:
- ✅ Players stay engaged even after dying
- ✅ Fairness: first-come-first-served respawn queue
- ✅ Low complexity: no complex state machines or timers
- ✅ Ecosystem balance: extinction creates waiting period until reproduction
- ✅ Spectating feels like "waiting to play again" not "game over"

**Next chat:** Implement this feature alongside the game end handler and state broadcaster.
