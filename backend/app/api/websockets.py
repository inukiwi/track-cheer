import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status

from app.core.database import AsyncSessionLocal
from app.core.rate_limit import allow_websocket_connection
from app.crud import race as crud_race
from app.lib.viewer_hub import viewer_hub

router = APIRouter()

_MAX_WS_CLIENT_MESSAGE_CHARS = 4096


@router.websocket("/ws/viewer/{race_uid}")
async def stream_race_viewer_ws(websocket: WebSocket, race_uid: uuid.UUID):
    """WebSocket for viewers to receive live race telemetry updates."""
    if not allow_websocket_connection(websocket):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    async with AsyncSessionLocal() as db:
        exists = await crud_race.race_exists(db, race_uid)
    if not exists:
        await websocket.close(code=4004)
        return

    race_id_str = str(race_uid)
    accepted = await viewer_hub.connect(websocket, race_id_str)
    if not accepted:
        return

    try:
        while True:
            message = await websocket.receive_text()
            if len(message) > _MAX_WS_CLIENT_MESSAGE_CHARS:
                await websocket.close(code=status.WS_1009_MESSAGE_TOO_BIG)
                break
    except WebSocketDisconnect:
        pass
    finally:
        viewer_hub.disconnect(websocket, race_id_str)
