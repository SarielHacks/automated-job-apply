"""Evaluation detail and job-specific resume tailoring routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.evaluation import EvaluationRead, TailorResumeResponse
from app.schemas.resume import ResumeRead
from app.services import evaluation_service, resume_service
from app.services.evaluation_service import EvaluationNotFoundError, EvaluationServiceError
from app.services.resume_service import ResumeServiceError

router = APIRouter(tags=["evaluations"])
profile_router = APIRouter(prefix="/profiles/{profile_id}/evaluations", tags=["evaluations"])


@router.get("/evaluations/{evaluation_id}", response_model=EvaluationRead)
def get_evaluation(evaluation_id: str, db: Session = Depends(get_db)) -> EvaluationRead:
    try:
        evaluation = evaluation_service.get_evaluation(db, evaluation_id)
    except EvaluationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return EvaluationRead.model_validate(evaluation)


@profile_router.get("", response_model=list[EvaluationRead])
def list_profile_evaluations(profile_id: str, db: Session = Depends(get_db)) -> list[EvaluationRead]:
    rows = evaluation_service.list_profile_evaluations(db, profile_id)
    return [EvaluationRead.model_validate(row) for row in rows]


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
        evaluation=EvaluationRead.model_validate(evaluation),
        resume=ResumeRead.model_validate(resume),
    )
