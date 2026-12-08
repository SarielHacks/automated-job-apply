"""Canonical jobs API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.routes.evaluations import _evaluation_read
from app.database import get_db
from app.schemas.evaluation import EvaluationRead
from app.schemas.job import JobRead
from app.services import evaluation_service, job_service
from app.services.evaluation_service import EvaluationServiceError
from app.services.job_service import JobNotFoundError, JobServiceError

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _job_read(job, counts: dict[str, int]) -> JobRead:
    payload = JobRead.model_validate(job)
    payload.evaluation_count = counts.get(job.id, 0)
    return payload


@router.get("", response_model=list[JobRead])
def list_jobs(db: Session = Depends(get_db)) -> list[JobRead]:
    counts = job_service.evaluation_counts_by_job(db)
    return [_job_read(job, counts) for job in job_service.list_jobs(db)]


@router.get("/{job_id}", response_model=JobRead)
def get_job(job_id: str, db: Session = Depends(get_db)) -> JobRead:
    try:
        job = job_service.get_job(db, job_id)
    except JobNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    counts = job_service.evaluation_counts_by_job(db)
    return _job_read(job, counts)


@router.get("/{job_id}/evaluations", response_model=list[EvaluationRead])
def list_evaluations_for_job(job_id: str, db: Session = Depends(get_db)) -> list[EvaluationRead]:
    try:
        job_service.get_job(db, job_id)
    except JobNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    rows = evaluation_service.list_job_evaluations(db, job_id)
    return [_evaluation_read(db, row) for row in rows]


@router.post("/{job_id}/evaluate/{profile_id}", response_model=EvaluationRead)
def evaluate_job_for_profile(
    job_id: str,
    profile_id: str,
    db: Session = Depends(get_db),
) -> EvaluationRead:
    try:
        evaluation, _created = evaluation_service.evaluate_job_for_profile(
            db, profile_id=profile_id, job_id=job_id
        )
    except EvaluationServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except JobServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _evaluation_read(db, evaluation)
