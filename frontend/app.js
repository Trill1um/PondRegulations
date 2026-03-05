// ============================================================================
// PondRegulations Frontend - Vanilla JavaScript Client
// ============================================================================

// Global State
const state = {
    username: null,
    roomId: null,
    isLeader: false,
    ws: null,
    controlledOrganismId: null,
    playerGroup: null,
    gameActive: false,
    organisms: [],
    scores: { plankton: 0, nekton: 0, benthos: 0 },
    visualById: {},
    lastStateUpdateAt: 0,
    animationStarted: false,
    board: {
        canvas: null,
        ctx: null,
        width: 900,
        height: 520
    }
};

// API Configuration
const API_BASE = window.location.origin;
const WS_BASE = API_BASE.replace('http', 'ws');
const WORLD_WIDTH = 1000;
const WORLD_HEIGHT = 1000;
const PHYSICS = {
    inertia: 0.84,
    friction: 0.93,
    anchorPull: 0.16,
    repulsionRadius: 32,
    repulsionStrength: 0.08,
    maxSpeed: 10
};

let moveIntervalId = null;

// ============================================================================
// UI HELPERS
// ============================================================================

function showScreen(screenId) {
    document.querySelectorAll('.screen').forEach(screen => {
        screen.classList.remove('active');
    });
    document.getElementById(screenId).classList.add('active');
}

function showElement(elementId) {
    document.getElementById(elementId).classList.remove('hidden');
}

function hideElement(elementId) {
    document.getElementById(elementId).classList.add('hidden');
}

function setElementText(elementId, text) {
    const element = document.getElementById(elementId);
    if (element) element.textContent = text;
}

function showError(elementId, message) {
    const element = document.getElementById(elementId);
    if (element) {
        element.textContent = message;
        element.classList.remove('hidden');
    }
}

function hideError(elementId) {
    hideElement(elementId);
}

function syncNameIndicators(nameValue) {
    const name = nameValue || state.username || '-';
    setElementText('home-current-name', name);
    setElementText('lobby-you-name', name);
    setElementText('game-you-name', name);
}

function addEventLog(message) {
    const log = document.getElementById('event-log');
    if (!log) return;
    
    const entry = document.createElement('div');
    const timestamp = new Date().toLocaleTimeString();
    entry.textContent = `[${timestamp}] ${message}`;
    log.insertBefore(entry, log.firstChild);
    
    // Keep only last 50 entries
    while (log.children.length > 50) {
        log.removeChild(log.lastChild);
    }
}

function updateConnectionStatus(status, text) {
    const statusBar = document.getElementById('connection-status');
    const statusText = document.getElementById('connection-text');
    
    statusBar.className = 'status-bar';
    if (status === 'connected') {
        statusBar.classList.add('connected');
    } else if (status === 'disconnected') {
        statusBar.classList.add('disconnected');
    }
    
    statusText.textContent = text;
    statusBar.classList.remove('hidden');
    
    if (status === 'connected') {
        setTimeout(() => statusBar.classList.add('hidden'), 3000);
    }
}

function initializeBoard() {
    if (state.board.canvas) return;

    const canvas = document.getElementById('pond-canvas');
    if (!canvas) return;

    state.board.canvas = canvas;
    state.board.ctx = canvas.getContext('2d');
    
    // Set fixed canvas size for consistent zoom
    state.board.width = 900;
    state.board.height = 900;  // 1:1 aspect ratio with world
    
    state.board.canvas.width = state.board.width;
    state.board.canvas.height = state.board.height;
}

function updateBoardSize() {
    if (!state.board.canvas) return;
    const rect = state.board.canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;

    const width = Math.max(320, Math.floor(rect.width));
    const height = Math.max(240, Math.floor(rect.height));

    state.board.width = width;
    state.board.height = height;

    state.board.canvas.width = Math.floor(width * ratio);
    state.board.canvas.height = Math.floor(height * ratio);
    state.board.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
}

function worldToCanvas(x, y) {
    return {
        x: (x / WORLD_WIDTH) * state.board.width,
        y: (y / WORLD_HEIGHT) * state.board.height
    };
}

function colorForGroup(group) {
    if (group === 'plankton') return '#89e08f';
    if (group === 'nekton') return '#7cc2ff';
    if (group === 'benthos') return '#ffad86';
    return '#e2e8f0';
}

function drawGrid(ctx) {
    const step = 40;
    ctx.strokeStyle = 'rgba(255,255,255,0.10)';
    ctx.lineWidth = 1;

    for (let x = 0; x <= state.board.width; x += step) {
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, state.board.height);
        ctx.stroke();
    }

    for (let y = 0; y <= state.board.height; y += step) {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(state.board.width, y);
        ctx.stroke();
    }
}

function updateVisualCache(organisms) {
    const seen = new Set();
    const now = performance.now();

    organisms.forEach(org => {
        seen.add(org.id);
        const existing = state.visualById[org.id];
        if (!existing) {
            state.visualById[org.id] = {
                x: org.x,
                y: org.y,
                vx: 0,
                vy: 0,
                tx: org.x,
                ty: org.y,
                radius: Math.max(4, org.size || 4),
                group: org.group,
                alive: org.alive,
                species: org.species,
                energy: org.energy,
                updatedAt: now
            };
            return;
        }

        const inferredVx = org.x - existing.tx;
        const inferredVy = org.y - existing.ty;
        existing.tx = org.x;
        existing.ty = org.y;
        existing.vx = existing.vx * 0.5 + inferredVx * 0.5;
        existing.vy = existing.vy * 0.5 + inferredVy * 0.5;
        existing.radius = Math.max(4, org.size || 4);
        existing.group = org.group;
        existing.alive = org.alive;
        existing.species = org.species;
        existing.energy = org.energy;
        existing.updatedAt = now;

        if (org.id === state.controlledOrganismId) {
            existing.x = org.x;
            existing.y = org.y;
            existing.tx = org.x;
            existing.ty = org.y;
            existing.vx = 0;
            existing.vy = 0;
        }
    });

    Object.keys(state.visualById).forEach(key => {
        const id = Number(key);
        if (!seen.has(id)) {
            delete state.visualById[id];
        }
    });
}

function applyHybridMotion() {
    const ids = Object.keys(state.visualById).map(Number);

    ids.forEach(id => {
        const item = state.visualById[id];
        if (!item) return;

        if (id === state.controlledOrganismId) {
            item.x = item.tx;
            item.y = item.ty;
            item.vx = 0;
            item.vy = 0;
            return;
        }

        item.vx = item.vx * PHYSICS.inertia;
        item.vy = item.vy * PHYSICS.inertia;

        item.vx += (item.tx - item.x) * PHYSICS.anchorPull;
        item.vy += (item.ty - item.y) * PHYSICS.anchorPull;
    });

    for (let i = 0; i < ids.length; i++) {
        for (let j = i + 1; j < ids.length; j++) {
            const a = state.visualById[ids[i]];
            const b = state.visualById[ids[j]];
            if (!a || !b) continue;

            if (ids[i] === state.controlledOrganismId || ids[j] === state.controlledOrganismId) {
                continue;
            }

            const dx = a.x - b.x;
            const dy = a.y - b.y;
            const distance = Math.hypot(dx, dy);
            if (distance === 0 || distance > PHYSICS.repulsionRadius) continue;

            const force = ((PHYSICS.repulsionRadius - distance) / PHYSICS.repulsionRadius) * PHYSICS.repulsionStrength;
            const nx = dx / distance;
            const ny = dy / distance;

            a.vx += nx * force;
            a.vy += ny * force;
            b.vx -= nx * force;
            b.vy -= ny * force;
        }
    }

    ids.forEach(id => {
        const item = state.visualById[id];
        if (!item) return;

        item.vx *= PHYSICS.friction;
        item.vy *= PHYSICS.friction;

        const speed = Math.hypot(item.vx, item.vy);
        if (speed > PHYSICS.maxSpeed) {
            const s = PHYSICS.maxSpeed / speed;
            item.vx *= s;
            item.vy *= s;
        }

        item.x += item.vx;
        item.y += item.vy;

        item.x = Math.max(0, Math.min(WORLD_WIDTH, item.x));
        item.y = Math.max(0, Math.min(WORLD_HEIGHT, item.y));
    });
}

function renderBoard() {
    if (!state.board.ctx || !state.board.canvas) return;
    const ctx = state.board.ctx;

    ctx.clearRect(0, 0, state.board.width, state.board.height);
    drawGrid(ctx);

    const visuals = Object.entries(state.visualById);
    visuals.forEach(([idText, visual]) => {
        const id = Number(idText);
        const pos = worldToCanvas(visual.x, visual.y);
        const radius = Math.max(3, Math.min(16, visual.radius));

        ctx.beginPath();
        ctx.arc(pos.x, pos.y, radius, 0, Math.PI * 2);
        ctx.fillStyle = colorForGroup(visual.group);
        ctx.globalAlpha = visual.alive ? 0.92 : 0.35;
        ctx.fill();
        ctx.globalAlpha = 1;

        ctx.lineWidth = 1.5;
        ctx.strokeStyle = 'rgba(255,255,255,0.45)';
        ctx.stroke();

        if (id === state.controlledOrganismId) {
            ctx.beginPath();
            ctx.arc(pos.x, pos.y, radius + 5, 0, Math.PI * 2);
            ctx.strokeStyle = '#ffd54f';
            ctx.lineWidth = 2.5;
            ctx.stroke();

            ctx.fillStyle = '#ffe082';
            ctx.font = 'bold 12px Segoe UI';
            ctx.fillText('◎ YOU', pos.x + radius + 6, pos.y - radius - 4);
        }
    });
}

function animateBoard() {
    if (!state.animationStarted) return;
    applyHybridMotion();
    renderBoard();
    requestAnimationFrame(animateBoard);
}

// ============================================================================
// HTTP API CALLS
// ============================================================================

async function createRoom(username) {
    try {
        const response = await fetch(`${API_BASE}/create-room`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username })
        });
        
        const data = await response.json();
        
        if (data.ok) {
            state.username = username;
            state.roomId = data.room_id;
            state.isLeader = data.leader;
            syncNameIndicators(username);
            return { success: true, data };
        } else {
            return { success: false, error: data.reason || 'Unknown error' };
        }
    } catch (error) {
        console.error('Create room error:', error);
        return { success: false, error: error.message };
    }
}

async function joinRoom(username, roomId) {
    try {
        const response = await fetch(`${API_BASE}/join-room`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, room_id: roomId.toUpperCase() })
        });
        
        const data = await response.json();
        
        if (data.ok) {
            state.username = username;
            state.roomId = data.room_id;
            state.isLeader = data.leader;
            syncNameIndicators(username);
            return { success: true, data };
        } else {
            return { success: false, error: data.reason || 'Unknown error' };
        }
    } catch (error) {
        console.error('Join room error:', error);
        return { success: false, error: error.message };
    }
}

// ============================================================================
// WEBSOCKET CONNECTION
// ============================================================================

function connectWebSocket() {
    if (!state.roomId || !state.username) {
        return;
    }
    
    const wsUrl = `${WS_BASE}/ws/${state.roomId}`;
    
    state.ws = new WebSocket(wsUrl);
    
    state.ws.onopen = () => {
        updateConnectionStatus('connecting', 'Connected! Authenticating...');
        
        // Send initial username message (required by backend)
        state.ws.send(JSON.stringify({ username: state.username }));
    };
    
    state.ws.onmessage = (event) => {
        try {
            const message = JSON.parse(event.data);
            handleWebSocketMessage(message);
        } catch (error) {
            void error;
            addEventLog('❌ Failed to parse server message');
        }
    };
    
    state.ws.onerror = (error) => {
        void error;
        updateConnectionStatus('disconnected', 'Connection error');
    };
    
    state.ws.onclose = (event) => {
        updateConnectionStatus('disconnected', `Disconnected: ${event.reason || 'Connection closed'}`);
        state.ws = null;
    };
}

function sendWebSocketMessage(message) {
    addEventLog(`🔌 sendWebSocketMessage: ws=${state.ws ? 'exists' : 'null'}, readyState=${state.ws ? state.ws.readyState : 'N/A'}`);
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
        addEventLog(`✅ Sending: ${JSON.stringify(message)}`);
        state.ws.send(JSON.stringify(message));
    } else {
        addEventLog(`❌ Not connected to server (ws=${state.ws}, readyState=${state.ws ? state.ws.readyState : 'null'})`);
    }
}

// ============================================================================
// WEBSOCKET MESSAGE HANDLERS
// ============================================================================

function handleWebSocketMessage(message) {
    const type = message.type || message.error;
    
    switch (type) {
        case 'connected':
            handleConnected(message);
            break;
        case 'lobby_update':
            handleLobbyUpdate(message);
            break;
        case 'game_started':
            handleGameStarted(message);
            break;
        case 'state_update':
            handleStateUpdate(message);
            break;
        case 'move_applied':
            handleMoveApplied(message);
            break;
        case 'game_over':
            handleGameOver(message);
            break;
        case 'error':
            handleError(message);
            break;
        case 'invalid_username':
        case 'game_not_started':
            handleError(message);
            break;
        default:
            break;
    }
}

function handleConnected(message) {
    void message;
    updateConnectionStatus('connected', '✓ Connected to room');
    // Lobby update will come next
}

function handleLobbyUpdate(message) {
    syncNameIndicators(state.username);
    
    // Update UI
    setElementText('lobby-room-code', message.room_id);
    setElementText('lobby-player-count', message.player_count);
    
    // Show/hide leader badge and start button
    if (message.leader === state.username) {
        showElement('lobby-leader-badge');
        showElement('start-game-btn');
        
        // Enable start button only if 5+ players
        const startBtn = document.getElementById('start-game-btn');
        if (message.player_count >= 5) {
            startBtn.disabled = false;
            startBtn.textContent = 'Start Game';
        } else {
            startBtn.disabled = true;
            startBtn.textContent = `Start Game (Need ${5 - message.player_count} more)`;
        }
    } else {
        hideElement('lobby-leader-badge');
        hideElement('start-game-btn');
    }
    
    // Update player list
    const playersList = document.getElementById('lobby-players');
    playersList.innerHTML = '';
    
    if (message.players) {
        Object.values(message.players).forEach(player => {
            const li = document.createElement('li');
            const name = player.username;
            const badge = (name === message.leader) ? '👑 ' : '';
            const isMe = name === state.username;
            if (isMe) {
                li.classList.add('you');
            }
            li.textContent = isMe ? `${badge}${name} (You)` : `${badge}${name}`;
            playersList.appendChild(li);
        });
    }
    
    // Update status message
    const statusMsg = document.getElementById('lobby-status');
    if (message.player_count < 5) {
        statusMsg.textContent = `Waiting for ${5 - message.player_count} more player(s) to start...`;
    } else {
        statusMsg.textContent = `Ready to start! (${message.player_count} players)`;
    }
    
    // Show lobby screen
    showScreen('lobby-screen');
}

function handleGameStarted(message) {
    addEventLog(`📣 handleGameStarted called: organism_id=${message.your_organism_id}`);
    state.gameActive = true;
    state.controlledOrganismId = message.your_organism_id;
    addEventLog(`✅ state.gameActive=${state.gameActive}, state.controlledOrganismId=${state.controlledOrganismId}`);
    syncNameIndicators(state.username);
    initializeBoard();
    if (!state.animationStarted) {
        state.animationStarted = true;
        requestAnimationFrame(animateBoard);
    }
    
    addEventLog('🎮 Game started!');
    
    // Show/hide spectating notice
    if (state.controlledOrganismId === null) {
        showElement('spectating-notice');
        hideElement('organism-stats');
        addEventLog('⚠️ You are spectating');
    } else {
        hideElement('spectating-notice');
        showElement('organism-stats');
        addEventLog(`✓ Controlling organism #${state.controlledOrganismId}`);
    }
    
    // Show game screen
    showScreen('game-screen');
}

function handleStateUpdate(message) {
    state.lastStateUpdateAt = performance.now();

    // Update timer
    const timeRemaining = Math.max(0, message.time_remaining || 0);
    const minutes = Math.floor(timeRemaining / 60);
    const seconds = Math.floor(timeRemaining % 60);
    setElementText('game-timer', `${minutes}:${seconds.toString().padStart(2, '0')}`);
    
    // Update scores
    if (message.shared_energy) {
        state.scores = message.shared_energy;
        setElementText('score-plankton', Math.floor(message.shared_energy.plankton));
        setElementText('score-nekton', Math.floor(message.shared_energy.nekton));
        setElementText('score-benthos', Math.floor(message.shared_energy.benthos));
    }
    
    // Update organisms list
    if (message.organisms) {
        state.organisms = message.organisms;
        updateVisualCache(message.organisms);
        updateOrganismsList(message.organisms);
        
        // Update player's organism info
        if (state.controlledOrganismId) {
            const myOrganism = message.organisms.find(o => o.id === state.controlledOrganismId);
            if (myOrganism && myOrganism.alive) {
                updatePlayerOrganismInfo(myOrganism);
            } else {
                // Player organism is dead - show spectating
                showElement('spectating-notice');
                hideElement('organism-stats');
            }
        }
    }
    
    setElementText('organism-count', message.organisms ? message.organisms.length : 0);
}

function updateOrganismsList(organisms) {
    const container = document.getElementById('organisms-container');
    container.innerHTML = '';
    
    // Sort: player's organism first, then by ID
    const sorted = [...organisms].sort((a, b) => {
        if (a.id === state.controlledOrganismId) return -1;
        if (b.id === state.controlledOrganismId) return 1;
        return a.id - b.id;
    });
    
    sorted.forEach(org => {
        const div = document.createElement('div');
        div.className = `organism-item ${org.group}`;
        
        if (org.id === state.controlledOrganismId) {
            div.classList.add('player');
        }
        
        if (!org.alive) {
            div.classList.add('dead');
        }
        
        const status = org.alive ? '✓' : '💀';
        div.textContent = `${status} [ID:${org.id}] ${org.species || org.group} | Energy: ${Math.floor(org.energy)} | Pos: (${Math.floor(org.x)}, ${Math.floor(org.y)})`;
        
        container.appendChild(div);
    });
}

function updatePlayerOrganismInfo(organism) {
    state.playerGroup = organism.group;
    
    setElementText('org-id', organism.id);
    setElementText('org-group', organism.group);
    setElementText('org-species', organism.species || 'Unknown');
    setElementText('org-energy', Math.floor(organism.energy));
    setElementText('org-x', Math.floor(organism.x));
    setElementText('org-y', Math.floor(organism.y));
    
    // Show/hide photosynthesize button based on group
    if (organism.group === 'plankton') {
        showElement('photosynthesize-btn');
    } else {
        hideElement('photosynthesize-btn');
    }
}

function getCurrentOrganismData() {
    if (!state.controlledOrganismId) return null;
    return state.organisms.find(org => org.id === state.controlledOrganismId) || null;
}

function applyLocalDebugGridMove(dx, dy) {
    if (!state.controlledOrganismId) return null;

    const visual = state.visualById[state.controlledOrganismId];
    if (!visual) return null;

    const step = 2;
    const nextX = Math.max(0, Math.min(WORLD_WIDTH, visual.x + (dx * step)));
    const nextY = Math.max(0, Math.min(WORLD_HEIGHT, visual.y + (dy * step)));

    visual.x = nextX;
    visual.y = nextY;
    visual.tx = nextX;
    visual.ty = nextY;

    return { x: nextX, y: nextY };
}

function handleGameOver(message) {
    state.gameActive = false;
    
    // Show overlay
    const overlay = document.getElementById('game-over-overlay');
    const messageDiv = document.getElementById('game-over-message');
    const scoresDiv = document.getElementById('final-scores');
    
    messageDiv.innerHTML = `<h2>Winner: ${message.winner.toUpperCase()}</h2>`;
    
    scoresDiv.innerHTML = `
        <div class="score-item plankton">
            <span>Plankton:</span> <strong>${Math.floor(message.scores.plankton)}</strong>
        </div>
        <div class="score-item nekton">
            <span>Nekton:</span> <strong>${Math.floor(message.scores.nekton)}</strong>
        </div>
        <div class="score-item benthos">
            <span>Benthos:</span> <strong>${Math.floor(message.scores.benthos)}</strong>
        </div>
    `;
    
    overlay.classList.remove('hidden');
    
    addEventLog(`🏆 Game Over! Winner: ${message.winner}`);
    
    // Hide overlay and return to lobby after 8 seconds
    setTimeout(() => {
        overlay.classList.add('hidden');
    }, 8000);
}

function handleError(message) {
    const errorText = message.message || message.error || 'Unknown error';
    addEventLog(`❌ Error: ${errorText}`);
}

function handleMoveApplied(message) {
    if (!state.controlledOrganismId || message.organism_id !== state.controlledOrganismId) {
        return;
    }

    addEventLog(
        `✅ Server move applied t=${message.tick} | authPos=(${Math.floor(message.x)},${Math.floor(message.y)}) ` +
        `in=(${Number(message.dx).toFixed(1)},${Number(message.dy).toFixed(1)})`
    );

    const visual = state.visualById[state.controlledOrganismId];
    if (visual) {
        visual.x = message.x;
        visual.y = message.y;
        visual.tx = message.x;
        visual.ty = message.y;
        visual.vx = 0;
        visual.vy = 0;
    }
}

// ============================================================================
// GAME CONTROLS
// ============================================================================

function sendMoveIntent(dx, dy) {
    addEventLog(`🔍 sendMoveIntent called: dx=${dx}, dy=${dy}, gameActive=${state.gameActive}, organism=${state.controlledOrganismId}`);
    
    if (!state.controlledOrganismId || !state.gameActive) {
        addEventLog(`❌ Cannot move: not controlling an organism (organism=${state.controlledOrganismId}, gameActive=${state.gameActive})`);
        return;
    }

    const currentOrganism = getCurrentOrganismData();
    const currentVisual = state.controlledOrganismId
        ? state.visualById[state.controlledOrganismId]
        : null;
    const beforeData = currentOrganism
        ? `id=${currentOrganism.id} group=${currentOrganism.group} energy=${Math.floor(currentOrganism.energy)} authPos=(${Math.floor(currentOrganism.x)},${Math.floor(currentOrganism.y)})`
        : `id=${state.controlledOrganismId} authPos=unavailable`;
    const visualData = currentVisual
        ? ` visualPos=(${Math.floor(currentVisual.x)},${Math.floor(currentVisual.y)})`
        : ' visualPos=unavailable';

    addEventLog(`🕹️ Move button pressed: (${dx}, ${dy}) | ${beforeData}${visualData}`);

    // Only send intent; position updates come from server via handleMoveApplied
    addEventLog(`📤 Sending ws message: {type: move, dx: ${dx}, dy: ${dy}}`);
    sendWebSocketMessage({
        type: 'move',
        dx: dx,
        dy: dy
    });
}

function startContinuousMove(dx, dy) {
    addEventLog(`🔘 startContinuousMove called: dx=${dx}, dy=${dy}`);
    stopContinuousMove();
    sendMoveIntent(dx, dy);
    moveIntervalId = setInterval(() => {
        sendMoveIntent(dx, dy);
    }, 110);
}

function stopContinuousMove() {
    if (moveIntervalId !== null) {
        clearInterval(moveIntervalId);
        moveIntervalId = null;
    }
}

function sendConsumeIntent() {
    if (!state.controlledOrganismId || !state.gameActive) {
        addEventLog('❌ Cannot consume: not controlling an organism');
        return;
    }
    
    // Find my organism
    const myOrg = state.organisms.find(o => o.id === state.controlledOrganismId);
    if (!myOrg) {
        addEventLog('❌ Cannot find your organism');
        return;
    }
    
    // Find nearest organism we can eat (smaller or similar size)
    const consumeRange = 150; // Max distance to consume from
    let target = null;
    let minDist = consumeRange;
    
    state.organisms.forEach(org => {
        if (org.id === state.controlledOrganismId) return; // Skip self
        
        // Distance check
        const dx = org.x - myOrg.x;
        const dy = org.y - myOrg.y;
        const dist = Math.sqrt(dx*dx + dy*dy);
        
        if (dist > consumeRange) return; // Out of range
        
        // Size check: can only eat smaller or equal
        if (org.size > myOrg.size) return; // Too big
        
        // Find closest
        if (dist < minDist) {
            minDist = dist;
            target = org;
        }
    });
    
    if (!target) {
        addEventLog('❌ No target in range. Move closer to smaller organisms.');
        return;
    }
    
    sendWebSocketMessage({
        type: 'consume',
        target_id: target.id
    });
    
    addEventLog(`🍴 Consume target: #${target.id} (dist=${minDist.toFixed(0)})`);
}


function sendReproduceIntent() {
    if (!state.controlledOrganismId || !state.gameActive) {
        addEventLog('❌ Cannot reproduce: not controlling an organism');
        return;
    }
    
    sendWebSocketMessage({
        type: 'reproduce'
    });
    
    addEventLog('🔄 Reproduce attempt');
}

function sendPhotosynthesizeIntent() {
    if (!state.controlledOrganismId || !state.gameActive) {
        addEventLog('❌ Cannot photosynthesize: not controlling an organism');
        return;
    }
    
    if (state.playerGroup !== 'plankton') {
        addEventLog('❌ Only plankton can photosynthesize');
        return;
    }
    
    sendWebSocketMessage({
        type: 'photosynthesize'
    });
    
    addEventLog('☀️ Photosynthesize');
}

function sendStartGame() {
    if (!state.isLeader) {
        addEventLog('❌ Only the leader can start the game');
        return;
    }
    
    sendWebSocketMessage({
        type: 'admin_start'
    });
    
    addEventLog('🎮 Starting game...');
}

// ============================================================================
// EVENT LISTENERS
// ============================================================================

function setupEventListeners() {
    const usernameInput = document.getElementById('username-input');
    usernameInput.addEventListener('input', (event) => {
        const value = event.target.value.trim();
        syncNameIndicators(value);
    });

    // Home screen - Create room
    document.getElementById('create-room-btn').addEventListener('click', async () => {
        hideError('home-error');
        const username = document.getElementById('username-input').value.trim();
        
        if (!username) {
            showError('home-error', 'Please enter a username');
            return;
        }
        
        const result = await createRoom(username);
        
        if (result.success) {
            connectWebSocket();
        } else {
            showError('home-error', `Failed to create room: ${result.error}`);
        }
    });
    
    // Home screen - Show join form
    document.getElementById('join-room-btn').addEventListener('click', () => {
        const joinForm = document.getElementById('join-room-form');
        joinForm.classList.toggle('hidden');
    });
    
    // Home screen - Join room submit
    document.getElementById('join-room-submit-btn').addEventListener('click', async () => {
        hideError('home-error');
        const username = document.getElementById('username-input').value.trim();
        const roomCode = document.getElementById('room-code-input').value.trim().toUpperCase();
        
        if (!username) {
            showError('home-error', 'Please enter a username');
            return;
        }
        
        if (!roomCode || roomCode.length !== 6) {
            showError('home-error', 'Please enter a 6-character room code');
            return;
        }
        
        const result = await joinRoom(username, roomCode);
        
        if (result.success) {
            connectWebSocket();
        } else {
            showError('home-error', `Failed to join room: ${result.error}`);
        }
    });
    
    // Lobby - Start game (leader only)
    document.getElementById('start-game-btn').addEventListener('click', () => {
        sendStartGame();
    });
    
    // Lobby - Leave
    document.getElementById('leave-lobby-btn').addEventListener('click', () => {
        if (state.ws) {
            state.ws.close();
        }
        location.reload();
    });
    
    // Game controls - Movement (click once + press-and-hold)
    const moveBindings = [
        { id: 'move-up-btn', dx: 0, dy: -1 },
        { id: 'move-down-btn', dx: 0, dy: 1 },
        { id: 'move-left-btn', dx: -1, dy: 0 },
        { id: 'move-right-btn', dx: 1, dy: 0 }
    ];

    moveBindings.forEach(binding => {
        const button = document.getElementById(binding.id);

        button.addEventListener('pointerdown', (event) => {
            addEventLog(`👇 pointerdown on button: ${binding.id}`);
            event.preventDefault();
            if (button.setPointerCapture) {
                button.setPointerCapture(event.pointerId);
            }
            startContinuousMove(binding.dx, binding.dy);
        });

        button.addEventListener('pointerup', stopContinuousMove);
        button.addEventListener('pointerleave', stopContinuousMove);
        button.addEventListener('pointercancel', stopContinuousMove);
    });

    document.addEventListener('pointerup', stopContinuousMove);
    
    // Game controls - Actions
    document.getElementById('consume-btn').addEventListener('click', () => {
        sendConsumeIntent();
    });
    
    document.getElementById('reproduce-btn').addEventListener('click', () => {
        sendReproduceIntent();
    });
    
    document.getElementById('photosynthesize-btn').addEventListener('click', () => {
        sendPhotosynthesizeIntent();
    });
    
    // Keyboard shortcuts for game
    document.addEventListener('keydown', (e) => {
        if (!state.gameActive || !state.controlledOrganismId) return;
        
        switch(e.key.toLowerCase()) {
            case 'w':
            case 'arrowup':
                sendMoveIntent(0, -1);
                break;
            case 's':
            case 'arrowdown':
                sendMoveIntent(0, 1);
                break;
            case 'a':
            case 'arrowleft':
                sendMoveIntent(-1, 0);
                break;
            case 'd':
            case 'arrowright':
                sendMoveIntent(1, 0);
                break;
            case 'r':
                sendReproduceIntent();
                break;
            case 'p':
                if (state.playerGroup === 'plankton') {
                    sendPhotosynthesizeIntent();
                }
                break;
        }
    });
}

// ============================================================================
// INITIALIZATION
// ============================================================================

document.addEventListener('DOMContentLoaded', () => {
    syncNameIndicators('-');
    initializeBoard();
    setupEventListeners();
    showScreen('home-screen');
});
