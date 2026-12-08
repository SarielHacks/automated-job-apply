"""Explainable, deterministic ATS compatibility scoring."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.models.profile import CandidateProfile
from app.models.resume import ResumeVersion
from app.schemas.ats import AtsCategoryBreakdown, AtsScoreResult
from app.schemas.resume import ResumeRead, StructuredResumeData
from app.services.resume_service import ResumeNotFoundError, get_resume

ATS_DISCLAIMER = (
    "ATS scores are diagnostic estimates based on transparent local heuristics. "
    "They are not guarantees of compatibility with any third-party applicant tracking system."
)

TARGET_SCORE = 80.0

# Transparent weights summing to 100 (Section 10.3 categories).
CATEGORY_WEIGHTS: dict[str, float] = {
    "Resume Structure & Section Headings": 15.0,
    "Keyword Relevance": 20.0,
    "Skills Coverage & Organization": 15.0,
    "Work Experience Impact & Quantification": 20.0,
    "Education Completeness": 10.0,
    "Certifications Presence": 5.0,
    "Contact & Summary Completeness": 10.0,
    "Readability & ATS Formatting Hygiene": 5.0,
}

EXPECTED_SECTIONS = ("basics", "skills", "work", "education")
ACTION_VERBS = {
    "achieved",
    "built",
    "created",
    "delivered",
    "designed",
    "developed",
    "automated",
    "implemented",
    "improved",
    "increased",
    "led",
    "managed",
    "optimized",
    "reduced",
    "secured",
    "streamlined",
    "orchestrated",
    "deployed",
    "configured",
    "migrated",
    "monitored",
    "analyzed",
    "collaborated",
}
METRIC_RE = re.compile(
    r"(\d+\s*%|\$\s*\d|\d+\s*x\b|\b\d{1,3}(?:,\d{3})+\b|\b\d+\+?\b)",
    re.IGNORECASE,
)
DATE_TOKEN_RE = re.compile(
    r"(present|current|20\d{2}|19\d{2}|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)",
    re.IGNORECASE,
)


def _as_structured(raw: dict[str, Any] | StructuredResumeData) -> StructuredResumeData:
    if isinstance(raw, StructuredResumeData):
        return raw
    return StructuredResumeData.model_validate(raw)


def _normalize_token(value: str) -> str:
    return re.sub(r"[^a-z0-9+#.]+", "", value.lower())


def _resume_skill_keywords(data: StructuredResumeData) -> list[str]:
    keywords: list[str] = []
    for group in data.skills:
        keywords.extend(group.keywords)
    return keywords


def _flatten_resume_text(data: StructuredResumeData) -> str:
    chunks: list[str] = []
    basics = data.basics
    for value in (basics.name, basics.email, basics.phone, basics.location, basics.summary):
        if value:
            chunks.append(value)
    chunks.extend(basics.links)
    for group in data.skills:
        if group.category:
            chunks.append(group.category)
        chunks.extend(group.keywords)
    for job in data.work:
        for value in (job.company, job.position, job.start_date, job.end_date):
            if value:
                chunks.append(value)
        chunks.extend(job.highlights)
    for project in data.projects:
        for value in (project.name, project.description):
            if value:
                chunks.append(value)
        chunks.extend(project.technologies)
        chunks.extend(project.highlights)
    for edu in data.education:
        for value in (edu.institution, edu.degree, edu.field_of_study, edu.start_date, edu.end_date):
            if value:
                chunks.append(value)
    for cert in data.certifications:
        for value in (cert.name, cert.issuer, cert.date):
            if value:
                chunks.append(value)
    chunks.extend(data.achievements)
    return " ".join(chunks).lower()


def _score_structure(data: StructuredResumeData) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Resume Structure & Section Headings"]
    present = 0
    findings: list[str] = []
    recommendations: list[str] = []

    checks = {
        "Contact/Basics": bool(data.basics.name or data.basics.email),
        "Skills": bool(data.skills),
        "Work Experience": bool(data.work),
        "Education": bool(data.education),
    }
    for label, ok in checks.items():
        if ok:
            present += 1
            findings.append(f"{label} section is present.")
        else:
            recommendations.append(f"Add a clear {label} section with a conventional heading.")

    bonus = 0.0
    if data.projects:
        bonus += 0.5
        findings.append("Projects section is present.")
    if data.certifications:
        bonus += 0.5
        findings.append("Certifications section is present.")
    if data.basics.summary:
        bonus += 0.5
        findings.append("Summary/profile section is present.")

    ratio = present / len(checks)
    score = min(max_score, round(max_score * ratio + bonus, 2))
    if score < max_score and not recommendations:
        recommendations.append("Use standard single-column headings ATS parsers recognize.")
    return AtsCategoryBreakdown(
        category="Resume Structure & Section Headings",
        score=score,
        max_score=max_score,
        findings=findings,
        recommendations=recommendations,
    )


def _score_keywords(data: StructuredResumeData, profile: CandidateProfile) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Keyword Relevance"]
    targets = [item for item in (profile.target_roles or []) if isinstance(item, str) and item.strip()]
    skills = [item for item in (profile.core_skills or []) if isinstance(item, str) and item.strip()]
    corpus = _flatten_resume_text(data)
    findings: list[str] = []
    recommendations: list[str] = []

    if not targets and not skills:
        findings.append("Profile has no target_roles/core_skills configured; keyword score is neutral.")
        return AtsCategoryBreakdown(
            category="Keyword Relevance",
            score=round(max_score * 0.5, 2),
            max_score=max_score,
            findings=findings,
            recommendations=["Add target roles and core skills on the candidate profile for stronger keyword checks."],
        )

    role_hits = 0
    for role in targets:
        if _normalize_token(role) and _normalize_token(role) in _normalize_token(corpus):
            role_hits += 1
            findings.append(f"Target role keyword matched: {role}")
        elif role.lower() in corpus:
            role_hits += 1
            findings.append(f"Target role keyword matched: {role}")
        else:
            recommendations.append(f"Reflect target role language for '{role}' where accurate.")

    skill_hits = 0
    resume_skills = {_normalize_token(item) for item in _resume_skill_keywords(data)}
    for skill in skills:
        token = _normalize_token(skill)
        if token and (token in resume_skills or skill.lower() in corpus):
            skill_hits += 1
            findings.append(f"Core skill keyword matched: {skill}")
        else:
            recommendations.append(f"Include verified core skill '{skill}' if the candidate truly has it.")

    role_ratio = (role_hits / len(targets)) if targets else 1.0
    skill_ratio = (skill_hits / len(skills)) if skills else 1.0
    blended = (0.4 * role_ratio) + (0.6 * skill_ratio)
    score = round(max_score * blended, 2)
    return AtsCategoryBreakdown(
        category="Keyword Relevance",
        score=score,
        max_score=max_score,
        findings=findings or ["No keyword matches were found against the profile preferences."],
        recommendations=recommendations,
    )


def _score_skills(data: StructuredResumeData, profile: CandidateProfile) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Skills Coverage & Organization"]
    findings: list[str] = []
    recommendations: list[str] = []
    keywords = _resume_skill_keywords(data)
    grouped = sum(1 for group in data.skills if group.category and group.keywords)
    score = 0.0

    if keywords:
        score += max_score * 0.45
        findings.append(f"Detected {len(keywords)} skill keywords.")
    else:
        recommendations.append("Add an organized skills section with concrete technologies.")

    if grouped:
        score += max_score * 0.35
        findings.append(f"{grouped} skill group(s) use categories.")
    elif keywords:
        recommendations.append("Group skills into clear categories (Cloud, Languages, Tools, etc.).")

    core = [item for item in (profile.core_skills or []) if isinstance(item, str) and item.strip()]
    if core:
        normalized = {_normalize_token(item) for item in keywords}
        covered = sum(1 for skill in core if _normalize_token(skill) in normalized)
        coverage = covered / len(core)
        score += max_score * 0.2 * coverage
        findings.append(f"Profile core-skill coverage: {covered}/{len(core)}.")
        if coverage < 1:
            recommendations.append("Align skill groupings with the profile's verified core_skills list.")
    else:
        score += max_score * 0.1
        findings.append("No profile core_skills available for coverage comparison.")

    return AtsCategoryBreakdown(
        category="Skills Coverage & Organization",
        score=round(min(max_score, score), 2),
        max_score=max_score,
        findings=findings,
        recommendations=recommendations,
    )


def _score_work(data: StructuredResumeData) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Work Experience Impact & Quantification"]
    findings: list[str] = []
    recommendations: list[str] = []
    if not data.work:
        return AtsCategoryBreakdown(
            category="Work Experience Impact & Quantification",
            score=0.0,
            max_score=max_score,
            findings=["No work experience entries found."],
            recommendations=["Add work history with role titles, employers, dates, and impact bullets."],
        )

    total_bullets = 0
    verb_hits = 0
    metric_hits = 0
    dated_roles = 0
    for job in data.work:
        if job.start_date or job.end_date:
            dated_roles += 1
        for highlight in job.highlights:
            total_bullets += 1
            first = highlight.strip().split(" ", 1)[0].lower().strip(",.;:")
            if first in ACTION_VERBS:
                verb_hits += 1
            if METRIC_RE.search(highlight):
                metric_hits += 1

    score = max_score * 0.25  # presence
    findings.append(f"{len(data.work)} work experience entr(y/ies) present.")

    if dated_roles:
        score += max_score * 0.2 * (dated_roles / len(data.work))
        findings.append(f"{dated_roles}/{len(data.work)} roles include date information.")
    else:
        recommendations.append("Add consistent start/end dates for each role.")

    if total_bullets:
        verb_ratio = verb_hits / total_bullets
        metric_ratio = metric_hits / total_bullets
        score += max_score * 0.3 * verb_ratio
        score += max_score * 0.25 * metric_ratio
        findings.append(f"{verb_hits}/{total_bullets} bullets start with strong action verbs.")
        findings.append(f"{metric_hits}/{total_bullets} bullets include measurable outcomes.")
        if verb_ratio < 0.6:
            recommendations.append("Start more bullets with concrete action verbs.")
        if metric_ratio < 0.3:
            recommendations.append("Quantify outcomes with metrics where truthful (%, time saved, scale).")
    else:
        recommendations.append("Add achievement-oriented bullets under each role.")

    return AtsCategoryBreakdown(
        category="Work Experience Impact & Quantification",
        score=round(min(max_score, score), 2),
        max_score=max_score,
        findings=findings,
        recommendations=recommendations,
    )


def _score_education(data: StructuredResumeData) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Education Completeness"]
    if not data.education:
        return AtsCategoryBreakdown(
            category="Education Completeness",
            score=0.0,
            max_score=max_score,
            findings=["No education entries found."],
            recommendations=["Add institution, degree/field, and graduation timeframe."],
        )

    findings: list[str] = []
    recommendations: list[str] = []
    completeness_scores: list[float] = []
    for edu in data.education:
        fields = [edu.institution, edu.degree, edu.field_of_study, edu.start_date or edu.end_date]
        filled = sum(1 for item in fields if item)
        completeness_scores.append(filled / 4)
        findings.append(
            f"Education entry completeness {filled}/4"
            + (f" ({edu.institution})" if edu.institution else "")
            + "."
        )
        if not edu.institution:
            recommendations.append("Include the institution name.")
        if not edu.degree and not edu.field_of_study:
            recommendations.append("Include degree and/or field of study.")
        if not (edu.start_date or edu.end_date):
            recommendations.append("Include education dates when known.")

    score = round(max_score * (sum(completeness_scores) / len(completeness_scores)), 2)
    return AtsCategoryBreakdown(
        category="Education Completeness",
        score=score,
        max_score=max_score,
        findings=findings,
        recommendations=recommendations,
    )


def _score_certifications(data: StructuredResumeData) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Certifications Presence"]
    if not data.certifications:
        return AtsCategoryBreakdown(
            category="Certifications Presence",
            score=round(max_score * 0.2, 2),
            max_score=max_score,
            findings=["No certifications listed (partial credit; not required for every role)."],
            recommendations=["Add relevant certifications with issuer and year when available."],
        )

    findings = [f"{len(data.certifications)} certification(s) listed."]
    recommendations: list[str] = []
    named = sum(1 for cert in data.certifications if cert.name)
    detailed = sum(1 for cert in data.certifications if cert.name and (cert.issuer or cert.date))
    score = max_score * 0.5
    score += max_score * 0.3 * (named / len(data.certifications))
    score += max_score * 0.2 * (detailed / len(data.certifications))
    if detailed < len(data.certifications):
        recommendations.append("Include issuer and date for each certification.")
    return AtsCategoryBreakdown(
        category="Certifications Presence",
        score=round(min(max_score, score), 2),
        max_score=max_score,
        findings=findings,
        recommendations=recommendations,
    )


def _score_contact_summary(data: StructuredResumeData) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Contact & Summary Completeness"]
    findings: list[str] = []
    recommendations: list[str] = []
    checks = {
        "Name": data.basics.name,
        "Email": data.basics.email,
        "Phone": data.basics.phone,
        "Location": data.basics.location,
        "Summary": data.basics.summary,
    }
    filled = 0
    for label, value in checks.items():
        if value:
            filled += 1
            findings.append(f"{label} is present.")
        else:
            recommendations.append(f"Add {label.lower()} to the contact/summary block.")
    if data.basics.links:
        filled += 0.5
        findings.append(f"{len(data.basics.links)} professional link(s) present.")
    score = round(min(max_score, max_score * (filled / 5.5)), 2)
    return AtsCategoryBreakdown(
        category="Contact & Summary Completeness",
        score=score,
        max_score=max_score,
        findings=findings,
        recommendations=recommendations,
    )


def _score_readability(data: StructuredResumeData) -> AtsCategoryBreakdown:
    max_score = CATEGORY_WEIGHTS["Readability & ATS Formatting Hygiene"]
    findings: list[str] = []
    recommendations: list[str] = []
    score = max_score * 0.4
    findings.append("Structured JSON uses a single logical document model (ATS-friendly).")

    warnings = data.parsing_warnings or []
    if not warnings:
        score += max_score * 0.3
        findings.append("No parsing warnings recorded.")
    else:
        findings.append(f"{len(warnings)} parsing warning(s) may indicate formatting noise.")
        recommendations.append("Resolve parsing warnings and prefer clean single-column source formatting.")

    long_bullets = 0
    total_bullets = 0
    for job in data.work:
        for highlight in job.highlights:
            total_bullets += 1
            if len(highlight) > 220:
                long_bullets += 1
    if total_bullets and long_bullets / total_bullets <= 0.2:
        score += max_score * 0.2
        findings.append("Most experience bullets are concise.")
    elif total_bullets:
        recommendations.append("Tighten overly long bullets for ATS and human scanners.")
    else:
        score += max_score * 0.05

    weird_chars = 0
    corpus = _flatten_resume_text(data)
    for ch in corpus:
        if ord(ch) > 127 and ch not in "–—•·":
            weird_chars += 1
    if weird_chars < 20:
        score += max_score * 0.1
        findings.append("Character set looks ATS-safe.")
    else:
        recommendations.append("Replace unusual symbols/graphics-like characters with plain text.")

    return AtsCategoryBreakdown(
        category="Readability & ATS Formatting Hygiene",
        score=round(min(max_score, score), 2),
        max_score=max_score,
        findings=findings,
        recommendations=recommendations,
    )


def score_structured_resume(
    data: StructuredResumeData | dict[str, Any],
    profile: CandidateProfile,
) -> tuple[float, list[AtsCategoryBreakdown]]:
    structured = _as_structured(data)
    categories = [
        _score_structure(structured),
        _score_keywords(structured, profile),
        _score_skills(structured, profile),
        _score_work(structured),
        _score_education(structured),
        _score_certifications(structured),
        _score_contact_summary(structured),
        _score_readability(structured),
    ]
    total = round(sum(item.score for item in categories), 2)
    total = max(0.0, min(100.0, total))
    return total, categories


def score_resume(db: Session, resume_id: str) -> AtsScoreResult:
    resume = get_resume(db, resume_id)
    profile = db.get(CandidateProfile, resume.profile_id)
    if profile is None:
        raise ResumeNotFoundError(f"Owning profile for resume '{resume_id}' was not found.")

    total, categories = score_structured_resume(resume.structured_data or {}, profile)
    resume.ats_score = total
    db.commit()
    db.refresh(resume)

    return AtsScoreResult(
        resume_id=resume.id,
        profile_id=resume.profile_id,
        ats_score=total,
        target_score=TARGET_SCORE,
        meets_target=total >= TARGET_SCORE,
        categories=categories,
        disclaimer=ATS_DISCLAIMER,
        resume=ResumeRead.model_validate(resume),
    )
