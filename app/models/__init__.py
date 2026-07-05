# Import semua model agar Alembic bisa detect otomatis
from app.models.profile import CandidateProfile
from app.models.job import Job, JobSource
from app.models.match import JobMatch, Notification, JobDecision

__all__ = [
    "CandidateProfile",
    "Job",
    "JobSource",
    "JobMatch",
    "Notification",
    "JobDecision",
]