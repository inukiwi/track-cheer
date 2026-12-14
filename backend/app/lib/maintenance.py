import asyncio
import logging
import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.crud import race as crud_race
from app.lib.auth import delete_expired_action_tokens, delete_expired_refresh_tokens
from app.lib.telemetry import build_status_event
from app.lib.viewer_hub import viewer_hub

logger = logging.getLogger("track_cheer.maintenance")

_TOKEN_PRUNE_INTERVAL_SECONDS = 3600.0


async def deactivate_stale_races(db: AsyncSession) -> list[uuid.UUID]:
    """Mark timed-out active races inactive and notify connected viewers."""
    timed_out_uids = await crud_race.deactivate_timed_out_races(
        db=db,
        timeout_seconds=settings.telemetry_timeout_seconds,
    )
    for race_uid in timed_out_uids:
        logger.info("Race %s timed out due to inactivity. Status set to inactive.", race_uid)
        await viewer_hub.broadcast(str(race_uid), build_status_event("inactive"))
    return timed_out_uids


async def run_maintenance_loop() -> None:
    """
    Periodically deactivate timed-out races and prune expired refresh tokens once per hour.
    """
    last_token_prune = 0.0
    while True:
        try:
            check_interval = max(5, min(15, settings.telemetry_timeout_seconds // 2))
            await asyncio.sleep(check_interval)
            async with AsyncSessionLocal() as db:
                await deactivate_stale_races(db)

                now_mono = time.monotonic()
                if (now_mono - last_token_prune) >= _TOKEN_PRUNE_INTERVAL_SECONDS:
                    pruned = await delete_expired_refresh_tokens(db)
                    pruned_action = await delete_expired_action_tokens(db)
                    last_token_prune = now_mono
                    if pruned:
                        logger.info("Pruned %d expired refresh token(s).", pruned)
                    if pruned_action:
                        logger.info("Pruned %d expired action token(s).", pruned_action)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Error during background maintenance check")
            await asyncio.sleep(5)
