"""Application create/update helpers with cross-profile ownership checks."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.application import Application
from app.models.evaluation import ProfileJobEvaluation
from app.models.resume import ResumeVersion


class ApplicationNotFoundError(LookupError):
    pass


class ApplicationServiceError(ValueError):
    pass


def get_application(db: Session, application_id: str) -> Application:
    application = db.get(Application, application_id)
    if application is None:
        raise ApplicationNotFoundError(f"Application {application_id} not found.")
    return application


def create_application(
    db: Session,
    *,
    evaluation_id: str,
    application_status: str = "draft",
    application_method: str = "manual",
    verification_status: str = "unverified",
    resume_version_id: str | None = None,
) -> Application:
    evaluation = db.get(ProfileJobEvaluation, evaluation_id)
    if evaluation is None:
        raise ApplicationServiceError("Evaluation does not exist.")

    if resume_version_id is not None:
        _assert_resume_belongs_to_evaluation_profile(db, evaluation, resume_version_id)

    application = Application(
        evaluation_id=evaluation_id,
        resume_version_id=resume_version_id,
        application_status=application_status,
        application_method=application_method,
        verification_status=verification_status,
    )
    db.add(application)
    db.commit()
    db.refresh(application)
    return application


def attach_resume_to_application(
    db: Session,
    application_id: str,
    resume_version_id: str,
) -> Application:
    """Attach a resume version to an application.

    Enforces that the resume belongs to the same candidate profile as the
    application's evaluation. Cross-profile attachment is rejected.
    """
    application = get_application(db, application_id)
    evaluation = db.get(ProfileJobEvaluation, application.evaluation_id)
    if evaluation is None:
        raise ApplicationServiceError("Application evaluation is missing.")

    _assert_resume_belongs_to_evaluation_profile(db, evaluation, resume_version_id)

    application.resume_version_id = resume_version_id
    db.add(application)
    db.commit()
    db.refresh(application)
    return application


def _assert_resume_belongs_to_evaluation_profile(
    db: Session,
    evaluation: ProfileJobEvaluation,
    resume_version_id: str,
) -> ResumeVersion:
    resume = db.get(ResumeVersion, resume_version_id)
    if resume is None:
        raise ApplicationServiceError("Resume version does not exist.")
    if resume.profile_id != evaluation.profile_id:
        raise ApplicationServiceError(
            "Resume cannot be attached to another profile's application."
        )
    return resume


def list_applications_for_evaluation(db: Session, evaluation_id: str) -> list[Application]:
    return list(
        db.scalars(select(Application).where(Application.evaluation_id == evaluation_id)).all()
    )
