"""Manual job import + Gemini extraction/review routes (Milestone 1E)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.job import JobImportConfirmRequest
from app.schemas.job_import import (
    JobImportCreate,
    JobImportRead,
    JobImportReviewUpdate,
    JobImportTextAttach,
    JobImportUrlAttach,
)
from app.services import import_service
from app.services.import_service import ImportNotFoundError, ImportServiceError
from app.services.job_service import JobNotFoundError

router = APIRouter(prefix="/imports", tags=["imports"])


def _http_for_service(exc: Exception) -> HTTPException:
    if isinstance(exc, ImportNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ImportServiceError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unexpected import error")


@router.post("", response_model=JobImportRead, status_code=status.HTTP_201_CREATED)
def create_job_import(payload: JobImportCreate, db: Session = Depends(get_db)) -> JobImportRead:
    try:
        job_import = import_service.create_import(db, payload.source_type)
    except ImportServiceError as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.get("", response_model=list[JobImportRead])
def list_job_imports(db: Session = Depends(get_db)) -> list[JobImportRead]:
    return [import_service.to_import_read(item) for item in import_service.list_imports(db)]


@router.get("/{import_id}", response_model=JobImportRead)
def get_job_import(import_id: str, db: Session = Depends(get_db)) -> JobImportRead:
    try:
        job_import = import_service.get_import(db, import_id)
    except ImportNotFoundError as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.post("/{import_id}/files", response_model=JobImportRead)
async def upload_import_files(
    import_id: str,
    files: list[UploadFile] = File(...),
    source_hint: str | None = Form(default=None),
    db: Session = Depends(get_db),
) -> JobImportRead:
    if not files:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="At least one image is required.")

    payloads: list[tuple[str | None, bytes, str | None]] = []
    for upload in files:
        content = await upload.read()
        payloads.append((upload.filename, content, source_hint))

    try:
        job_import = import_service.attach_images(db, import_id, payloads)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.post("/{import_id}/text", response_model=JobImportRead)
def attach_import_text(
    import_id: str,
    payload: JobImportTextAttach,
    db: Session = Depends(get_db),
) -> JobImportRead:
    try:
        job_import = import_service.attach_text(db, import_id, payload.text)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.post("/{import_id}/url", response_model=JobImportRead)
def attach_import_url(
    import_id: str,
    payload: JobImportUrlAttach,
    db: Session = Depends(get_db),
) -> JobImportRead:
    try:
        job_import = import_service.attach_url(db, import_id, payload.url)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.post("/{import_id}/extract", response_model=JobImportRead)
def extract_import_images(import_id: str, db: Session = Depends(get_db)) -> JobImportRead:
    try:
        job_import = import_service.extract_images(db, import_id)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.post("/{import_id}/extract-text", response_model=JobImportRead)
def extract_import_text(import_id: str, db: Session = Depends(get_db)) -> JobImportRead:
    try:
        job_import = import_service.extract_text(db, import_id)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.post("/{import_id}/extract-url", response_model=JobImportRead)
def extract_import_url(import_id: str, db: Session = Depends(get_db)) -> JobImportRead:
    try:
        job_import = import_service.extract_url(db, import_id)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.patch("/{import_id}/review", response_model=JobImportRead)
def review_import(
    import_id: str,
    payload: JobImportReviewUpdate,
    db: Session = Depends(get_db),
) -> JobImportRead:
    try:
        job_import = import_service.save_review(db, import_id, payload)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)


@router.post("/{import_id}/confirm")
def confirm_job_import(
    import_id: str,
    payload: JobImportConfirmRequest,
    db: Session = Depends(get_db),
) -> dict:
    try:
        return import_service.confirm_import(
            db,
            import_id,
            force_create_new=payload.force_create_new,
            use_existing_job_id=payload.use_existing_job_id,
            profile_id=payload.profile_id,
        )
    except ImportNotFoundError as exc:
        raise _http_for_service(exc) from exc
    except JobNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ImportServiceError as exc:
        raise _http_for_service(exc) from exc


@router.delete("/{import_id}", response_model=JobImportRead)
def abandon_job_import(import_id: str, db: Session = Depends(get_db)) -> JobImportRead:
    try:
        job_import = import_service.abandon_import(db, import_id)
    except (ImportNotFoundError, ImportServiceError) as exc:
        raise _http_for_service(exc) from exc
    return import_service.to_import_read(job_import)
