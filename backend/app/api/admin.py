import uuid

from fastapi import APIRouter, Query, status

from app.api.deps import AdminUserDependency, AsyncSessionDependency
from app.core.config import get_env_locked_keys, settings
from app.core.errors import AppError
from app.crud import user as crud_user
from app.lib import email as email_lib
from app.lib import settings_service
from app.lib.validators import normalize_email
from app.schemas.admin import (
    AdminSettingsResponse,
    AdminSettingsUpdate,
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserUpdate,
    GenerateVapidResponse,
    SettingsSection,
    TestEmailRequest,
)
from app.schemas.auth import MessageResponse

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/settings", response_model=AdminSettingsResponse)
async def get_admin_settings(
    db: AsyncSessionDependency,
    _admin: AdminUserDependency,
):
    """Return effective application settings with secrets masked and env override metadata."""
    return await settings_service.get_admin_settings_snapshot(db)


@router.patch("/settings", response_model=AdminSettingsResponse)
async def update_admin_settings(
    body: AdminSettingsUpdate,
    db: AsyncSessionDependency,
    current_admin: AdminUserDependency,
):
    """Persist updated settings to PostgreSQL and apply them immediately to runtime state."""
    try:
        return await settings_service.update_admin_settings(db, body, actor=current_admin)
    except settings_service.SettingLockedByEnvError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
            code="SETTING_LOCKED_BY_ENV",
        ) from exc
    except settings_service.SettingsValidationError as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
            code="INVALID_SETTINGS",
        ) from exc


@router.post("/settings/{section}/reset", response_model=AdminSettingsResponse)
async def reset_settings_section(
    section: SettingsSection,
    db: AsyncSessionDependency,
    _admin: AdminUserDependency,
):
    """Reset unlocked settings in the given section back to built-in defaults."""
    try:
        return await settings_service.reset_settings_section(db, section)
    except settings_service.SettingsValidationError as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
            code="INVALID_SETTINGS",
        ) from exc


@router.post("/settings/email/test", response_model=MessageResponse)
async def send_test_email(
    body: TestEmailRequest,
    _db: AsyncSessionDependency,
    current_admin: AdminUserDependency,
):
    """Send a test email using either current saved SMTP settings or draft form values."""
    locked_keys = get_env_locked_keys()

    def _pick(key: str, draft_value):
        if key in locked_keys or draft_value is None:
            return getattr(settings, key)
        return draft_value

    from_address = str(_pick("email_from_address", body.email_from_address)).strip()
    from_name = str(_pick("email_from_name", body.email_from_name)).strip()
    smtp_host = str(_pick("smtp_host", body.smtp_host)).strip()
    smtp_port = int(_pick("smtp_port", body.smtp_port))
    smtp_security = _pick("smtp_security", body.smtp_security)
    smtp_username = str(_pick("smtp_username", body.smtp_username)).strip()
    smtp_validate_certs = bool(_pick("smtp_validate_certs", body.smtp_validate_certs))
    smtp_timeout_seconds = float(_pick("smtp_timeout_seconds", body.smtp_timeout_seconds))

    if "smtp_password" in locked_keys:
        smtp_password = settings.smtp_password
    elif body.clear_smtp_password:
        smtp_password = ""
    elif body.smtp_password is not None and body.smtp_password != "":
        smtp_password = body.smtp_password
    else:
        smtp_password = settings.smtp_password

    for label, value in (
        ("email_from_name", from_name),
        ("email_from_address", from_address),
        ("smtp_host", smtp_host),
    ):
        if "\r" in value or "\n" in value:
            raise AppError(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{label} must not contain newline characters",
                code="INVALID_SETTINGS",
            )

    if not from_address:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Sender email address is required to send a test email",
            code="INVALID_SETTINGS",
        )
    try:
        from_address = normalize_email(from_address)
    except ValueError as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid sender email address: {exc}",
            code="INVALID_SETTINGS",
        ) from exc

    if not smtp_host:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="SMTP host is required to send a test email",
            code="INVALID_SETTINGS",
        )
    if smtp_password and not smtp_username:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="SMTP username must be set when SMTP password is provided",
            code="INVALID_SETTINGS",
        )

    target_email = body.to_email or current_admin.email
    config = email_lib.SmtpDeliveryConfig(
        email_from_address=from_address,
        email_from_name=from_name,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_security=smtp_security,
        smtp_username=smtp_username,
        smtp_password=smtp_password,
        smtp_validate_certs=smtp_validate_certs,
        smtp_timeout_seconds=smtp_timeout_seconds,
    )
    try:
        await email_lib.send_test_email(target_email, config)
    except email_lib.EmailDeliveryError as exc:
        raise AppError(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
            code="EMAIL_DELIVERY_FAILED",
        ) from exc

    return MessageResponse(detail=f"Test email sent to {target_email}")


@router.post("/settings/webpush/generate-vapid", response_model=GenerateVapidResponse)
async def generate_vapid_keys(
    db: AsyncSessionDependency,
    current_admin: AdminUserDependency,
):
    """Generate a new VAPID P-256 keypair, persist it, and clear stored browser subscriptions."""
    try:
        public_key, cleared_count, snapshot = await settings_service.generate_and_store_vapid_keys(
            db,
            actor=current_admin,
        )
    except settings_service.SettingLockedByEnvError as exc:
        raise AppError(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
            code="SETTING_LOCKED_BY_ENV",
        ) from exc
    except settings_service.SettingsValidationError as exc:
        raise AppError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
            code="INVALID_SETTINGS",
        ) from exc

    return GenerateVapidResponse(
        vapid_public_key=public_key,
        vapid_private_key_set=True,
        cleared_subscriptions=cleared_count,
        settings=snapshot,
    )


@router.get("/users", response_model=AdminUserListResponse)
async def list_admin_users(
    db: AsyncSessionDependency,
    _admin: AdminUserDependency,
    search: str | None = Query(default=None, max_length=100),
):
    """List users for admin management with optional search filtering."""
    users = await crud_user.list_users_for_admin(db, search=search)
    return AdminUserListResponse(
        users=[AdminUserResponse.model_validate(user) for user in users]
    )


@router.patch("/users/{user_uid}", response_model=AdminUserResponse)
async def update_admin_user(
    user_uid: uuid.UUID,
    body: AdminUserUpdate,
    db: AsyncSessionDependency,
    current_admin: AdminUserDependency,
):
    """Toggle admin/active/verified status on a user with self and last-admin safeguards."""
    target = await crud_user.get_user_by_id(db, user_uid)
    if target is None:
        raise AppError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
            code="USER_NOT_FOUND",
        )

    if target.uid == current_admin.uid:
        if body.is_admin is False:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot remove your own admin privileges",
                code="CANNOT_DEMOTE_SELF",
            )
        if body.is_active is False:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot deactivate your own account",
                code="CANNOT_DEACTIVATE_SELF",
            )

    next_admin = body.is_admin if body.is_admin is not None else bool(target.is_admin)
    next_active = body.is_active if body.is_active is not None else bool(target.is_active)
    was_active_admin = bool(target.is_admin) and bool(target.is_active)
    will_be_active_admin = next_admin and next_active

    if was_active_admin and not will_be_active_admin:
        active_admins = await crud_user.count_active_admins(db)
        if active_admins <= 1:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one active admin account is required",
                code="LAST_ADMIN_REQUIRED",
            )

    updated = await crud_user.update_user_admin_flags(
        db,
        target,
        is_admin=body.is_admin,
        is_active=body.is_active,
        email_verified=body.email_verified,
    )
    return AdminUserResponse.model_validate(updated)
