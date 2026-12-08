"""Evaluation detail, priority recalculation, and job-specific resume tailoring routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.job import JobPosting
from app.schemas.evaluation import EvaluationRead, TailorResumeResponse
from app.schemas.resume import ResumeRead
from app.services import evaluation_service, resume_service
from app.services.evaluation_service import EvaluationNotFoundError, EvaluationServiceError
from app.services.resume_service import ResumeServiceError

router = APIRouter(tags=["evaluations"])
profile_router = APIRouter(prefix="/profiles/{profile_id}/evaluations", tags=["evaluations"])


def _evaluation_read(db: Session, evaluation) -> EvaluationRead:
    payload = EvaluationRead.model_validate(evaluation)
    job = db.get(JobPosting, evaluation.job_id)
    if job is not None:
        payload.applicant_count = job.applicant_count
        payload.applicant_count_is_estimate = job.applicant_count_is_estimate
        payload.job_title = job.job_title
        payload.company_name = job.company_name
    return payload


@router.get("/evaluations/{evaluation_id}", response_model=EvaluationRead)
def get_evaluation(evaluation_id: str, db: Session = Depends(get_db)) -> EvaluationRead:
    try:
        evaluation = evaluation_service.get_evaluation(db, evaluation_id)
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _evaluation_read(db, evaluation)


@profile_router.get("", response_model=list[EvaluationRead])
def list_profile_evaluations(
    profile_id: str,
    priority_tier: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> list[EvaluationRead]:
    try:
        rows = evaluation_service.list_profile_evaluations(
            db, profile_id, priority_tier=priority_tier
        )
    except EvaluationServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return [_evaluation_read(db, row) for row in rows]


@profile_router.post("/recalculate-priorities", response_model=list[EvaluationRead])
def recalculate_profile_priorities(
    profile_id: str,
    db: Session = Depends(get_db),
) -> list[EvaluationRead]:
    try:
        rows = evaluation_service.recalculate_priorities_for_profile(db, profile_id)
    except EvaluationServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return [_evaluation_read(db, row) for row in rows]


@router.post("/evaluations/{evaluation_id}/tailor-resume", response_model=TailorResumeResponse)
def tailor_resume_for_evaluation(
    evaluation_id: str,
    db: Session = Depends(get_db),
) -> TailorResumeResponse:
    try:
        evaluation = evaluation_service.get_evaluation(db, evaluation_id)
        resume = resume_service.tailor_resume_for_job(
            db,
            profile_id=evaluation.profile_id,
            job_id=evaluation.job_id,
        )
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (EvaluationServiceError, ResumeServiceError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return TailorResumeResponse(
        evaluation=_evaluation_read(db, evaluation),
        resume=ResumeRead.model_validate(resume),
    )
