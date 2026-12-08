"""Import every model so SQLAlchemy metadata and relationships are registered."""

from app.models.application import Application
from app.models.base import Base
from app.models.evaluation import ProfileJobEvaluation
from app.models.job import JobPosting
from app.models.job_import import JobImport
from app.models.profile import CandidateProfile
from app.models.resume import ResumeVersion

__all__ = [
    "Application",
    "Base",
    "CandidateProfile",
    "JobImport",
    "JobPosting",
    "ProfileJobEvaluation",
    "ResumeVersion",
]
