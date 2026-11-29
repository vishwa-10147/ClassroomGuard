import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.app.core.config import settings
from backend.app.core.database import AsyncSessionLocal, init_db
from backend.app.core.security import hash_password
from backend.app.models.alert import Alert
from backend.app.models.audit_log import AuditLog
from backend.app.models.camera import Camera
from backend.app.models.classroom import Classroom
from backend.app.models.detection_event import DetectionEvent
from backend.app.models.incident import Incident
from backend.app.models.organization import Organization
from backend.app.models.recording import Recording
from backend.app.models.user import User
from sqlalchemy import select

# Admin of the second organisation; tests use it to check that tenants stay apart
OTHER_ADMIN = {"email": "other.admin@classguard.dev", "password": "Other@12345"}
OTHER_EVIDENCE_FILE = "other_college_cam9_evidence.jpg"
# Smallest valid JPEG (1x1 px)
_TINY_JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f"
    "141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101"
    "011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403"
    "050504040000017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a1617"
    "18191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a83"
    "8485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7"
    "d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008010100003f00fbd3ffd9"
)

CLASSROOMS = [
    {
        "id": "cls-001",
        "name": "CS 101 - Intro to Programming",
        "building": "Engineering",
        "floor": 1,
        "room_number": "101",
        "total_seats": 60,
    },
    {
        "id": "cls-002",
        "name": "CS 301 - Machine Learning",
        "building": "Engineering",
        "floor": 3,
        "room_number": "301",
        "total_seats": 45,
    },
    {
        "id": "cls-003",
        "name": "MATH 202 - Linear Algebra",
        "building": "Science",
        "floor": 2,
        "room_number": "202",
        "total_seats": 80,
    },
]

CAMERAS = [
    {"id": "cam-001", "name": "Front Left", "camera_id": "CAM-FRONT-L", "classroom_id": "cls-001", "status": "online", "fps": 30, "resolution": "1920x1080", "ai_processing": True, "ai_model": "yolov8m", "stream_url": "http://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4"},
    {"id": "cam-002", "name": "Front Right", "camera_id": "CAM-FRONT-R", "classroom_id": "cls-001", "status": "online", "fps": 30, "resolution": "1920x1080", "ai_processing": True, "ai_model": "yolov8m", "stream_url": "http://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ElephantsDream.mp4"},
    {"id": "cam-003", "name": "Main Camera", "camera_id": "CAM-MAIN", "classroom_id": "cls-002", "status": "online", "fps": 25, "resolution": "1280x720", "ai_processing": True, "ai_model": "yolov8m", "stream_url": "http://commondatastorage.googleapis.com/gtv-videos-bucket/sample/TearsOfSteel.mp4"},
    {"id": "cam-004", "name": "Side Camera", "camera_id": "CAM-SIDE", "classroom_id": "cls-002", "status": "offline", "fps": 0, "resolution": "1920x1080", "ai_processing": False},
    {"id": "cam-005", "name": "Overview", "camera_id": "CAM-OVERVIEW", "classroom_id": "cls-003", "status": "online", "fps": 30, "resolution": "1920x1080", "ai_processing": True, "ai_model": "yolov8m-pose", "stream_url": "http://commondatastorage.googleapis.com/gtv-videos-bucket/sample/Sintel.mp4"},
    {"id": "cam-006", "name": "Close-up", "camera_id": "CAM-CLOSE", "classroom_id": "cls-003", "status": "connecting", "fps": 0, "resolution": "1920x1080", "ai_processing": False},
]

EVENTS = [
    {"id": "evt-001", "event_type": "PHONE_USAGE_DETECTED", "severity": "high", "classroom_id": "cls-001", "camera_id": "cam-001", "seat_id": "S015", "confidence": 0.92, "tracker_id": 3, "bounding_box": {"x": 120, "y": 240, "w": 80, "h": 60}, "metadata_json": {"object_class": "cell_phone", "duration_frames": 12}},
    {"id": "evt-002", "event_type": "PERSON_ENTERED", "severity": "info", "classroom_id": "cls-001", "camera_id": "cam-002", "confidence": 0.88, "tracker_id": 7, "metadata_json": {"action": "entered"}},
    {"id": "evt-003", "event_type": "PHONE_USAGE_DETECTED", "severity": "critical", "classroom_id": "cls-002", "camera_id": "cam-003", "seat_id": "S008", "confidence": 0.97, "tracker_id": 1, "bounding_box": {"x": 340, "y": 180, "w": 70, "h": 55}, "metadata_json": {"object_class": "cell_phone", "duration_frames": 45}},
    {"id": "evt-004", "event_type": "UNAUTHORIZED_ACCESS", "severity": "critical", "classroom_id": "cls-003", "camera_id": "cam-005", "confidence": 0.85, "tracker_id": 12, "metadata_json": {"reason": "after_hours"}},
    {"id": "evt-005", "event_type": "CAMERA_OFFLINE", "severity": "medium", "classroom_id": "cls-002", "camera_id": "cam-004", "metadata_json": {"reason": "network_timeout"}},
    {"id": "evt-006", "event_type": "PHONE_USAGE_DETECTED", "severity": "high", "classroom_id": "cls-001", "camera_id": "cam-001", "seat_id": "S022", "confidence": 0.89, "tracker_id": 5, "bounding_box": {"x": 450, "y": 300, "w": 75, "h": 58}, "metadata_json": {"object_class": "calculator", "duration_frames": 8}},
    {"id": "evt-007", "event_type": "PERSON_EXITED", "severity": "info", "classroom_id": "cls-003", "camera_id": "cam-005", "confidence": 0.91, "tracker_id": 9, "metadata_json": {"action": "exited"}},
    {"id": "evt-008", "event_type": "CAMERA_ONLINE", "severity": "info", "classroom_id": "cls-002", "camera_id": "cam-004", "metadata_json": {"reason": "reconnected"}},
]

ALERTS = [
    {"id": "alt-001", "title": "Phone Detected - Row C", "description": "Student at seat S015 using cell phone during lecture", "severity": "high", "status": "active", "classroom_id": "cls-001", "camera_id": "cam-001", "event_id": "evt-001"},
    {"id": "alt-002", "title": "Phone Detected - Seat 8", "description": "Student at seat S008 using cell phone extensively (45 frames)", "severity": "critical", "status": "acknowledged", "classroom_id": "cls-002", "camera_id": "cam-003", "event_id": "evt-003", "ack_by_role": "admin"},
    {"id": "alt-003", "title": "Calculator Usage Detected", "description": "Possible calculator usage at seat S022 in CS 101", "severity": "high", "status": "active", "classroom_id": "cls-001", "camera_id": "cam-001", "event_id": "evt-006"},
    {"id": "alt-004", "title": "Camera Offline", "description": "Side Camera in CS 301 has gone offline", "severity": "medium", "status": "active", "classroom_id": "cls-002", "camera_id": "cam-004", "event_id": "evt-005"},
    {"id": "alt-005", "title": "After-Hours Access", "description": "Unauthorized person detected in MATH 202 after hours", "severity": "critical", "status": "resolved", "classroom_id": "cls-003", "camera_id": "cam-005", "event_id": "evt-004", "resolved_by_role": "security"},
]

INCIDENTS = [
    {"id": "inc-001", "title": "Repeated Phone Usage in CS 101", "description": "Multiple phone detection events in CS 101 during midterm. Student at S015 and S022 flagged repeatedly.", "severity": "high", "status": "investigating", "classroom_id": "cls-001", "camera_id": "cam-001", "event_ids": ["evt-001", "evt-006"]},
    {"id": "inc-002", "title": "Camera System Failure", "description": "Side Camera in CS 301 went offline during lecture. Network issue suspected.", "severity": "medium", "status": "open", "classroom_id": "cls-002", "camera_id": "cam-004", "event_ids": ["evt-005"]},
]

RECORDINGS = [
    {"id": "rec-001", "name": "CS 101 - Mon AM", "filename": "cs101_20260825_am.mp4", "classroom_id": "cls-001", "camera_id": "cam-001", "duration": 5400.0, "file_size": 1250000000, "processing_state": "completed", "processing_progress": 100, "current_frame": 162000, "total_frames": 162000, "detection_count": 24, "event_count": 3},
    {"id": "rec-002", "name": "CS 301 - Mon AM", "filename": "cs301_20260825_am.mp4", "classroom_id": "cls-002", "camera_id": "cam-003", "duration": 3600.0, "file_size": 890000000, "processing_state": "processing", "processing_progress": 65, "current_frame": 58500, "total_frames": 90000, "detection_count": 12, "event_count": 2},
    {"id": "rec-003", "name": "MATH 202 - Mon PM", "filename": "math202_20260825_pm.mp4", "classroom_id": "cls-003", "camera_id": "cam-005", "duration": 2700.0, "file_size": 650000000, "processing_state": "queued", "processing_progress": 0, "current_frame": 0, "total_frames": 81000},
]


async def seed_data():
    await init_db()
    async with AsyncSessionLocal() as db:
        now = datetime.now(UTC)

        # Check if data already exists
        existing = await db.execute(select(Classroom).limit(1))
        if existing.scalar_one_or_none():
            print("Data already exists. Skipping seed.")
            return

        # Get user IDs for foreign keys
        users_result = await db.execute(select(User))
        seeded_users = users_result.scalars().all()
        users = {u.role: u.id for u in seeded_users}
        organization_id = next((u.organization_id for u in seeded_users if u.organization_id), None)
        if organization_id is None:
            raise RuntimeError("Seed users must belong to an organization before seed data is created")
        security_id = users.get("security", "unknown")

        # Create classrooms
        for c in CLASSROOMS:
            classroom = Classroom(
                id=c["id"],
                name=c["name"],
                building=c["building"],
                floor=c["floor"],
                room_number=c["room_number"],
                total_seats=c["total_seats"],
                organization_id=organization_id,
            )
            db.add(classroom)
        await db.flush()
        print(f"  [created] {len(CLASSROOMS)} classrooms")

        # Create cameras
        for c in CAMERAS:
            camera = Camera(
                id=c["id"],
                name=c["name"],
                camera_id=c["camera_id"],
                classroom_id=c["classroom_id"],
                status=c["status"],
                fps=c["fps"],
                resolution=c["resolution"],
                ai_processing=c["ai_processing"],
                ai_model=c.get("ai_model"),
                organization_id=organization_id,
            )
            db.add(camera)
        await db.flush()
        print(f"  [created] {len(CAMERAS)} cameras")

        # Create events
        for i, e in enumerate(EVENTS):
            event = DetectionEvent(
                id=e["id"],
                event_type=e["event_type"],
                severity=e["severity"],
                classroom_id=e["classroom_id"],
                camera_id=e["camera_id"],
                seat_id=e.get("seat_id"),
                confidence=e.get("confidence"),
                tracker_id=e.get("tracker_id"),
                bounding_box=e.get("bounding_box"),
                metadata_json=e.get("metadata_json"),
                timestamp=now - timedelta(hours=len(EVENTS) - i),
                organization_id=organization_id,
            )
            db.add(event)
        await db.flush()
        print(f"  [created] {len(EVENTS)} detection events")

        # Create alerts
        for a in ALERTS:
            alert = Alert(
                id=a["id"],
                title=a["title"],
                description=a["description"],
                severity=a["severity"],
                status=a["status"],
                classroom_id=a.get("classroom_id"),
                camera_id=a.get("camera_id"),
                event_id=a.get("event_id"),
                acknowledged_by=users.get(a["ack_by_role"]) if a.get("ack_by_role") else None,
                acknowledged_at=now - timedelta(hours=2) if a["status"] != "active" else None,
                resolved_by=users.get(a["resolved_by_role"]) if a.get("resolved_by_role") else None,
                resolved_at=now - timedelta(hours=1) if a["status"] == "resolved" else None,
                organization_id=organization_id,
            )
            db.add(alert)
        await db.flush()
        print(f"  [created] {len(ALERTS)} alerts")

        # Create incidents
        for inc in INCIDENTS:
            incident = Incident(
                id=inc["id"],
                title=inc["title"],
                description=inc["description"],
                severity=inc["severity"],
                status=inc["status"],
                classroom_id=inc.get("classroom_id"),
                camera_id=inc.get("camera_id"),
                assigned_to=security_id if inc["status"] == "investigating" else None,
                event_ids=inc.get("event_ids"),
                organization_id=organization_id,
            )
            db.add(incident)
        await db.flush()
        print(f"  [created] {len(INCIDENTS)} incidents")

        # Create recordings
        for r in RECORDINGS:
            recording = Recording(
                id=r["id"],
                name=r["name"],
                filename=r["filename"],
                classroom_id=r.get("classroom_id"),
                camera_id=r.get("camera_id"),
                duration=r["duration"],
                file_size=r["file_size"],
                processing_state=r["processing_state"],
                processing_progress=r["processing_progress"],
                current_frame=r["current_frame"],
                total_frames=r["total_frames"],
                detection_count=r.get("detection_count", 0),
                event_count=r.get("event_count", 0),
                organization_id=organization_id,
            )
            db.add(recording)
        await db.flush()
        print(f"  [created] {len(RECORDINGS)} recordings")

        # A second college, so tests can check that one organisation never sees another's data
        db.add(Organization(id="org-other-001", name="Other College", slug="other-college", plan="enterprise"))
        await db.flush()
        db.add(Incident(
            id="inc-other-001", title="Other college incident", description="Must stay invisible",
            severity="high", status="open", organization_id="org-other-001",
        ))
        db.add(Recording(
            id="rec-other-001", name="Other college recording", filename="other-college.mp4",
            duration=0, file_size=0, processing_state="completed", processing_progress=100,
            current_frame=0, total_frames=0, organization_id="org-other-001",
        ))
        db.add(User(
            id="usr-other-admin", name="Other College Admin", email=OTHER_ADMIN["email"],
            password_hash=hash_password(OTHER_ADMIN["password"]), role="admin", status="active",
            is_active=True, organization_id="org-other-001",
        ))
        db.add(Classroom(
            id="cls-other-001", name="Other college hall", building="Main", floor=1,
            room_number="1", total_seats=10, organization_id="org-other-001",
        ))
        await db.flush()
        db.add(Camera(
            id="cam-other-001", name="Other college camera", camera_id="other-cam-001",
            classroom_id="cls-other-001", status="online", fps=0, resolution="1920x1080",
            ai_processing=False, stream_url="rtsp://otheradmin:other-secret@10.9.9.9/live",
            organization_id="org-other-001",
        ))
        await db.flush()
        db.add(DetectionEvent(
            id="evt-other-001", event_type="PHONE_USAGE", severity="high", classroom_id="cls-other-001",
            camera_id="cam-other-001", confidence=0.9,
            metadata_json={"message": "Other college detection", "evidence_path": f"storage/evidence/{OTHER_EVIDENCE_FILE}"},
            timestamp=now - timedelta(hours=1), organization_id="org-other-001",
        ))
        db.add(Alert(
            id="alt-other-001", title="Other college alert", description="Must stay invisible",
            severity="high", status="active", classroom_id="cls-other-001", camera_id="cam-other-001",
            organization_id="org-other-001",
        ))
        db.add(AuditLog(
            user_id="usr-other-admin", user_name="Other College Admin", action="login",
            resource_type="auth", details="other-college-audit-marker", organization_id="org-other-001",
        ))
        await db.flush()
        evidence_dir = Path(settings.storage_path) / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        (evidence_dir / OTHER_EVIDENCE_FILE).write_bytes(_TINY_JPEG)
        print("  [created] isolation fixtures for a second organisation")

        await db.commit()
        print("\nDone. Seed data created successfully.")


if __name__ == "__main__":
    asyncio.run(seed_data())
