from datetime import UTC, datetime
from pathlib import Path

from backend.app.api.dependencies import get_db, require_permission
from backend.app.core.config import settings
from backend.app.models.detection_event import DetectionEvent
from backend.app.models.organization import Organization
from backend.app.models.user import User
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1/evidence", tags=["Evidence"])

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _frames_dir() -> Path:
    base = Path(settings.storage_path)
    d = base / "frames"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _evidence_dir() -> Path:
    base = Path(settings.storage_path)
    d = base / "evidence"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_evidence_path(directory: Path, filename: str) -> Path:
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename")
    try:
        base = directory.resolve()
        candidate = (base / filename).resolve()
        candidate.relative_to(base)
    except (OSError, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename")
    if candidate.suffix.lower() not in IMAGE_EXTENSIONS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported image type")
    return candidate


def _basename(path: str | None) -> str | None:
    if not isinstance(path, str) or not path:
        return None
    return path.replace("\\", "/").rsplit("/", 1)[-1] or None


def _org_id(user: User) -> str:
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="User is not associated with an organization")
    return user.organization_id


_EVIDENCE_PATH = DetectionEvent.metadata_json["evidence_path"].as_string()


async def _org_evidence_files(db: AsyncSession, organization_id: str) -> set[str]:
    """Evidence images referenced by this organisation's detection events."""
    rows = await db.execute(
        select(_EVIDENCE_PATH).where(
            DetectionEvent.organization_id == organization_id,
            _EVIDENCE_PATH.isnot(None),
        )
    )
    return {name for (path,) in rows.all() if (name := _basename(path))}


async def _owns_evidence_file(db: AsyncSession, organization_id: str, filename: str) -> bool:
    rows = await db.execute(
        select(_EVIDENCE_PATH).where(
            DetectionEvent.organization_id == organization_id,
            _EVIDENCE_PATH.like(f"%{filename}"),
        ).limit(50)
    )
    return any(_basename(path) == filename for (path,) in rows.all())


async def _may_see_periodic_frames(db: AsyncSession, user: User) -> bool:
    """Periodic frames carry no organisation, so they are shown only on single-organisation installs
    (or to super admins), never to staff of one tenant on a shared install."""
    if user.role == "super_admin":
        return True
    org_count = await db.scalar(select(func.count()).select_from(Organization)) or 0
    return org_count <= 1


def _scan_directory(directory: Path, source: str, only: set[str] | None = None) -> list[dict]:
    items = []
    for file_path in sorted(directory.iterdir()):
        if not file_path.is_file():
            continue
        if file_path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        if only is not None and file_path.name not in only:
            continue
        stat = file_path.stat()
        items.append({
            "filename": file_path.name,
            "url": f"/api/v1/evidence/frames/{file_path.name}",
            "size": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
            "source": source,
        })
    return items


@router.get("/frames")
async def list_frames(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_permission("recordings:read")),
):
    if not await _may_see_periodic_frames(db, _user):
        return {"items": []}
    items = _scan_directory(_frames_dir(), "periodic")
    return {"items": items}


@router.get("/alerts")
async def list_alert_frames(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_permission("recordings:read")),
):
    owned = await _org_evidence_files(db, _org_id(_user))
    items = _scan_directory(_evidence_dir(), "alert", only=owned)
    return {"items": items}


@router.get("/frames/{filename}")
async def serve_frame(
    filename: str,
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_permission("recordings:read")),
):
    organization_id = _org_id(_user)
    not_found = HTTPException(status_code=404, detail="Frame not found")

    file_path = _safe_evidence_path(_evidence_dir(), filename)
    if file_path.is_file():
        if not await _owns_evidence_file(db, organization_id, filename):
            raise not_found
    else:
        file_path = _safe_evidence_path(_frames_dir(), filename)
        if not file_path.is_file() or not await _may_see_periodic_frames(db, _user):
            raise not_found

    media_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }
    return FileResponse(
        path=str(file_path),
        media_type=media_types.get(file_path.suffix.lower(), "application/octet-stream"),
    )
