from datetime import datetime

from backend.app.api.dependencies import get_db, require_permission
from backend.app.models.audit_log import AuditLog
from backend.app.models.user import User
from backend.app.schemas.audit_log import (
    AuditLogCreate,
    AuditLogResponse,
)
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/audit-logs", tags=["Audit Logs"])


def _org_scope(user: User) -> tuple:
    """Super admins see every organisation's log; everyone else sees only their own.

    Rows written before audit entries carried an organisation are matched through their user.
    """
    if user.role == "super_admin":
        return ()
    if not user.organization_id:
        return (AuditLog.id.is_(None),)
    org_users = select(User.id).where(User.organization_id == user.organization_id)
    return (
        or_(
            AuditLog.organization_id == user.organization_id,
            and_(AuditLog.organization_id.is_(None), AuditLog.user_id.in_(org_users)),
        ),
    )


@router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user_id: str | None = Query(None),
    user_name: str | None = Query(None),
    action: str | None = Query(None),
    resource_type: str | None = Query(None),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    _user: User = Depends(require_permission("audit_logs:read")),
    db: AsyncSession = Depends(get_db),
):
    query = select(AuditLog).where(*_org_scope(_user)).order_by(AuditLog.timestamp.desc())

    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    if user_name:
        query = query.where(AuditLog.user_name.ilike(f"%{user_name}%"))
    if action:
        query = query.where(AuditLog.action == action)
    if resource_type:
        query = query.where(AuditLog.resource_type == resource_type)
    if start_date:
        query = query.where(AuditLog.timestamp >= start_date)
    if end_date:
        query = query.where(AuditLog.timestamp <= end_date)

    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/count")
async def audit_log_count(
    _user: User = Depends(require_permission("audit_logs:read")),
    db: AsyncSession = Depends(get_db),
):
    total = await db.scalar(select(func.count()).select_from(AuditLog).where(*_org_scope(_user)))
    return {"total": total or 0}


@router.post("", response_model=AuditLogResponse, status_code=201)
async def create_audit_log(
    body: AuditLogCreate,
    _user: User = Depends(require_permission("audit_logs:write")),
    db: AsyncSession = Depends(get_db),
):
    log = AuditLog(
        user_id=body.user_id,
        user_name=body.user_name,
        action=body.action,
        resource_type=body.resource_type,
        resource_id=body.resource_id,
        details=body.details,
        ip_address=body.ip_address,
        organization_id=_user.organization_id,
    )
    db.add(log)
    await db.commit()
    await db.refresh(log)
    return log
