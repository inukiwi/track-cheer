import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password_async
from app.models.race import Race, RaceSessionType, RaceStatus
from app.models.refresh_token import RefreshToken
from app.models.subscription import PushSubscription, UserSubscription
from app.models.user import User
from app.schemas.user import (
    NotificationPreferencesUpdate,
    UserCreate,
    UserUpdate,
)


@dataclass(slots=True)
class UserSubscriptionInfo:
    user_uid: uuid.UUID
    username: str
    display_name: str | None
    subscribe_races: bool
    subscribe_practice: bool
    created_at: datetime
    live_race: Race | None
    next_scheduled_race: Race | None


@dataclass(slots=True)
class EmailNotificationTarget:
    user_uid: uuid.UUID
    email: str
    recipient_name: str


@dataclass(slots=True)
class PushNotificationTarget:
    subscription_uid: uuid.UUID
    user_uid: uuid.UUID
    endpoint: str
    p256dh: str
    auth: str


@dataclass(slots=True)
class UserNotificationTargets:
    email_targets: list[EmailNotificationTarget]
    push_targets: list[PushNotificationTarget]


class DuplicateEmailError(Exception):
    """Raised when attempting to register an email address that already exists."""


class DuplicateUsernameError(Exception):
    """Raised when attempting to register a username that already exists."""


def _is_username_integrity_error(exc: IntegrityError) -> bool:
    constraint_name = getattr(exc.orig, "constraint_name", None)
    if constraint_name == "ix_users_username_lower":
        return True
    message = str(exc.orig).lower()
    return "ix_users_username_lower" in message or "username" in message


async def has_any_users(db: AsyncSession) -> bool:
    """Return True if at least one user record exists in the database."""
    result = await db.execute(select(User.uid).limit(1))
    return result.scalars().first() is not None


async def create_user(
    db: AsyncSession,
    user_data: UserCreate,
    *,
    email_verified: bool = True,
    is_admin: bool | None = None,
) -> User:
    """Create a new user in the database with async Argon2 hashing."""
    if is_admin is None:
        if settings.admin_email and user_data.email == settings.admin_email:
            is_admin = True
        else:
            is_admin = not await has_any_users(db)

    hashed_password = await hash_password_async(user_data.password)
    db_user = User(
        email=user_data.email,
        hashed_password=hashed_password,
        username=user_data.username,
        display_name=user_data.display_name,
        email_verified=email_verified,
        is_admin=is_admin,
    )
    db.add(db_user)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if _is_username_integrity_error(exc):
            raise DuplicateUsernameError("An account with this username already exists") from exc
        raise DuplicateEmailError("An account with this email already exists") from exc
    await db.refresh(db_user)
    return db_user


async def delete_unverified_user(db: AsyncSession, user_uid: uuid.UUID) -> None:
    """Delete an unverified user record (used for compensating cleanup on email failure)."""
    await db.execute(
        delete(User).where(User.uid == user_uid).where(User.email_verified.is_(False))
    )
    await db.commit()


async def update_user(
    db: AsyncSession,
    user: User,
    user_data: UserUpdate,
    *,
    apply_email: bool = True,
) -> User:
    """Update editable profile fields on an existing user."""
    changed = False
    if "display_name" in user_data.model_fields_set:
        user.display_name = user_data.display_name
        changed = True
    if (
        apply_email
        and "email" in user_data.model_fields_set
        and user_data.email is not None
        and user_data.email != user.email
    ):
        user.email = user_data.email
        user.pending_email = None
        changed = True

    if not changed:
        return user

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise DuplicateEmailError("An account with this email already exists") from exc
    await db.refresh(user)
    return user


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    """Retrieve a user from the database by normalized email."""
    normalized = email.strip().lower()
    result = await db.execute(select(User).where(User.email == normalized))
    return result.scalars().first()


async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    """Retrieve a user from the database by case-insensitive username."""
    normalized = username.strip().lower()
    result = await db.execute(select(User).where(func.lower(User.username) == normalized))
    return result.scalars().first()


async def get_user_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    """Retrieve a user from the database by their ID."""
    result = await db.execute(select(User).where(User.uid == user_id))
    return result.scalars().first()


async def ensure_admin_by_email(db: AsyncSession, email: str) -> bool:
    """Promote the user matching email to admin if found and not yet admin."""
    user = await get_user_by_email(db, email)
    if user is None or user.is_admin:
        return False
    user.is_admin = True
    await db.commit()
    return True


async def list_users_for_admin(
    db: AsyncSession,
    *,
    search: str | None = None,
) -> list[User]:
    """List users for the admin dashboard, optionally filtered by search query."""
    stmt = select(User)
    cleaned = (search or "").strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        stmt = stmt.where(
            or_(
                User.username.ilike(pattern),
                User.display_name.ilike(pattern),
                User.email.ilike(pattern),
            )
        )
    stmt = stmt.order_by(User.is_admin.desc(), func.lower(User.username).asc())
    return list((await db.execute(stmt)).scalars().all())


async def count_active_admins(db: AsyncSession) -> int:
    """Return the count of active users with admin privileges."""
    stmt = (
        select(func.count())
        .select_from(User)
        .where(User.is_admin.is_(True))
        .where(User.is_active.is_(True))
    )
    return int((await db.execute(stmt)).scalar_one())


async def revoke_all_user_refresh_tokens(db: AsyncSession, user_uid: uuid.UUID) -> None:
    """Revoke all active refresh tokens belonging to user_uid."""
    now = datetime.now(UTC)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_uid == user_uid)
        .where(RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def update_user_admin_flags(
    db: AsyncSession,
    target: User,
    *,
    is_admin: bool | None = None,
    is_active: bool | None = None,
    email_verified: bool | None = None,
) -> User:
    """Update admin/active/email_verified flags on a user and persist."""
    changed = False
    if is_admin is not None and target.is_admin != is_admin:
        target.is_admin = is_admin
        changed = True
    if is_active is not None and target.is_active != is_active:
        target.is_active = is_active
        changed = True
        if not is_active:
            await revoke_all_user_refresh_tokens(db, target.uid)
    if email_verified is not None and target.email_verified != email_verified:
        target.email_verified = email_verified
        if email_verified and target.email_verified_at is None:
            target.email_verified_at = datetime.now(UTC)
        changed = True

    if changed:
        await db.commit()
        await db.refresh(target)
    return target


async def _load_race_highlights_by_user(
    db: AsyncSession,
    user_uids: Sequence[uuid.UUID],
) -> tuple[dict[uuid.UUID, Race], dict[uuid.UUID, Race]]:
    """Load the active session (race or practice) and earliest upcoming scheduled race per user."""
    if not user_uids:
        return {}, {}

    now = datetime.now(UTC)
    active_telemetry_order = case(
        (Race.status == RaceStatus.ACTIVE.value, Race.last_telemetry_at),
        else_=None,
    )
    session_type_rank = case(
        (Race.session_type == RaceSessionType.RACE.value, 0),
        else_=1,
    )
    stmt = (
        select(Race)
        .where(Race.user_uid.in_(list(user_uids)))
        .where(
            (Race.status == RaceStatus.ACTIVE.value)
            | (
                (Race.session_type == RaceSessionType.RACE.value)
                & (Race.status == RaceStatus.INACTIVE.value)
                & Race.scheduled_start_at.is_not(None)
                & (Race.scheduled_start_at > now)
            )
        )
        .order_by(
            active_telemetry_order.desc().nullslast(),
            session_type_rank.asc(),
            Race.scheduled_start_at.asc().nullslast(),
            Race.created_at.desc(),
        )
    )
    races = list((await db.execute(stmt)).scalars().all())

    live_by_user: dict[uuid.UUID, Race] = {}
    next_by_user: dict[uuid.UUID, Race] = {}
    for race in races:
        if race.user_uid is None:
            continue
        if race.status == RaceStatus.ACTIVE.value:
            live_by_user.setdefault(race.user_uid, race)
        elif (
            race.session_type == RaceSessionType.RACE.value
            and race.status == RaceStatus.INACTIVE.value
            and race.scheduled_start_at is not None
        ):
            next_by_user.setdefault(race.user_uid, race)

    return live_by_user, next_by_user


async def subscribe_to_user(
    db: AsyncSession,
    subscriber_uid: uuid.UUID,
    subscribed_user: User,
    *,
    subscribe_races: bool = True,
    subscribe_practice: bool = False,
) -> UserSubscriptionInfo:
    """Create or update a subscription to another user and return summary metadata."""
    insert_stmt = (
        pg_insert(UserSubscription)
        .values(
            subscriber_uid=subscriber_uid,
            subscribed_user_uid=subscribed_user.uid,
            subscribe_races=subscribe_races,
            subscribe_practice=subscribe_practice,
        )
        .on_conflict_do_update(
            index_elements=["subscriber_uid", "subscribed_user_uid"],
            set_={
                "subscribe_races": subscribe_races,
                "subscribe_practice": subscribe_practice,
            },
        )
    )
    await db.execute(insert_stmt)
    await db.commit()

    sub_row = (
        await db.execute(
            select(UserSubscription)
            .where(UserSubscription.subscriber_uid == subscriber_uid)
            .where(UserSubscription.subscribed_user_uid == subscribed_user.uid)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()

    live_by_user, next_by_user = await _load_race_highlights_by_user(db, [subscribed_user.uid])
    return UserSubscriptionInfo(
        user_uid=subscribed_user.uid,
        username=subscribed_user.username,
        display_name=subscribed_user.display_name,
        subscribe_races=sub_row.subscribe_races,
        subscribe_practice=sub_row.subscribe_practice,
        created_at=sub_row.created_at,
        live_race=live_by_user.get(subscribed_user.uid),
        next_scheduled_race=next_by_user.get(subscribed_user.uid),
    )


async def get_user_subscription(
    db: AsyncSession,
    subscriber_uid: uuid.UUID,
    subscribed_user_uid: uuid.UUID,
) -> UserSubscription | None:
    """Return the UserSubscription row if subscriber_uid follows subscribed_user_uid."""
    stmt = (
        select(UserSubscription)
        .where(UserSubscription.subscriber_uid == subscriber_uid)
        .where(UserSubscription.subscribed_user_uid == subscribed_user_uid)
    )
    return (await db.execute(stmt)).scalars().first()


async def unsubscribe_from_user(
    db: AsyncSession,
    subscriber_uid: uuid.UUID,
    subscribed_user_uid: uuid.UUID,
) -> bool:
    """Remove a user subscription if present."""
    stmt = (
        delete(UserSubscription)
        .where(UserSubscription.subscriber_uid == subscriber_uid)
        .where(UserSubscription.subscribed_user_uid == subscribed_user_uid)
        .returning(UserSubscription.uid)
    )
    result = await db.execute(stmt)
    deleted = result.scalar_one_or_none() is not None
    if deleted:
        await db.commit()
    return deleted


async def is_subscribed_to_user(
    db: AsyncSession,
    subscriber_uid: uuid.UUID,
    subscribed_user_uid: uuid.UUID,
) -> bool:
    """Return True if subscriber_uid is currently subscribed to subscribed_user_uid."""
    stmt = (
        select(1)
        .select_from(UserSubscription)
        .where(UserSubscription.subscriber_uid == subscriber_uid)
        .where(UserSubscription.subscribed_user_uid == subscribed_user_uid)
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


async def count_user_subscribers(db: AsyncSession, user_uid: uuid.UUID) -> int:
    """Return the total number of active subscribers following user_uid."""
    stmt = (
        select(func.count())
        .select_from(UserSubscription)
        .join(User, User.uid == UserSubscription.subscriber_uid)
        .where(UserSubscription.subscribed_user_uid == user_uid)
        .where(User.is_active.is_(True))
    )
    return int((await db.execute(stmt)).scalar_one())


async def list_user_subscriptions(
    db: AsyncSession,
    subscriber_uid: uuid.UUID,
) -> list[UserSubscriptionInfo]:
    """List all active users followed by subscriber_uid with live/upcoming race highlights."""
    stmt = (
        select(UserSubscription, User)
        .join(User, User.uid == UserSubscription.subscribed_user_uid)
        .where(UserSubscription.subscriber_uid == subscriber_uid)
        .where(User.is_active.is_(True))
        .order_by(UserSubscription.created_at.desc())
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return []

    target_uids = [target_user.uid for _, target_user in rows]
    live_by_user, next_by_user = await _load_race_highlights_by_user(db, target_uids)

    return [
        UserSubscriptionInfo(
            user_uid=target_user.uid,
            username=target_user.username,
            display_name=target_user.display_name,
            subscribe_races=sub.subscribe_races,
            subscribe_practice=sub.subscribe_practice,
            created_at=sub.created_at,
            live_race=live_by_user.get(target_user.uid),
            next_scheduled_race=next_by_user.get(target_user.uid),
        )
        for sub, target_user in rows
    ]


async def count_push_subscriptions(db: AsyncSession, user_uid: uuid.UUID) -> int:
    """Return how many Web Push browser devices a user currently has registered."""
    stmt = (
        select(func.count())
        .select_from(PushSubscription)
        .where(PushSubscription.user_uid == user_uid)
    )
    return int((await db.execute(stmt)).scalar_one())


async def update_notification_preferences(
    db: AsyncSession,
    user: User,
    updates: NotificationPreferencesUpdate,
) -> User:
    """Update a user's global notification preferences."""
    changed = False
    for field_name in (
        "notify_email",
        "notify_web_push",
        "notify_race_starting_soon",
        "notify_race_started",
    ):
        if field_name in updates.model_fields_set:
            value = getattr(updates, field_name)
            if value is not None and getattr(user, field_name) != value:
                setattr(user, field_name, value)
                changed = True

    if changed:
        await db.commit()
        await db.refresh(user)
    return user


async def upsert_push_subscription(
    db: AsyncSession,
    *,
    user_uid: uuid.UUID,
    endpoint: str,
    p256dh: str,
    auth: str,
    user_agent: str | None,
) -> PushSubscription:
    """Register or update a browser Web Push subscription endpoint for a user."""
    stmt = (
        pg_insert(PushSubscription)
        .values(
            user_uid=user_uid,
            endpoint=endpoint,
            p256dh=p256dh,
            auth=auth,
            user_agent=user_agent,
        )
        .on_conflict_do_update(
            index_elements=["endpoint"],
            set_={
                "user_uid": user_uid,
                "p256dh": p256dh,
                "auth": auth,
                "user_agent": user_agent,
            },
        )
        .returning(PushSubscription.uid)
    )
    sub_uid = (await db.execute(stmt)).scalar_one()
    await db.commit()
    result = await db.execute(
        select(PushSubscription)
        .where(PushSubscription.uid == sub_uid)
        .execution_options(populate_existing=True)
    )
    return result.scalar_one()


async def list_push_subscriptions(db: AsyncSession, user_uid: uuid.UUID) -> list[PushSubscription]:
    """List registered Web Push subscriptions for a user, newest first."""
    stmt = (
        select(PushSubscription)
        .where(PushSubscription.user_uid == user_uid)
        .order_by(PushSubscription.created_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def delete_push_subscription_by_uid(
    db: AsyncSession,
    user_uid: uuid.UUID,
    subscription_uid: uuid.UUID,
) -> bool:
    """Delete a specific Web Push subscription owned by user_uid."""
    stmt = (
        delete(PushSubscription)
        .where(PushSubscription.uid == subscription_uid)
        .where(PushSubscription.user_uid == user_uid)
        .returning(PushSubscription.uid)
    )
    deleted = (await db.execute(stmt)).scalar_one_or_none() is not None
    if deleted:
        await db.commit()
    return deleted


async def delete_push_subscription_by_endpoint(
    db: AsyncSession,
    user_uid: uuid.UUID,
    endpoint: str,
) -> bool:
    """Delete a user's Web Push subscription matching the given endpoint URL."""
    stmt = (
        delete(PushSubscription)
        .where(PushSubscription.user_uid == user_uid)
        .where(PushSubscription.endpoint == endpoint)
        .returning(PushSubscription.uid)
    )
    deleted = (await db.execute(stmt)).scalar_one_or_none() is not None
    if deleted:
        await db.commit()
    return deleted


async def delete_push_subscriptions_by_uids(
    db: AsyncSession,
    subscription_uids: Sequence[uuid.UUID],
) -> int:
    """Bulk delete expired Web Push subscriptions by UID."""
    unique_uids = list(dict.fromkeys(subscription_uids))
    if not unique_uids:
        return 0
    stmt = (
        delete(PushSubscription)
        .where(PushSubscription.uid.in_(unique_uids))
        .returning(PushSubscription.uid)
    )
    deleted_count = len((await db.execute(stmt)).scalars().all())
    if deleted_count > 0:
        await db.commit()
    return deleted_count


async def touch_push_subscriptions(
    db: AsyncSession,
    subscription_uids: Sequence[uuid.UUID],
    used_at: datetime,
) -> None:
    """Update last_used_at for successfully delivered Web Push subscriptions."""
    unique_uids = list(dict.fromkeys(subscription_uids))
    if not unique_uids:
        return
    stmt = (
        update(PushSubscription)
        .where(PushSubscription.uid.in_(unique_uids))
        .values(last_used_at=used_at)
    )
    await db.execute(stmt)
    await db.commit()


async def list_notification_targets_for_user(
    db: AsyncSession,
    user_uid: uuid.UUID,
    event_type: Literal["starting_soon", "started"],
    *,
    session_type: RaceSessionType = RaceSessionType.RACE,
    email_enabled: bool,
    webpush_enabled: bool,
) -> UserNotificationTargets:
    """Fetch eligible email and Web Push notification targets subscribed to user_uid."""
    if not email_enabled and not webpush_enabled:
        return UserNotificationTargets(email_targets=[], push_targets=[])

    if session_type == RaceSessionType.PRACTICE:
        stmt = (
            select(User)
            .join(UserSubscription, UserSubscription.subscriber_uid == User.uid)
            .where(UserSubscription.subscribed_user_uid == user_uid)
            .where(UserSubscription.subscribe_practice.is_(True))
            .where(User.is_active.is_(True))
        )
    else:
        event_filter = (
            User.notify_race_starting_soon.is_(True)
            if event_type == "starting_soon"
            else User.notify_race_started.is_(True)
        )
        stmt = (
            select(User)
            .join(UserSubscription, UserSubscription.subscriber_uid == User.uid)
            .where(UserSubscription.subscribed_user_uid == user_uid)
            .where(UserSubscription.subscribe_races.is_(True))
            .where(User.is_active.is_(True))
            .where(event_filter)
        )
    if email_enabled:
        stmt = stmt.where(User.email_verified.is_(True))

    subscribers = list((await db.execute(stmt)).scalars().all())
    if not subscribers:
        return UserNotificationTargets(email_targets=[], push_targets=[])

    email_targets: list[EmailNotificationTarget] = []
    push_user_uids: list[uuid.UUID] = []

    for subscriber in subscribers:
        if email_enabled and subscriber.notify_email:
            email_targets.append(
                EmailNotificationTarget(
                    user_uid=subscriber.uid,
                    email=subscriber.email,
                    recipient_name=subscriber.display_name or subscriber.username,
                )
            )
        if webpush_enabled and subscriber.notify_web_push:
            push_user_uids.append(subscriber.uid)

    push_targets: list[PushNotificationTarget] = []
    if push_user_uids:
        push_rows = (
            await db.execute(
                select(PushSubscription).where(PushSubscription.user_uid.in_(push_user_uids))
            )
        ).scalars().all()
        push_targets = [
            PushNotificationTarget(
                subscription_uid=row.uid,
                user_uid=row.user_uid,
                endpoint=row.endpoint,
                p256dh=row.p256dh,
                auth=row.auth,
            )
            for row in push_rows
        ]

    return UserNotificationTargets(email_targets=email_targets, push_targets=push_targets)
