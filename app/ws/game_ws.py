"""
WebSocket handlers: Accept intents from clients and enqueue them to GameEngine.
"""

from fastapi import WebSocket, WebSocketDisconnect
import json
import logging

logger = logging.getLogger("pond.ws")


class ConnectionManager:
    """
    Manages active WebSocket connections.
    Broadcasts game state to all connected clients.
    """

    def __init__(self):
        self.active_connections: dict[str, WebSocket] = {}

    async def connect(self, client_id: str, websocket: WebSocket):
        """Register a new WebSocket connection."""
        await websocket.accept()
        self.active_connections[client_id] = websocket
        logger.info(f"Client {client_id} connected. Total: {len(self.active_connections)}")

    def disconnect(self, client_id: str):
        """Remove a WebSocket connection."""
        self.active_connections.pop(client_id, None)
        logger.info(f"Client {client_id} disconnected. Total: {len(self.active_connections)}")

    async def broadcast(self, message: dict):
        """Broadcast a message to all connected clients."""
        for websocket in self.active_connections.values():
            try:
                await websocket.send_json(message)
            except Exception as e:
                logger.error(f"Error broadcasting to client: {e}")


# Global connection manager (singleton)
connection_manager = ConnectionManager()


async def game_ws_handler(
    websocket: WebSocket,
    game_engine,
):
    """
    WebSocket endpoint handler.
    Receives intents from client and enqueues them to GameEngine.
    """
    from uuid import uuid4
    from app.game.engine import Intent

    client_id = str(uuid4())[:8]

    await connection_manager.connect(client_id, websocket)

    try:
        while True:
            # Wait for message from client
            data = await websocket.receive_json()

            if not data:
                continue

            # Parse intent and enqueue
            try:
                intent = Intent(
                    type=data.get("type", ""),
                    organism_id=data.get("organism_id", 0),
                    organism_group=data.get("organism_group", ""),
                    target_id=data.get("target_id"),
                    target_group=data.get("target_group"),
                    dx=float(data.get("dx", 0.0)),
                    dy=float(data.get("dy", 0.0)),
                )

                # Enqueue to game engine (non-blocking)
                await game_engine.add_intent(intent)

                logger.debug(f"[{client_id}] Enqueued: {intent}")

            except Exception as e:
                logger.error(f"[{client_id}] Invalid intent: {e}")

    except WebSocketDisconnect:
        connection_manager.disconnect(client_id)
        logger.info(f"[{client_id}] Disconnected")
    except Exception as e:
        logger.error(f"[{client_id}] WebSocket error: {e}")
        connection_manager.disconnect(client_id)
