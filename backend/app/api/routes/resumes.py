"""Resume upload, parsing, ATS scoring, optimisation, and download routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.ats import AtsScoreResult, OptimizeResumeResult
from app.schemas.resume import ResumeRead, StructuredResumeUpdate
from app.services import ats_service, resume_service
from app.services.pdf_service import build_download_filename
from app.services.resume_service import (
    ProfileNotFoundError,
    ResumeNotFoundError,
    ResumeServiceError,
)

profile_router = APIRouter(prefix="/profiles/{profile_id}/resumes", tags=["resumes"])
router = APIRouter(prefix="/resumes", tags=["resumes"])


def _http_for_service(exc: Exception) -> HTTPException:
    if isinstance(exc, ProfileNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ResumeNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ResumeServiceError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unexpected resume error")


@profile_router.post("", response_model=ResumeRead, status_code=status.HTTP_201_CREATED)
async def upload_profile_resume(
    profile_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ResumeRead:
    content = await file.read()
    try:
        resume = resume_service.upload_original_resume(
            db,
            profile_id,
            file.filename,
            content,
            auto_parse=True,
        )
    except (ProfileNotFoundError, ResumeServiceError) as exc:
        raise _http_for_service(exc) from exc
    return ResumeRead.model_validate(resume)


@profile_router.get("", response_model=list[ResumeRead])
def list_profile_resumes(profile_id: str, db: Session = Depends(get_db)) -> list[ResumeRead]:
    try:
        resumes = resume_service.list_profile_resumes(db, profile_id)
    except ProfileNotFoundError as exc:
        raise _http_for_service(exc) from exc
    return [ResumeRead.model_validate(item) for item in resumes]


@router.get("/{resume_id}", response_model=ResumeRead)
def get_resume(resume_id: str, db: Session = Depends(get_db)) -> ResumeRead:
    try:
        resume = resume_service.get_resume(db, resume_id)
    except ResumeNotFoundError as exc:
        raise _http_for_service(exc) from exc
    return ResumeRead.model_validate(resume)


@router.post("/{resume_id}/parse", response_model=ResumeRead)
def parse_resume(resume_id: str, db: Session = Depends(get_db)) -> ResumeRead:
    try:
        resume = resume_service.parse_stored_resume(db, resume_id)
    except (ResumeNotFoundError, ResumeServiceError) as exc:
        raise _http_for_service(exc) from exc
    return ResumeRead.model_validate(resume)


@router.patch("/{resume_id}/structured", response_model=ResumeRead)
def update_structured_resume(
    resume_id: str,
    payload: StructuredResumeUpdate,
    db: Session = Depends(get_db),
) -> ResumeRead:
    try:
        resume = resume_service.update_structured_data(db, resume_id, payload.structured_data)
    except (ResumeNotFoundError, ResumeServiceError) as exc:
        raise _http_for_service(exc) from exc
    return ResumeRead.model_validate(resume)


@router.post("/{resume_id}/score", response_model=AtsScoreResult)
def score_resume(resume_id: str, db: Session = Depends(get_db)) -> AtsScoreResult:
    try:
        return ats_service.score_resume(db, resume_id)
    except (ResumeNotFoundError, ResumeServiceError) as exc:
        raise _http_for_service(exc) from exc


@router.post("/{resume_id}/optimize", response_model=OptimizeResumeResult)
def optimize_resume(resume_id: str, db: Session = Depends(get_db)) -> OptimizeResumeResult:
    try:
        source, optimized, changes = resume_service.create_optimized_resume(db, resume_id)
        # Score the new optimized version for immediate UI feedback.
        scored = ats_service.score_resume(db, optimized.id)
    except (ProfileNotFoundError, ResumeNotFoundError, ResumeServiceError) as exc:
        raise _http_for_service(exc) from exc

    return OptimizeResumeResult(
        source_resume_id=source.id,
        optimized_resume=ResumeRead.model_validate(scored.resume),
        ats_score=scored.ats_score,
        changes_summary=changes,
        disclaimer=ats_service.ATS_DISCLAIMER,
    )


@router.get("/{resume_id}/download")
def download_resume(resume_id: str, db: Session = Depends(get_db)) -> FileResponse:
    try:
        resume, absolute = resume_service.open_resume_file(db, resume_id)
    except (ResumeNotFoundError, ResumeServiceError) as exc:
        raise _http_for_service(exc) from exc

    media_type = "application/pdf"
    if absolute.suffix.lower() == ".docx":
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(
        path=str(absolute),
        media_type=media_type,
        filename=build_download_filename(resume),
        content_disposition_type="attachment",
    )
