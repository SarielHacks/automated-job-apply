"""Resume upload, text extraction, structured parsing, and ownership checks."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path

import fitz
from docx import Document
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, resolve_profiles_dir
from app.models.base import new_uuid
from app.models.profile import CandidateProfile
from app.models.resume import ResumeVersion
from app.schemas.resume import (
    ResumeBasics,
    ResumeCertification,
    ResumeEducation,
    ResumeProject,
    ResumeSkillGroup,
    ResumeWorkExperience,
    StructuredResumeData,
)
from app.utils.file_validation import FileValidationError, validate_resume_upload

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
URL_RE = re.compile(r"https?://[^\s)]+|www\.[^\s)]+", re.IGNORECASE)
DATE_RANGE_RE = re.compile(
    r"(?P<start>(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}|\d{4})"
    r"\s*[-–—to]+\s*"
    r"(?P<end>(?:Present|Current|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}|\d{4}))",
    re.IGNORECASE,
)

SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "summary": ("summary", "professional summary", "profile", "objective", "about"),
    "skills": ("skills", "technical skills", "core skills", "technologies", "tools"),
    "work": ("experience", "work experience", "employment", "professional experience"),
    "projects": ("projects", "personal projects", "key projects"),
    "education": ("education", "academic background"),
    "certifications": ("certifications", "certificates", "licenses"),
    "achievements": ("achievements", "awards", "accomplishments"),
}


class ResumeNotFoundError(LookupError):
    pass


class ProfileNotFoundError(LookupError):
    pass


class ResumeServiceError(ValueError):
    pass


def _empty_structured() -> dict:
    return StructuredResumeData().model_dump()


def _ensure_profile(db: Session, profile_id: str) -> CandidateProfile:
    profile = db.get(CandidateProfile, profile_id)
    if profile is None:
        raise ProfileNotFoundError(f"Profile '{profile_id}' was not found.")
    return profile


def _next_version_number(db: Session, profile_id: str) -> int:
    current = db.scalar(
        select(func.max(ResumeVersion.version_number)).where(ResumeVersion.profile_id == profile_id)
    )
    return int(current or 0) + 1


def _store_relative_path(absolute: Path) -> str:
    try:
        return absolute.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return absolute.resolve().as_posix()


def _resolve_stored_path(file_path: str) -> Path:
    path = Path(file_path)
    if path.is_absolute():
        return path
    return (PROJECT_ROOT / path).resolve()


def upload_original_resume(
    db: Session,
    profile_id: str,
    filename: str | None,
    content: bytes,
    *,
    auto_parse: bool = True,
) -> ResumeVersion:
    _ensure_profile(db, profile_id)
    try:
        kind, safe_name = validate_resume_upload(content, filename)
    except FileValidationError as exc:
        raise ResumeServiceError(str(exc)) from exc

    resume_id = new_uuid()
    original_dir = resolve_profiles_dir() / profile_id / "resumes" / "original"
    original_dir.mkdir(parents=True, exist_ok=True)
    absolute_path = original_dir / f"{resume_id}_{safe_name}"
    absolute_path.write_bytes(content)

    structured = _empty_structured()
    if auto_parse:
        structured = parse_resume_bytes(content, kind).model_dump()

    resume = ResumeVersion(
        id=resume_id,
        profile_id=profile_id,
        version_type="original",
        file_path=_store_relative_path(absolute_path),
        structured_data=structured,
        version_number=_next_version_number(db, profile_id),
        is_original=True,
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)
    return resume


def list_profile_resumes(db: Session, profile_id: str) -> list[ResumeVersion]:
    _ensure_profile(db, profile_id)
    statement = (
        select(ResumeVersion)
        .where(ResumeVersion.profile_id == profile_id)
        .order_by(ResumeVersion.version_number.asc(), ResumeVersion.created_at.asc())
    )
    return list(db.scalars(statement).all())


def get_resume(db: Session, resume_id: str) -> ResumeVersion:
    resume = db.get(ResumeVersion, resume_id)
    if resume is None:
        raise ResumeNotFoundError(f"Resume '{resume_id}' was not found.")
    return resume


def get_resume_for_profile(db: Session, resume_id: str, profile_id: str) -> ResumeVersion:
    resume = get_resume(db, resume_id)
    if resume.profile_id != profile_id:
        raise ResumeNotFoundError(f"Resume '{resume_id}' was not found for this profile.")
    return resume


def extract_text_from_bytes(content: bytes, kind: str) -> str:
    if kind == "pdf":
        return _extract_pdf_text(content)
    if kind == "docx":
        return _extract_docx_text(content)
    raise ResumeServiceError("Unsupported resume type for text extraction.")


def _extract_pdf_text(content: bytes) -> str:
    try:
        with fitz.open(stream=content, filetype="pdf") as document:
            chunks = [page.get_text("text") for page in document]
    except Exception as exc:  # noqa: BLE001 - surface as clean service error
        raise ResumeServiceError("Unable to read PDF content. The file may be corrupted.") from exc
    return "\n".join(chunk.strip() for chunk in chunks if chunk and chunk.strip()).strip()


def _extract_docx_text(content: bytes) -> str:
    try:
        document = Document(BytesIO(content))
    except Exception as exc:  # noqa: BLE001
        raise ResumeServiceError("Unable to read DOCX content. The file may be corrupted.") from exc
    lines: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            lines.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    return "\n".join(lines).strip()


def parse_resume_bytes(content: bytes, kind: str) -> StructuredResumeData:
    text = extract_text_from_bytes(content, kind)
    return parse_resume_text(text)


def parse_resume_text(text: str) -> StructuredResumeData:
    warnings: list[str] = []
    if not text.strip():
        warnings.append("No extractable text was found. The resume may be a scanned image.")
        return StructuredResumeData(parsing_warnings=warnings)

    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    sections = _split_sections(lines)

    basics = _parse_basics(sections.get("_preamble", []) + sections.get("summary", []), lines, warnings)
    skills = _parse_skills(sections.get("skills", []), warnings)
    work = _parse_work(sections.get("work", []), warnings)
    projects = _parse_projects(sections.get("projects", []), warnings)
    education = _parse_education(sections.get("education", []), warnings)
    certifications = _parse_certifications(sections.get("certifications", []), warnings)
    achievements = _parse_achievements(sections.get("achievements", []))

    if not work:
        warnings.append("Work experience section was missing or could not be confidently parsed.")
    if not skills:
        warnings.append("Skills section was missing or could not be confidently parsed.")
    if not education:
        warnings.append("Education section was missing or could not be confidently parsed.")

    return StructuredResumeData(
        basics=basics,
        skills=skills,
        work=work,
        projects=projects,
        education=education,
        certifications=certifications,
        achievements=achievements,
        parsing_warnings=warnings,
    )


def _normalize_heading(line: str) -> str | None:
    compact = re.sub(r"[:\-–—]+$", "", line).strip().lower()
    compact = re.sub(r"\s+", " ", compact)
    for section, aliases in SECTION_ALIASES.items():
        if compact in aliases:
            return section
    return None


def _split_sections(lines: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"_preamble": []}
    current = "_preamble"
    for line in lines:
        heading = _normalize_heading(line)
        if heading is not None:
            current = heading
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return sections


def _parse_basics(candidate_lines: list[str], all_lines: list[str], warnings: list[str]) -> ResumeBasics:
    joined = "\n".join(all_lines)
    emails = EMAIL_RE.findall(joined)
    phones = [match.strip() for match in PHONE_RE.findall(joined)]
    links = [match.rstrip(".,;") for match in URL_RE.findall(joined)]

    name = None
    for line in all_lines[:8]:
        if EMAIL_RE.search(line) or PHONE_RE.search(line) or URL_RE.search(line):
            continue
        if _normalize_heading(line):
            continue
        if len(line.split()) <= 6 and not re.search(r"\d", line):
            name = line
            break

    summary_lines = [line for line in candidate_lines if line and line != name]
    summary = " ".join(summary_lines).strip() or None
    location = None
    for line in all_lines[:12]:
        if any(token in line.lower() for token in ("india", "kochi", "bengaluru", "remote", ", ")):
            if not EMAIL_RE.search(line) and not PHONE_RE.search(line) and line != name:
                location = line
                break

    if name is None:
        warnings.append("Candidate name was not confidently detected.")
    if not emails:
        warnings.append("Email address was not found in the resume text.")

    return ResumeBasics(
        name=name,
        email=emails[0] if emails else None,
        phone=phones[0] if phones else None,
        location=location,
        summary=summary,
        links=list(dict.fromkeys(links)),
    )


def _parse_skills(lines: list[str], warnings: list[str]) -> list[ResumeSkillGroup]:
    if not lines:
        return []
    groups: list[ResumeSkillGroup] = []
    for line in lines:
        if ":" in line:
            category, _, rest = line.partition(":")
            keywords = [part.strip() for part in re.split(r"[,|;/]", rest) if part.strip()]
            if keywords:
                groups.append(ResumeSkillGroup(category=category.strip(), keywords=keywords))
            continue
        keywords = [part.strip() for part in re.split(r"[,|;/]", line) if part.strip()]
        if keywords:
            groups.append(ResumeSkillGroup(category=None, keywords=keywords))
    if not groups:
        warnings.append("Skills were present but could not be split into keywords.")
    return groups


def _parse_work(lines: list[str], warnings: list[str]) -> list[ResumeWorkExperience]:
    return _parse_dated_entries(lines, kind="work", warnings=warnings)  # type: ignore[return-value]


def _parse_projects(lines: list[str], warnings: list[str]) -> list[ResumeProject]:
    if not lines:
        return []
    projects: list[ResumeProject] = []
    current: ResumeProject | None = None
    for line in lines:
        bullet = line.lstrip("•*-–— ").strip()
        is_bullet = line.strip().startswith(("•", "-", "*", "–", "—")) or line != bullet
        if is_bullet and current is not None:
            current.highlights.append(bullet)
            continue
        if current is not None:
            projects.append(current)
        current = ResumeProject(name=bullet, description=None, technologies=[], highlights=[])
    if current is not None:
        projects.append(current)
    if not projects:
        warnings.append("Projects section could not be structured confidently.")
    return projects


def _parse_education(lines: list[str], warnings: list[str]) -> list[ResumeEducation]:
    if not lines:
        return []
    education: list[ResumeEducation] = []
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer
        if not buffer:
            return
        joined = " | ".join(buffer)
        start = end = None
        match = DATE_RANGE_RE.search(joined)
        if match:
            start, end = match.group("start"), match.group("end")
        institution = buffer[0]
        degree = buffer[1] if len(buffer) > 1 else None
        field = None
        if degree and " in " in degree.lower():
            left, _, right = degree.partition(" in ")
            degree, field = left.strip(), right.strip()
        education.append(
            ResumeEducation(
                institution=institution,
                degree=degree,
                field_of_study=field,
                start_date=start,
                end_date=end,
            )
        )
        buffer = []

    for line in lines:
        if DATE_RANGE_RE.search(line) and buffer:
            buffer.append(line)
            flush()
            continue
        if buffer and (
            line.lower().startswith(("b.", "m.", "bachelor", "master", "b.tech", "m.tech"))
            or "university" in line.lower()
            or "college" in line.lower()
        ):
            flush()
        buffer.append(line)
    flush()
    if not education:
        warnings.append("Education entries could not be structured confidently.")
    return education


def _parse_certifications(lines: list[str], warnings: list[str]) -> list[ResumeCertification]:
    certifications: list[ResumeCertification] = []
    for line in lines:
        issuer = None
        date = None
        name = line
        if " - " in line:
            name, _, issuer = line.partition(" - ")
        date_match = re.search(r"(20\d{2}|19\d{2})", line)
        if date_match:
            date = date_match.group(1)
        certifications.append(ResumeCertification(name=name.strip(), issuer=issuer.strip() if issuer else None, date=date))
    return certifications


def _parse_achievements(lines: list[str]) -> list[str]:
    return [line.lstrip("•*-–— ").strip() for line in lines if line.strip()]


def _parse_dated_entries(
    lines: list[str],
    *,
    kind: str,
    warnings: list[str],
) -> list[ResumeWorkExperience]:
    if not lines:
        return []
    entries: list[ResumeWorkExperience] = []
    current: ResumeWorkExperience | None = None

    for line in lines:
        stripped = line.lstrip("•*-–— ").strip()
        is_bullet = line.strip().startswith(("•", "-", "*", "–", "—"))
        date_match = DATE_RANGE_RE.search(line)
        if date_match and not is_bullet:
            if current is not None:
                entries.append(current)
            company = None
            position = stripped
            at_parts = re.split(r"\s+at\s+", stripped, maxsplit=1, flags=re.IGNORECASE)
            if len(at_parts) == 2:
                position, company = at_parts[0].strip(), at_parts[1].strip()
            elif " | " in stripped:
                left, _, right = stripped.partition(" | ")
                position, company = left.strip(), right.strip()
            elif "," in stripped and not date_match.group(0).startswith(stripped.split(",")[0]):
                left, _, right = stripped.partition(",")
                position, company = left.strip(), right.strip()
            # Remove the date fragment from company/position text
            position = DATE_RANGE_RE.sub("", position or "").strip(" |-")
            company = DATE_RANGE_RE.sub("", company or "").strip(" |-") or None
            current = ResumeWorkExperience(
                company=company,
                position=position or None,
                start_date=date_match.group("start"),
                end_date=date_match.group("end"),
                highlights=[],
            )
            continue
        if is_bullet and current is not None:
            current.highlights.append(stripped)
            continue
        if current is None:
            current = ResumeWorkExperience(company=None, position=stripped, highlights=[])
        elif current.company is None and not is_bullet:
            current.company = stripped
        elif not is_bullet:
            current.highlights.append(stripped)
    if current is not None:
        entries.append(current)
    if kind == "work" and not entries:
        warnings.append("Work experience entries could not be structured confidently.")
    return entries


def parse_stored_resume(db: Session, resume_id: str) -> ResumeVersion:
    resume = get_resume(db, resume_id)
    absolute = _resolve_stored_path(resume.file_path)
    if not absolute.exists():
        raise ResumeServiceError("Stored resume file is missing on disk.")
    content = absolute.read_bytes()
    try:
        kind, _ = validate_resume_upload(content, absolute.name)
    except FileValidationError as exc:
        raise ResumeServiceError(str(exc)) from exc
    structured = parse_resume_bytes(content, kind)
    resume.structured_data = structured.model_dump()
    db.commit()
    db.refresh(resume)
    return resume


def update_structured_data(
    db: Session,
    resume_id: str,
    structured: StructuredResumeData,
) -> ResumeVersion:
    resume = get_resume(db, resume_id)
    # Original binary path stays immutable; only structured JSON may change.
    immutable_path = resume.file_path
    resume.structured_data = structured.model_dump()
    resume.file_path = immutable_path
    db.commit()
    db.refresh(resume)
    if resume.file_path != immutable_path:
        raise ResumeServiceError("Original resume file path must remain immutable.")
    return resume


def open_resume_file(db: Session, resume_id: str) -> tuple[ResumeVersion, Path]:
    resume = get_resume(db, resume_id)
    absolute = _resolve_stored_path(resume.file_path)
    if not absolute.exists():
        raise ResumeServiceError("Stored resume file is missing on disk.")
    return resume, absolute
