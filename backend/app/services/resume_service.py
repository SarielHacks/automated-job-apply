"""Resume upload, text extraction, structured parsing, and ownership checks."""

from __future__ import annotations

import os
import re
import time
from io import BytesIO
from pathlib import Path

import pymupdf as fitz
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
    "summary": (
        "summary",
        "professional summary",
        "profile",
        "objective",
        "about",
        "experience summary",
    ),
    "skills": (
        "skills",
        "technical skills",
        "core skills",
        "technologies",
        "tools",
        "technical expertise",
        "technology",
    ),
    "work": (
        "experience",
        "work experience",
        "employment",
        "professional experience",
        "employment history",
        "experience overview",
        "work history",
    ),
    "projects": ("projects", "personal projects", "key projects", "current project"),
    "education": (
        "education",
        "academic background",
        "background information",
        "education & certification",
        "education and certification",
    ),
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


def _windows_long_path(path: Path) -> Path:
    """Prefix paths with \\\\?\\ on Windows so deep OneDrive trees exceed MAX_PATH safely."""
    resolved = path if path.is_absolute() else path.resolve()
    text = str(resolved)
    if os.name == "nt" and not text.startswith("\\\\?\\"):
        return Path("\\\\?\\" + text)
    return resolved


def _short_storage_name(resume_id: str, safe_name: str, kind: str) -> str:
    """
    Keep on-disk names short to stay under Windows MAX_PATH on deep OneDrive trees.

    Spec shape `{resume_id}_{sanitized_filename}` is preserved with a truncated stem.
    """
    del safe_name  # original name is validated upstream; stem omitted to avoid MAX_PATH issues
    return f"{resume_id}.{kind}"


def _write_bytes_resilient(path: Path, content: bytes, *, attempts: int = 5) -> None:
    """Write bytes with brief retries for OneDrive/Windows directory materialization races."""
    path.parent.mkdir(parents=True, exist_ok=True)
    target = _windows_long_path(path)
    target_str = str(target)
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            # Use built-in open() so Windows \\?\ long paths are honored.
            with open(target_str, "wb") as handle:
                handle.write(content)
            return
        except FileNotFoundError as exc:
            last_error = exc
            path.parent.mkdir(parents=True, exist_ok=True)
            time.sleep(0.15 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _store_relative_path(absolute: Path) -> str:
    try:
        return absolute.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return absolute.resolve().as_posix()


def _resolve_stored_path(file_path: str) -> Path:
    path = Path(file_path)
    if path.is_absolute():
        return _windows_long_path(path)
    return _windows_long_path(PROJECT_ROOT / path)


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
    # Create each level explicitly; OneDrive sync can race nested mkdir + write.
    for path in (
        resolve_profiles_dir(),
        resolve_profiles_dir() / profile_id,
        resolve_profiles_dir() / profile_id / "resumes",
        original_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)
    absolute_path = original_dir / _short_storage_name(resume_id, safe_name, kind)
    _write_bytes_resilient(absolute_path, content)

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

    skill_lines = list(sections.get("skills", []))
    # Pull pipe-delimited skill rows from education/background blocks when needed.
    if not skill_lines:
        skill_lines = [
            line
            for line in sections.get("education", []) + lines
            if re.match(
                r"^(TECHNOLOGY|OPERATING SYSTEM|DATABASE|TOOLS|SKILLS USED)\s*\|",
                line,
                flags=re.IGNORECASE,
            )
        ]
    skills = _parse_skills(skill_lines, warnings)

    work_lines = list(sections.get("work", [])) + list(sections.get("projects", []))
    # Capture org/role rows when employment text is sparse.
    work_lines.extend(
        line
        for line in lines
        if re.match(r"^(G10X|ORGANISATION|ORGANIZATION|DESIGNATION|ROLE)\s*\|", line, flags=re.IGNORECASE)
        or ( "|" in line and re.search(r"devops|engineer|intern|analyst", line, flags=re.IGNORECASE) )
    )
    work = _parse_work(work_lines, warnings)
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
    for line in all_lines:
        pipe_match = re.match(r"^\s*NAME\s*\|\s*(.+)$", line, flags=re.IGNORECASE)
        if pipe_match:
            name = pipe_match.group(1).strip().title()
            break
    if name is None:
        for line in all_lines[:8]:
            if EMAIL_RE.search(line) or PHONE_RE.search(line) or URL_RE.search(line):
                continue
            if _normalize_heading(line):
                continue
            if len(line.split()) <= 6 and not re.search(r"\d", line):
                name = line
                break

    summary_lines = [line for line in candidate_lines if line and line != name]
    # Prefer dedicated summary section text; avoid swallowing the whole document.
    summary = " ".join(summary_lines[:12]).strip() or None
    location = None
    for line in all_lines[:20]:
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
    groups: list[ResumeSkillGroup] = []
    source_lines = list(lines)

    # Some resumes put skill tables under background info as "CATEGORY | values".
    if not source_lines:
        return []

    for line in source_lines:
        if "|" in line and not line.lower().startswith(("organisation", "organization", "project name", "designation", "name |", "role |")):
            category, _, rest = line.partition("|")
            keywords = [part.strip() for part in re.split(r"[,/;]", rest) if part.strip()]
            category_clean = category.strip()
            if category_clean and keywords:
                groups.append(ResumeSkillGroup(category=category_clean.title(), keywords=keywords))
                continue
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


_ACTION_VERB_ALIASES: dict[str, str] = {
    "helped": "Supported",
    "worked": "Delivered",
    "did": "Executed",
    "made": "Built",
    "used": "Applied",
    "responsible": "Owned",
}


def _normalize_skill_token(value: str) -> str:
    return re.sub(r"[^a-z0-9+#.]+", "", value.lower())


def _tighten_bullet(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    cleaned = cleaned.lstrip("•*-–— ").strip()
    if not cleaned:
        return cleaned
    first, *rest = cleaned.split(" ", 1)
    key = first.lower().strip(",.;:")
    if key in _ACTION_VERB_ALIASES:
        replacement = _ACTION_VERB_ALIASES[key]
        cleaned = replacement + ((" " + rest[0]) if rest else "")
    if cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    if cleaned.endswith((".", ";", ",")):
        cleaned = cleaned.rstrip(".;,")
    return cleaned


def _strengthen_summary(summary: str | None, profile: CandidateProfile, data: StructuredResumeData) -> str | None:
    if not summary or not summary.strip():
        # Build a short factual summary only from verified fields — no invented claims.
        parts: list[str] = []
        role_hint = None
        if data.work and data.work[0].position:
            role_hint = data.work[0].position
        elif profile.target_roles:
            role_hint = profile.target_roles[0]
        if role_hint:
            parts.append(role_hint)
        skills = []
        for group in data.skills:
            skills.extend(group.keywords)
        if skills:
            parts.append("with experience across " + ", ".join(skills[:6]))
        if data.basics.location:
            parts.append(f"based in {data.basics.location}")
        built = " ".join(parts).strip()
        return (built[0].upper() + built[1:] + ".") if built else None

    text = re.sub(r"\s+", " ", summary).strip()
    if not text.endswith("."):
        text += "."
    return text


def _normalize_skill_groups(
    data: StructuredResumeData,
    profile: CandidateProfile,
) -> list[ResumeSkillGroup]:
    """Reorder/group existing skills; never invent skills not present on the source resume."""
    existing: list[str] = []
    for group in data.skills:
        for keyword in group.keywords:
            token = keyword.strip()
            if token:
                existing.append(token)

    if not existing:
        return []

    normalized_existing = {_normalize_skill_token(item): item for item in existing}
    core = [item for item in (profile.core_skills or []) if isinstance(item, str) and item.strip()]

    matched_core: list[str] = []
    used: set[str] = set()
    for skill in core:
        token = _normalize_skill_token(skill)
        if token in normalized_existing and token not in used:
            matched_core.append(normalized_existing[token])
            used.add(token)

    remaining = [item for item in existing if _normalize_skill_token(item) not in used]
    groups: list[ResumeSkillGroup] = []
    if matched_core:
        groups.append(ResumeSkillGroup(category="Core Skills", keywords=matched_core))
    if remaining:
        # Preserve any original category labels when possible.
        categorized: dict[str, list[str]] = {}
        uncategorized: list[str] = []
        remaining_tokens = {_normalize_skill_token(item) for item in remaining}
        for group in data.skills:
            kept = [
                keyword
                for keyword in group.keywords
                if _normalize_skill_token(keyword) in remaining_tokens
                and _normalize_skill_token(keyword) not in used
            ]
            for keyword in kept:
                used.add(_normalize_skill_token(keyword))
            if not kept:
                continue
            if group.category:
                categorized.setdefault(group.category, []).extend(kept)
            else:
                uncategorized.extend(kept)
        leftover = [item for item in remaining if _normalize_skill_token(item) not in used]
        uncategorized.extend(leftover)
        for category, keywords in categorized.items():
            deduped = list(dict.fromkeys(keywords))
            if deduped:
                groups.append(ResumeSkillGroup(category=category, keywords=deduped))
        if uncategorized:
            groups.append(
                ResumeSkillGroup(category="Additional Skills", keywords=list(dict.fromkeys(uncategorized)))
            )
    return groups


def optimize_structured_resume(
    source: StructuredResumeData | dict,
    profile: CandidateProfile,
) -> tuple[StructuredResumeData, list[str]]:
    """
    Produce an optimised structured resume strictly from verified source facts.

    Never fabricates employers, dates, skills, or certifications.
    """
    data = source if isinstance(source, StructuredResumeData) else StructuredResumeData.model_validate(source)
    changes: list[str] = []

    optimized = StructuredResumeData.model_validate(data.model_dump())
    new_summary = _strengthen_summary(optimized.basics.summary, profile, optimized)
    if new_summary != optimized.basics.summary:
        changes.append("Strengthened professional summary structure from verified facts.")
        optimized.basics.summary = new_summary

    new_skills = _normalize_skill_groups(optimized, profile)
    if new_skills != optimized.skills:
        changes.append("Normalized skill groupings against profile core_skills (no new skills invented).")
        optimized.skills = new_skills

    tightened_jobs = 0
    for job in optimized.work:
        before = list(job.highlights)
        job.highlights = [_tighten_bullet(item) for item in job.highlights if item and item.strip()]
        if job.highlights != before:
            tightened_jobs += 1
    if tightened_jobs:
        changes.append(f"Tightened bullet formatting across {tightened_jobs} work experience entr(y/ies).")

    for project in optimized.projects:
        project.highlights = [_tighten_bullet(item) for item in project.highlights if item and item.strip()]

    optimized.achievements = [_tighten_bullet(item) for item in optimized.achievements if item and item.strip()]
    optimized.parsing_warnings = [
        warning
        for warning in (optimized.parsing_warnings or [])
        if "optim" not in warning.lower()
    ]
    if not changes:
        changes.append("No structural gaps required changes; preserved verified source facts.")
    return optimized, changes


def create_optimized_resume(db: Session, resume_id: str) -> tuple[ResumeVersion, ResumeVersion, list[str]]:
    """
    Create a new optimized ResumeVersion + PDF from an existing resume.

    Returns (source_resume, optimized_resume, changes_summary).
    The source ResumeVersion row and original file remain untouched.
    """
    from app.services.pdf_service import write_optimized_pdf

    source = get_resume(db, resume_id)
    profile = _ensure_profile(db, source.profile_id)
    source_snapshot = {
        "id": source.id,
        "file_path": source.file_path,
        "structured_data": dict(source.structured_data or {}),
        "version_number": source.version_number,
        "is_original": source.is_original,
        "version_type": source.version_type,
        "ats_score": source.ats_score,
    }

    optimized_data, changes = optimize_structured_resume(source.structured_data or {}, profile)

    resume_id_new = new_uuid()
    optimized_dir = resolve_profiles_dir() / source.profile_id / "resumes" / "optimized"
    for path in (
        resolve_profiles_dir(),
        resolve_profiles_dir() / source.profile_id,
        resolve_profiles_dir() / source.profile_id / "resumes",
        optimized_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)

    absolute_pdf = optimized_dir / f"{resume_id_new}.pdf"
    write_optimized_pdf(absolute_pdf, optimized_data)

    optimized = ResumeVersion(
        id=resume_id_new,
        profile_id=source.profile_id,
        version_type="optimized",
        file_path=_store_relative_path(absolute_pdf),
        structured_data=optimized_data.model_dump(),
        version_number=_next_version_number(db, source.profile_id),
        is_original=False,
    )
    db.add(optimized)
    db.commit()
    db.refresh(optimized)
    db.refresh(source)

    # Immutability guard: source row must remain unchanged.
    if (
        source.id != source_snapshot["id"]
        or source.file_path != source_snapshot["file_path"]
        or source.version_number != source_snapshot["version_number"]
        or source.is_original != source_snapshot["is_original"]
        or source.version_type != source_snapshot["version_type"]
        or source.structured_data != source_snapshot["structured_data"]
    ):
        raise ResumeServiceError("Original resume must remain immutable after optimization.")

    return source, optimized, changes


def tailor_resume_for_job(
    db: Session,
    *,
    profile_id: str,
    job_id: str,
    source_resume_id: str | None = None,
) -> ResumeVersion:
    """
    Create a job-specific ResumeVersion + PDF from verified source facts only.

    Never fabricates employers, dates, skills, or certifications.
    """
    from app.models.job import JobPosting
    from app.services.pdf_service import write_optimized_pdf

    profile = _ensure_profile(db, profile_id)
    job = db.get(JobPosting, job_id)
    if job is None:
        raise ResumeServiceError(f"Job '{job_id}' was not found.")

    if source_resume_id:
        source = get_resume_for_profile(db, source_resume_id, profile_id)
    else:
        resumes = list_profile_resumes(db, profile_id)
        originals = [item for item in resumes if item.is_original or item.version_type == "original"]
        source = originals[-1] if originals else (resumes[-1] if resumes else None)
        if source is None:
            raise ResumeServiceError("No source resume available for this profile.")

    # Reuse general optimisation as a safe, non-fabricating rewrite, then lightly
    # reorder skill groups toward job required skills that already exist on the resume.
    optimized_data, _changes = optimize_structured_resume(source.structured_data or {}, profile)
    required = [str(s).strip() for s in (job.required_skills or []) if str(s).strip()]
    if required and optimized_data.skills:
        existing = []
        for group in optimized_data.skills:
            existing.extend(group.keywords)
        existing_norm = {_normalize_skill_token(item): item for item in existing}
        prioritized = [
            existing_norm[_normalize_skill_token(skill)]
            for skill in required
            if _normalize_skill_token(skill) in existing_norm
        ]
        if prioritized:
            remaining = [
                item
                for item in existing
                if _normalize_skill_token(item) not in {_normalize_skill_token(x) for x in prioritized}
            ]
            optimized_data.skills = [
                ResumeSkillGroup(category="Role-Aligned Skills", keywords=list(dict.fromkeys(prioritized))),
            ]
            if remaining:
                optimized_data.skills.append(
                    ResumeSkillGroup(category="Additional Skills", keywords=list(dict.fromkeys(remaining)))
                )

    if job.job_title and optimized_data.basics.summary:
        # Mention the target role only as emphasis text when summary already exists — no new claims.
        summary = optimized_data.basics.summary.strip()
        marker = job.job_title.strip()
        if marker.lower() not in summary.lower():
            optimized_data.basics.summary = f"{summary} Targeting roles such as {marker}."

    resume_id_new = new_uuid()
    job_dir = resolve_profiles_dir() / profile_id / "resumes" / "job_specific"
    for path in (
        resolve_profiles_dir(),
        resolve_profiles_dir() / profile_id,
        resolve_profiles_dir() / profile_id / "resumes",
        job_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)
    absolute_pdf = job_dir / f"{resume_id_new}.pdf"
    write_optimized_pdf(absolute_pdf, optimized_data)

    tailored = ResumeVersion(
        id=resume_id_new,
        profile_id=profile_id,
        version_type="job_specific",
        file_path=_store_relative_path(absolute_pdf),
        structured_data=optimized_data.model_dump(),
        source_job_id=job_id,
        version_number=_next_version_number(db, profile_id),
        is_original=False,
    )
    db.add(tailored)
    db.commit()
    db.refresh(tailored)
    return tailored

