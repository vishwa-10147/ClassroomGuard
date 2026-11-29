from __future__ import annotations

import hmac
import json
import re
from collections.abc import AsyncGenerator

from backend.app.core.config import settings
from backend.app.core.database import AsyncSessionLocal
from backend.app.core.permissions import ROLE_PERMISSIONS
from backend.app.core.security import decode_access_token
from backend.app.core.tenant import current_org_id
from backend.app.models.role import Role
from backend.app.models.user import User
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

bearer_scheme = HTTPBearer(auto_error=False)

# <video>, <img> MJPEG streams and download links cannot send headers, so these GET routes alone
# accept ?token=. Everywhere else a token in the URL is ignored: URLs end up in logs and history.
_QUERY_TOKEN_PATHS = re.compile(
    r"^/api/v1/(recordings/[^/]+/file|cameras/[^/]+/(stream|snapshot)|uploads/(video/)?[^/]+)$"
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = None
    if credentials:
        token = credentials.credentials
    elif (
        "token" in request.query_params
        and request.method == "GET"
        and _QUERY_TOKEN_PATHS.match(request.url.path)
    ):
        token = request.query_params["token"]

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")
        token_type = payload.get("type")
        if token_type != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type",
            )
        token_org_id = payload.get("organization_id")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        )

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        )

    result = await db.execute(
        select(User).where(
            User.id == user_id,
            User.is_active.is_(True),
            User.status == "active",
        )
    )

    user = result.scalar_one_or_none()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )

    if token_org_id != user.organization_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication context is no longer valid",
        )
    current_org_id.set(user.organization_id)

    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )
    return current_user


def require_roles(*allowed_roles: str):
    async def role_checker(
        current_user: User = Depends(get_current_user),
    ) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return current_user
    return role_checker


def _get_user_permissions(user: User) -> list[str]:
    """Extract permission list from user's role name."""
    return ROLE_PERMISSIONS.get(user.role, [])


def require_permission(permission: str):
    async def dep(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        permissions = await _load_user_permissions(current_user, db)
        if permission not in permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions: {permission} required",
            )
        return current_user
    return dep


def require_permission_or_service(permission: str):
    """Like require_permission, but also accepts the AI pipeline's X-Service-Token.

    Returns None when the caller authenticated as the service.
    """
    async def dep(
        request: Request,
        credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
        db: AsyncSession = Depends(get_db),
    ) -> User | None:
        service_token = request.headers.get("X-Service-Token")
        if service_token and settings.ai_service_token and hmac.compare_digest(
            service_token, settings.ai_service_token
        ):
            return None
        user = await get_current_user(request, credentials, db)
        if permission not in await _load_user_permissions(user, db):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions: {permission} required",
            )
        return user
    return dep


async def require_service(request: Request) -> None:
    """Only the AI pipeline (X-Service-Token) may call this endpoint."""
    service_token = request.headers.get("X-Service-Token")
    if not (service_token and settings.ai_service_token and hmac.compare_digest(
        service_token, settings.ai_service_token
    )):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Service token required")


async def _load_user_permissions(user: User, db: AsyncSession) -> list[str]:
    """Load persisted custom-role permissions, with built-in roles as fallback."""
    result = await db.execute(select(Role).where(Role.name == user.role))
    role = result.scalar_one_or_none()
    if role is None:
        return _get_user_permissions(user)
    try:
        permissions = json.loads(role.permissions)
    except (TypeError, json.JSONDecodeError):
        permissions = []
    if not isinstance(permissions, list) or not all(isinstance(item, str) for item in permissions):
        return []
    return permissions
