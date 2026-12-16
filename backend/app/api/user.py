import logging
import uuid

from fastapi import APIRouter, Request, status

from app.api.deps import (
    AsyncSessionDependency,
    CurrentUserDependency,
    OptionalCurrentUserDependency,
    auth_rate_limit,
    email_rate_limit,
    subscription_rate_limit,
)
from app.core.config import settings
from app.core.errors import AppError
from app.core.security import verify_password_async
from app.crud import race as crud_race
from app.crud import user as crud_user
from app.lib import auth as auth_lib
from app.lib import email as email_lib
from app.models.user import User
from app.schemas.auth import MessageResponse, TokenPairResponse
from app.schemas.race import RaceResponse
from app.schemas.user import (
    NotificationPreferencesResponse,
    NotificationPreferencesUpdate,
    PublicUserProfileResponse,
    PushSubscriptionCreate,
    PushSubscriptionResponse,
    PushSubscriptionUnsubscribe,
    SubscribedRaceSummary,
    UserPasswordChange,
    UserResponse,
    UserSubscriptionCreate,
    UserSubscriptionResponse,
    UserSubscriptionUpdate,
    UserUpdate,
)

logger = logging.getLogger("track_cheer.user")

router = APIRouter(prefix="/user", tags=["User"])


def _is_publicly_visible_user(user: User | None) -> bool:
    return (
        user is not None
        and user.is_active
        and (not settings.email_enabled or user.email_verified)
    )


def _to_subscription_response(item: crud_user.UserSubscriptionInfo) -> UserSubscriptionResponse:
    return UserSubscriptionResponse(
        user_uid=item.user_uid,
        username=item.username,
        display_name=item.display_name,
        subscribe_races=item.subscribe_races,
        subscribe_practice=item.subscribe_practice,
        created_at=item.created_at,
        live_race=(
            SubscribedRaceSummary.model_validate(item.live_race)
            if item.live_race is not None
            else None
        ),
        next_scheduled_race=(
            SubscribedRaceSummary.model_validate(item.next_scheduled_race)
            if item.next_scheduled_race is not None
            else None
        ),
    )


async def _build_notification_preferences_response(
    db: AsyncSessionDependency,
    user: User,
) -> NotificationPreferencesResponse:
    push_count = await crud_user.count_push_subscriptions(db, user.uid)
    return NotificationPreferencesResponse(
        notify_email=user.notify_email,
        notify_web_push=user.notify_web_push,
        notify_race_starting_soon=user.notify_race_starting_soon,
        notify_race_started=user.notify_race_started,
        push_subscription_count=push_count,
    )


@router.get("/me", response_model=UserResponse)
async def get_current_user_profile(current_user: CurrentUserDependency):
    """Endpoint to get the current authenticated user profile."""
    return current_user


@router.patch("/me", response_model=UserResponse, dependencies=[auth_rate_limit])
async def update_current_user_profile(
    user_update: UserUpdate,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Endpoint to update the current authenticated user profile."""
    email_changed = (
        "email" in user_update.model_fields_set
        and user_update.email is not None
        and user_update.email != current_user.email
    )
    if email_changed:
        if not user_update.current_password:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is required to change your email address",
                code="CURRENT_PASSWORD_REQUIRED",
            )
        if not await verify_password_async(
            user_update.current_password,
            current_user.hashed_password,
        ):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect",
                code="INVALID_CURRENT_PASSWORD",
            )

    if email_changed and settings.email_enabled and user_update.email is not None:
        updated_user = await crud_user.update_user(
            db=db,
            user=current_user,
            user_data=user_update,
            apply_email=False,
        )
        previous_pending_email = updated_user.pending_email
        try:
            raw_token = await auth_lib.request_email_change(
                db=db,
                user=updated_user,
                new_email=user_update.email,
            )
        except crud_user.DuplicateEmailError as exc:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists",
                code="EMAIL_ALREADY_EXISTS",
            ) from exc

        try:
            await email_lib.send_email_change_verification_email(
                to_email=user_update.email,
                recipient_name=updated_user.display_name or updated_user.username,
                token=raw_token,
            )
        except email_lib.EmailDeliveryError as exc:
            logger.exception(
                "Failed to send email change verification to %s", user_update.email
            )
            await auth_lib.revert_email_change_request(
                db=db,
                user=updated_user,
                previous_pending_email=previous_pending_email,
            )
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to send verification email. Please try again later.",
                code="EMAIL_DELIVERY_FAILED",
            ) from exc
        return updated_user

    try:
        return await crud_user.update_user(db=db, user=current_user, user_data=user_update)
    except crud_user.DuplicateEmailError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
            code="EMAIL_ALREADY_EXISTS",
        ) from exc


@router.post(
    "/me/resend-email-change",
    response_model=MessageResponse,
    dependencies=[email_rate_limit],
)
async def resend_pending_email_change(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Resend verification email for a pending email address change."""
    if not settings.email_enabled:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email support is disabled",
            code="EMAIL_DISABLED",
        )
    if not current_user.pending_email:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending email change to verify",
            code="NO_PENDING_EMAIL",
        )

    raw_token = await auth_lib.resend_email_change(db=db, user=current_user)
    if raw_token is None:
        raise AppError(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Please wait a minute before requesting another verification email",
            code="RATE_LIMIT_EXCEEDED",
            headers={"Retry-After": str(auth_lib.EMAIL_RESEND_COOLDOWN_SECONDS)},
        )

    try:
        await email_lib.send_email_change_verification_email(
            to_email=current_user.pending_email,
            recipient_name=current_user.display_name or current_user.username,
            token=raw_token,
        )
    except email_lib.EmailDeliveryError as exc:
        logger.exception(
            "Failed to resend email change verification to %s", current_user.pending_email
        )
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to send verification email. Please try again later.",
            code="EMAIL_DELIVERY_FAILED",
        ) from exc

    return MessageResponse(detail=f"Verification email resent to {current_user.pending_email}")


@router.delete("/me/pending-email", response_model=UserResponse, dependencies=[auth_rate_limit])
async def cancel_pending_email_change(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Cancel a pending email change and clear unused verification tokens."""
    return await auth_lib.cancel_pending_email_change(db=db, user=current_user)


@router.put("/me/password", response_model=TokenPairResponse, dependencies=[auth_rate_limit])
async def change_current_user_password(
    body: UserPasswordChange,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Endpoint to change the current user's password and rotate session tokens."""
    tokens = await auth_lib.change_user_password(
        db=db,
        user=current_user,
        current_password=body.current_password,
        new_password=body.new_password,
    )
    if not tokens:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
            code="INVALID_CURRENT_PASSWORD",
        )
    return tokens


@router.get("/me/subscriptions", response_model=list[UserSubscriptionResponse])
async def list_my_subscriptions(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """List users the current user is subscribed to along with live/upcoming race summaries."""
    items = await crud_user.list_user_subscriptions(db=db, subscriber_uid=current_user.uid)
    return [_to_subscription_response(item) for item in items]


@router.post(
    "/me/subscriptions/{username}",
    response_model=UserSubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[subscription_rate_limit],
)
async def subscribe_to_user(
    username: str,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
    body: UserSubscriptionCreate | None = None,
):
    """Subscribe the current user to notifications for another user."""
    target_user = await crud_user.get_user_by_username(db=db, username=username)
    if not _is_publicly_visible_user(target_user) or target_user is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
            code="USER_NOT_FOUND",
        )
    if target_user.uid == current_user.uid:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot subscribe to yourself",
            code="SELF_SUBSCRIPTION_NOT_ALLOWED",
        )

    subscribe_races = body.subscribe_races if body is not None else True
    subscribe_practice = body.subscribe_practice if body is not None else False
    item = await crud_user.subscribe_to_user(
        db=db,
        subscriber_uid=current_user.uid,
        subscribed_user=target_user,
        subscribe_races=subscribe_races,
        subscribe_practice=subscribe_practice,
    )
    return _to_subscription_response(item)


@router.patch(
    "/me/subscriptions/{username}",
    response_model=UserSubscriptionResponse,
    dependencies=[subscription_rate_limit],
)
async def update_user_subscription(
    username: str,
    body: UserSubscriptionUpdate,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Update race/practice subscription flags for an existing followed user."""
    target_user = await crud_user.get_user_by_username(db=db, username=username)
    if not _is_publicly_visible_user(target_user) or target_user is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
            code="USER_NOT_FOUND",
        )

    existing = await crud_user.get_user_subscription(
        db=db,
        subscriber_uid=current_user.uid,
        subscribed_user_uid=target_user.uid,
    )
    if existing is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found",
            code="SUBSCRIPTION_NOT_FOUND",
        )

    next_races = (
        body.subscribe_races if body.subscribe_races is not None else existing.subscribe_races
    )
    next_practice = (
        body.subscribe_practice
        if body.subscribe_practice is not None
        else existing.subscribe_practice
    )
    if not next_races and not next_practice:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "At least one of subscribe_races or subscribe_practice must be true; "
                "use DELETE to unsubscribe"
            ),
            code="VALIDATION_ERROR",
        )

    item = await crud_user.subscribe_to_user(
        db=db,
        subscriber_uid=current_user.uid,
        subscribed_user=target_user,
        subscribe_races=next_races,
        subscribe_practice=next_practice,
    )
    return _to_subscription_response(item)


@router.delete(
    "/me/subscriptions/{username}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[subscription_rate_limit],
)
async def unsubscribe_from_user(
    username: str,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Unsubscribe the current user from another user's race notifications."""
    target_user = await crud_user.get_user_by_username(db=db, username=username)
    if target_user is not None:
        await crud_user.unsubscribe_from_user(
            db=db,
            subscriber_uid=current_user.uid,
            subscribed_user_uid=target_user.uid,
        )


@router.get("/me/notifications", response_model=NotificationPreferencesResponse)
async def get_my_notification_preferences(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Retrieve the current user's global notification preferences."""
    return await _build_notification_preferences_response(db=db, user=current_user)


@router.patch(
    "/me/notifications",
    response_model=NotificationPreferencesResponse,
    dependencies=[subscription_rate_limit],
)
async def update_my_notification_preferences(
    body: NotificationPreferencesUpdate,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Update the current user's global notification preferences."""
    updated_user = await crud_user.update_notification_preferences(
        db=db,
        user=current_user,
        updates=body,
    )
    return await _build_notification_preferences_response(db=db, user=updated_user)


@router.get("/me/push-subscriptions", response_model=list[PushSubscriptionResponse])
async def list_my_push_subscriptions(
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """List Web Push browser subscriptions registered for the current user."""
    return await crud_user.list_push_subscriptions(db=db, user_uid=current_user.uid)


@router.post(
    "/me/push-subscriptions",
    response_model=PushSubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[subscription_rate_limit],
)
async def register_my_push_subscription(
    body: PushSubscriptionCreate,
    request: Request,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Register or refresh a Web Push browser subscription for the current user."""
    if not settings.webpush_enabled:
        raise AppError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Web Push notifications are disabled",
            code="WEBPUSH_DISABLED",
        )
    header_ua = (request.headers.get("user-agent") or "").strip()[:255] or None
    user_agent = body.user_agent or header_ua
    return await crud_user.upsert_push_subscription(
        db=db,
        user_uid=current_user.uid,
        endpoint=body.endpoint,
        p256dh=body.keys.p256dh,
        auth=body.keys.auth,
        user_agent=user_agent,
    )


@router.post(
    "/me/push-subscriptions/unsubscribe",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[subscription_rate_limit],
)
async def unregister_my_push_subscription_by_endpoint(
    body: PushSubscriptionUnsubscribe,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Remove the current user's Web Push subscription matching the given endpoint."""
    await crud_user.delete_push_subscription_by_endpoint(
        db=db,
        user_uid=current_user.uid,
        endpoint=body.endpoint,
    )


@router.delete(
    "/me/push-subscriptions/{subscription_uid}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[subscription_rate_limit],
)
async def delete_my_push_subscription(
    subscription_uid: uuid.UUID,
    db: AsyncSessionDependency,
    current_user: CurrentUserDependency,
):
    """Remove a specific Web Push browser subscription owned by the current user."""
    await crud_user.delete_push_subscription_by_uid(
        db=db,
        user_uid=current_user.uid,
        subscription_uid=subscription_uid,
    )


@router.get("/{username}", response_model=PublicUserProfileResponse)
async def get_public_user_profile(
    username: str,
    db: AsyncSessionDependency,
    current_user: OptionalCurrentUserDependency,
):
    """Retrieve a user's public profile, subscriber count, subscription state, and races."""
    target_user = await crud_user.get_user_by_username(db=db, username=username)
    if not _is_publicly_visible_user(target_user) or target_user is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
            code="USER_NOT_FOUND",
        )

    is_self = current_user is not None and current_user.uid == target_user.uid
    sub = (
        await crud_user.get_user_subscription(
            db=db,
            subscriber_uid=current_user.uid,
            subscribed_user_uid=target_user.uid,
        )
        if current_user is not None and not is_self
        else None
    )
    subscriber_count = await crud_user.count_user_subscribers(db=db, user_uid=target_user.uid)
    active_session = await crud_race.get_active_session_for_user(db=db, user_uid=target_user.uid)
    races = await crud_race.list_public_races_for_user(db=db, user_uid=target_user.uid)

    return PublicUserProfileResponse(
        uid=target_user.uid,
        username=target_user.username,
        display_name=target_user.display_name,
        subscriber_count=subscriber_count,
        is_subscribed=sub is not None,
        subscribe_races=sub.subscribe_races if sub is not None else False,
        subscribe_practice=sub.subscribe_practice if sub is not None else False,
        is_self=is_self,
        active_session=(
            SubscribedRaceSummary.model_validate(active_session)
            if active_session is not None
            else None
        ),
        races=[RaceResponse.model_validate(race) for race in races],
    )


@router.get("/{username}/race/{slug}", response_model=RaceResponse)
async def get_user_race(username: str, slug: str, db: AsyncSessionDependency):
    """Retrieve a race session by the owning user's username and the race slug."""
    race = await crud_race.get_race_by_username_and_slug(db=db, username=username, slug=slug)
    if not race:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Race not found",
            code="RACE_NOT_FOUND",
        )
    return race
