# Demo Guide - PondRegulations Frontend

## Quick Demo Setup (5 Players in One Browser)

### Step 1: Start the Server
```bash
uvicorn app.main:app --reload
```

Wait for:
```
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
```

### Step 2: Open Multiple Browser Windows

Open **5 separate browser windows or tabs** to:
```
http://127.0.0.1:8000
```

### Step 3: Create Room (Player 1)

In the **first tab**:
1. Enter username: `Player1`
2. Click **Create New Room**
3. **Write down the 6-character room code** (e.g., `ABC123`)
4. You'll see the lobby screen with "👑 You are the leader"

### Step 4: Join Room (Players 2-5)

In **tabs 2, 3, 4, and 5**:
1. Enter username: `Player2`, `Player3`, `Player4`, `Player5`
2. Click **Join Existing Room**
3. Enter the room code from Step 3
4. Click **Join**
5. You'll see the lobby with all players listed

### Step 5: Start Game (Leader Only)

Back in **Player1's tab** (the leader):
1. Wait until you see "Ready to start! (5 players)"
2. Click **Start Game**
3. All 5 tabs will transition to the game screen

### Step 6: Play the Game

Each player will see:
- **Timer**: 5:00 countdown
- **Group Scores**: Plankton, Nekton, Benthos
- **Your Organism**: ID, Group, Species, Energy, Position
- **Controls**: Movement buttons and actions
- **Organisms List**: All living organisms in the pond
- **Event Log**: Recent actions

#### Try These Actions:

**Movement** (All players):
- Click ⬆️⬇️⬅️➡️ buttons OR use WASD/Arrow keys

**Photosynthesize** (Plankton only):
- Click ☀️ Photosynthesize button OR press `P`
- Gains energy without consuming

**Reproduce** (All players):
- Click 🔄 Reproduce button OR press `R`
- Creates a new organism (costs energy)

**Consume** (All players):
- Enter a target organism ID number
- Click 🍴 Consume
- Must be larger than target (except Benthos scavenging dead organisms)

### Step 7: Game Over

After 5 minutes:
1. A "Game Over" overlay will appear
2. Shows the winning group and final scores
3. All players automatically return to lobby
4. You can start a new game immediately!

---

## Demo Script for Presentation

### Intro (30 seconds)
"PondRegulations is a multiplayer ecosystem simulation where up to 50 players compete as organisms in three ecological groups: Plankton, Nekton, and Benthos. Each group has unique abilities, and the goal is to accumulate the most energy in 5 minutes."

### Live Demo (2-3 minutes)

1. **Show Room Creation** (15 seconds)
   - "Here I'm creating a room with a unique code that others can join"
   - Point out the 6-character room code

2. **Show Lobby** (15 seconds)
   - "Players join the lobby and we can see everyone here"
   - "The leader (shown with 👑) starts the game when ready"
   - "We need at least 5 players to begin"

3. **Start Game** (15 seconds)
   - "When we start, each player is randomly assigned to a group"
   - "Along with players, 45 bot organisms populate the ecosystem"
   - Point out the timer, scores, and organism list

4. **Show Gameplay** (60-90 seconds)
   - **Movement**: "I can move my organism around the pond"
   - **Photosynthesize** (if Plankton): "As plankton, I can generate energy from sunlight"
   - **Consume**: "I can eat other organisms to gain their energy"
   - **Reproduce**: "I can create offspring, which helps my group grow"
   - Point out the live updating organism list and scores

5. **Show Architecture** (30 seconds)
   - "Behind the scenes, a server-authoritative game engine runs at 20Hz"
   - "All players send 'intents' which are validated and processed in order"
   - "The state is broadcast to all players ~10 times per second"
   - "This ensures fair play—no client-side manipulation possible"

6. **Wrap Up** (15 seconds)
   - "After 5 minutes, the group with the most total energy wins"
   - "Players can immediately start a new game in the same room"

---

## Troubleshooting

### Server Won't Start
```bash
# Make sure you're in the right directory
cd PondRegulations

# Check if port 8000 is available
# If not, change the port:
uvicorn app.main:app --reload --port 8001
```

### Browser Can't Connect
- Check the server terminal for errors
- Try opening `http://127.0.0.1:8000/health` - should return JSON
- Clear browser cache and refresh

### WebSocket Connection Fails
- Ensure the server is running
- Check browser console (F12) for errors
- Room might be full (50 player max) or game already started

### "Need 5+ Players" Message
- You need at least 5 total players in the lobby
- Use multiple browser tabs/windows to simulate players
- Or have actual players join from different devices

### Controls Not Working
- Make sure you're controlling an organism (not spectating)
- Check the "Your Organism" panel - if it shows "⚠️ Spectating", your organism is dead
- You'll automatically respawn when a new organism is born in your group

---

## Technical Details

### Frontend Stack
- **HTML/CSS/JavaScript** (Vanilla, no frameworks)
- **WebSocket** for real-time communication
- **Fetch API** for HTTP requests

### Backend Stack
- **FastAPI** (Python)
- **WebSockets** for game state broadcasting
- **Asyncio** for concurrent task management

### Game Loop
- **20 Hz tick rate** (50ms per tick)
- **Intent-based** client commands
- **FIFO queue** processing
- **Deterministic** state updates

### Message Flow
```
Browser → HTTP POST /create-room → Server creates room
Browser → WS /ws/{room_id} → Server accepts connection
Browser → {"username":"..."} → Server authenticates
Server → {"type":"connected",...} → Browser updates UI
Leader → {"type":"admin_start"} → Server starts game
Server → {"type":"state_update",...} → All browsers (every 100ms)
Browser → {"type":"move",...} → Server processes intent
```

---

## Next Steps

- **LAN Demo**: Run server on one machine, have others join via IP
- **Add Features**: Implement the advanced respawn system, mating queues
- **Deploy**: Host on a cloud provider for remote multiplayer
- **Analytics**: Add statistics tracking and replay system
