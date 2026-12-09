from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from services.websocket_manager import ws_manager

router = APIRouter(tags=["websockets"])


async def _handle_ws_loop(websocket: WebSocket, session_id: str) -> None:
    await ws_manager.connect(websocket, session_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, session_id)
    except Exception:
        ws_manager.disconnect(websocket, session_id)


@router.websocket("/ws/{session_id}")
async def websocket_session(websocket: WebSocket, session_id: str):
    await _handle_ws_loop(websocket, session_id)


@router.websocket("/ws/orders/{session_id}")
async def websocket_orders(websocket: WebSocket, session_id: str):
    await _handle_ws_loop(websocket, session_id)
