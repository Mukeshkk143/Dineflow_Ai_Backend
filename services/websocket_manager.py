import json
import logging
from typing import Dict, List
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages active WebSocket connections per session and system-wide."""

    def __init__(self) -> None:
        self.active_connections: Dict[str, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, session_id: str) -> None:
        await websocket.accept()
        self.active_connections.setdefault(session_id, []).append(websocket)
        logger.info(
            "WebSocket client connected to session '%s' (total: %d)",
            session_id,
            len(self.active_connections[session_id]),
        )

    def disconnect(self, websocket: WebSocket, session_id: str) -> None:
        if session_id in self.active_connections:
            if websocket in self.active_connections[session_id]:
                self.active_connections[session_id].remove(websocket)
            if not self.active_connections[session_id]:
                del self.active_connections[session_id]
        logger.info("WebSocket client disconnected from session '%s'", session_id)

    async def broadcast_to_session(self, session_id: str, message: dict) -> None:
        if not session_id:
            return
        connections = self.active_connections.get(session_id, [])
        payload = json.dumps(message)
        for connection in list(connections):
            try:
                await connection.send_text(payload)
            except Exception as exc:
                logger.warning("WebSocket broadcast error on session '%s': %s", session_id, exc)
                self.disconnect(connection, session_id)

    async def broadcast_all(self, message: dict) -> None:
        payload = json.dumps(message)
        for session_id, connections in list(self.active_connections.items()):
            for connection in list(connections):
                try:
                    await connection.send_text(payload)
                except Exception as exc:
                    logger.warning("WebSocket broadcast error on session '%s': %s", session_id, exc)
                    self.disconnect(connection, session_id)


ws_manager = ConnectionManager()
