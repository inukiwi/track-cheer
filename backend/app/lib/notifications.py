import asyncio
import logging
import math
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.crud import race as crud_race
from app.crud import user as crud_user
from app.lib import email as email_lib
from app.lib import webpush as webpush_lib
from app.models.race import RaceSessionType

logger = logging.getLogger("track_cheer.notifications")

RaceNotificationEvent = Literal["starting_soon", "started"]

_MAX_CONCURRENT_DELIVERIES = 10
_pending_tasks: set[asyncio.Task[None]] = set()


def notifications_enabled() -> bool:
    """Return True if at least one outbound notification channel is enabled."""
    return settings.email_enabled or settings.webpush_enabled


def _on_notification_task_done(task: asyncio.Task[None]) -> None:
    _pending_tasks.discard(task)
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.error("Unhandled exception in race notification task", exc_info=exc)


def schedule_race_notification(
    race_uid: uuid.UUID,
    event: RaceNotificationEvent,
) -> asyncio.Task[None] | None:
    """Schedule asynchronous notification fan-out for a race lifecycle event."""
    if not notifications_enabled():
        return None
    task = asyncio.create_task(dispatch_race_notification(race_uid, event))
    _pending_tasks.add(task)
    task.add_done_callback(_on_notification_task_done)
    return task


async def shutdown_notifications() -> None:
    """Cancel and await any in-flight notification dispatch tasks on app shutdown."""
    if not _pending_tasks:
        return
    pending = list(_pending_tasks)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    _pending_tasks.clear()


def _compute_minutes_until_start(scheduled_start_at: datetime | None, now: datetime) -> int:
    if scheduled_start_at is None:
        return settings.prerace_notification_minutes
    delta_seconds = max(0.0, (scheduled_start_at - now).total_seconds())
    return max(1, math.ceil(delta_seconds / 60.0))


def _build_webpush_payload(
    *,
    race_uid: uuid.UUID,
    race_name: str,
    owner_name: str,
    race_path: str,
    event: RaceNotificationEvent,
    minutes_until_start: int,
    session_type: RaceSessionType = RaceSessionType.RACE,
) -> dict[str, Any]:
    if event == "starting_soon":
        timing = "in about a minute" if minutes_until_start <= 1 else f"in ~{minutes_until_start}m"
        title = f"{owner_name}'s race starts soon"
        body = f'"{race_name}" starts {timing}. Tap to follow live.'
    elif session_type == RaceSessionType.PRACTICE:
        title = f"{owner_name} started a practice session"
        body = f'"{race_name}" is now live. Tap to watch and cheer!'
    else:
        title = f"{owner_name} started a race"
        body = f'"{race_name}" is now live. Tap to watch and cheer!'

    return {
        "title": title,
        "body": body,
        "url": race_path,
        "tag": f"race-{race_uid}-{event}",
        "race_uid": str(race_uid),
        "event": event,
        "session_type": session_type.value,
    }


async def dispatch_race_notification(
    race_uid: uuid.UUID,
    event: RaceNotificationEvent,
) -> None:
    """Fan out email and Web Push notifications to all eligible subscribers of a race owner."""
    if not notifications_enabled():
        return

    async with AsyncSessionLocal() as db:
        race = await crud_race.get_race(db, race_uid)
        if race is None or race.user_uid is None or race.user is None:
            return

        session_type = RaceSessionType(race.session_type)
        if event == "starting_soon" and session_type == RaceSessionType.PRACTICE:
            return

        targets = await crud_user.list_notification_targets_for_user(
            db,
            race.user_uid,
            event,
            session_type=session_type,
            email_enabled=settings.email_enabled,
            webpush_enabled=settings.webpush_enabled,
        )
        if not targets.email_targets and not targets.push_targets:
            return

        owner_name = race.user.display_name or race.user.username
        race_path = f"/user/{race.user.username.lower()}/race/{race.slug.lower()}"
        race_url = f"{settings.app_base_url}{race_path}"
        now = datetime.now(UTC)
        minutes_until_start = _compute_minutes_until_start(race.scheduled_start_at, now)

        push_payload = _build_webpush_payload(
            race_uid=race.uid,
            race_name=race.name,
            owner_name=owner_name,
            race_path=race_path,
            event=event,
            minutes_until_start=minutes_until_start,
            session_type=session_type,
        )
        push_ttl = (
            max(300, settings.prerace_notification_minutes * 60)
            if event == "starting_soon"
            else 3600
        )

        semaphore = asyncio.Semaphore(_MAX_CONCURRENT_DELIVERIES)
        expired_push_uids: list[uuid.UUID] = []
        delivered_push_uids: list[uuid.UUID] = []

        async def _send_email_target(target: crud_user.EmailNotificationTarget) -> None:
            async with semaphore:
                try:
                    if event == "starting_soon":
                        await email_lib.send_race_starting_soon_email(
                            to_email=target.email,
                            recipient_name=target.recipient_name,
                            owner_name=owner_name,
                            race_name=race.name,
                            race_url=race_url,
                            minutes_until_start=minutes_until_start,
                        )
                    elif session_type == RaceSessionType.PRACTICE:
                        await email_lib.send_practice_started_email(
                            to_email=target.email,
                            recipient_name=target.recipient_name,
                            owner_name=owner_name,
                            race_name=race.name,
                            race_url=race_url,
                        )
                    else:
                        await email_lib.send_race_started_email(
                            to_email=target.email,
                            recipient_name=target.recipient_name,
                            owner_name=owner_name,
                            race_name=race.name,
                            race_url=race_url,
                        )
                except email_lib.EmailDeliveryError:
                    logger.warning(
                        "Failed to send %s email notification for race %s to user %s",
                        event,
                        race.uid,
                        target.user_uid,
                    )

        async def _send_push_target(target: crud_user.PushNotificationTarget) -> None:
            async with semaphore:
                try:
                    await webpush_lib.send_web_push(
                        endpoint=target.endpoint,
                        p256dh=target.p256dh,
                        auth=target.auth,
                        payload=push_payload,
                        ttl=push_ttl,
                    )
                    delivered_push_uids.append(target.subscription_uid)
                except webpush_lib.WebPushSubscriptionExpiredError:
                    expired_push_uids.append(target.subscription_uid)
                except webpush_lib.WebPushDeliveryError:
                    logger.warning(
                        "Failed to send %s Web Push notification for race %s to subscription %s",
                        event,
                        race.uid,
                        target.subscription_uid,
                    )

        tasks = [
            *[_send_email_target(t) for t in targets.email_targets],
            *[_send_push_target(t) for t in targets.push_targets],
        ]
        await asyncio.gather(*tasks, return_exceptions=True)

        if expired_push_uids:
            pruned = await crud_user.delete_push_subscriptions_by_uids(db, expired_push_uids)
            if pruned:
                logger.info("Pruned %d expired Web Push subscription(s).", pruned)
        if delivered_push_uids:
            await crud_user.touch_push_subscriptions(db, delivered_push_uids, datetime.now(UTC))
