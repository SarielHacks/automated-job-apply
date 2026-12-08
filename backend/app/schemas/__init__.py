"""Schema package."""

from app.schemas.ats import AtsScoreResult, OptimizeResumeResult
from app.schemas.health import DatabaseHealthResponse, HealthResponse
from app.schemas.job_import import JobImportCreate, JobImportRead
from app.schemas.profile import ProfileCreate, ProfileRead, ProfileUpdate
from app.schemas.resume import ResumeRead, StructuredResumeData, StructuredResumeUpdate

__all__ = [
    "AtsScoreResult",
    "DatabaseHealthResponse",
    "HealthResponse",
    "JobImportCreate",
    "JobImportRead",
    "OptimizeResumeResult",
    "ProfileCreate",
    "ProfileRead",
    "ProfileUpdate",
    "ResumeRead",
    "StructuredResumeData",
    "StructuredResumeUpdate",
]
