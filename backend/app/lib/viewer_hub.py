import asyncio
import logging

from fastapi import WebSocket, status

from app.core.config import settings

logger = logging.getLogger("track_cheer.websocket")


class RaceViewerHub:
    """Manages active WebSocket viewer connections per race in memory."""

    def __init__(self) -> None:
        self.active_viewers: dict[str, set[WebSocket]] = {}

    @property
    def total_connections(self) -> int:
        return sum(len(conns) for conns in self.active_viewers.values())

    async def connect(self, websocket: WebSocket, race_uid: str) -> bool:
        """
        Accept and register a viewer WebSocket if within global and per-race limits.
        Returns True if accepted, False if rejected due to capacity.
        """
        race_conns = self.active_viewers.get(race_uid)
        if self.total_connections >= settings.ws_max_total_connections or (
            race_conns is not None and len(race_conns) >= settings.ws_max_connections_per_race
        ):
            await websocket.close(code=status.WS_1013_TRY_AGAIN_LATER)
            logger.warning(
                "Rejected WebSocket connection for race %s: capacity limit reached",
                race_uid,
            )
            return False

        await websocket.accept()
        self.active_viewers.setdefault(race_uid, set()).add(websocket)
        logger.debug("Viewer session started for race %s", race_uid)
        return True

    def disconnect(self, websocket: WebSocket, race_uid: str) -> None:
        """Unregister a viewer WebSocket and prune empty race buckets."""
        race_conns = self.active_viewers.get(race_uid)
        if race_conns is not None:
            race_conns.discard(websocket)
            if not race_conns:
                del self.active_viewers[race_uid]
        logger.debug("Viewer session ended for race %s", race_uid)

    async def _send_batch_to_viewer(
        self,
        websocket: WebSocket,
        payloads: list[str],
        send_timeout: float,
    ) -> WebSocket | None:
        """
        Send payloads sequentially to one viewer with a per-message timeout.
        Returns the websocket if sending failed (so it can be pruned), else None.
        """
        try:
            for payload in payloads:
                async with asyncio.timeout(send_timeout):
                    await websocket.send_text(payload)
            return None
        except Exception:
            return websocket

    async def broadcast_batch(self, race_uid: str, payloads: list[str]) -> None:
        """
        Concurrently broadcast a batch of messages to all viewers of a race.
        Disconnected or timed-out viewers are pruned without raising to callers.
        """
        if not payloads:
            return
        race_conns = self.active_viewers.get(race_uid)
        if not race_conns:
            return

        snapshot = list(race_conns)
        send_timeout = settings.ws_send_timeout_seconds
        results = await asyncio.gather(
            *(self._send_batch_to_viewer(ws, payloads, send_timeout) for ws in snapshot),
            return_exceptions=True,
        )

        for res in results:
            if isinstance(res, WebSocket):
                self.disconnect(res, race_uid)
                try:
                    await res.close(code=status.WS_1001_GOING_AWAY)
                except Exception:
                    pass

    async def broadcast(self, race_uid: str, data: str) -> None:
        """Broadcast a single message to all active viewers of a race."""
        await self.broadcast_batch(race_uid, [data])

    async def close_race(self, race_uid: str, code: int = status.WS_1001_GOING_AWAY) -> None:
        """Close all active WebSocket viewer connections for a specific race."""
        sockets = list(self.active_viewers.get(race_uid, ()))
        for ws in sockets:
            try:
                await ws.close(code=code)
            except Exception:
                pass
            self.disconnect(ws, race_uid)

    async def close_all(self) -> None:
        """Close all active WebSocket viewer connections during graceful shutdown."""
        for race_uid, sockets in list(self.active_viewers.items()):
            for ws in list(sockets):
                try:
                    await ws.close(code=status.WS_1001_GOING_AWAY)
                except Exception:
                    pass
                self.disconnect(ws, race_uid)


viewer_hub = RaceViewerHub()
