"""Deterministic combined job priority engine (FR-07 / Milestone 2D).

Weights (must sum to 1.0):
  match_score 45% | competition 25% | freshness 15% | location/work-mode 10% | experience 5%

Applicant counts from portals are treated as approximate estimates (Business Rule 7)
and never solely decide priority.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.connectors.base import infer_work_mode
from app.models.job import JobPosting
from app.models.profile import CandidateProfile

WEIGHT_MATCH = 0.45
WEIGHT_COMPETITION = 0.25
WEIGHT_FRESHNESS = 0.15
WEIGHT_LOCATION = 0.10
WEIGHT_EXPERIENCE = 0.05

TIER_VERY_HIGH = "very_high"
TIER_HIGH = "high"
TIER_MEDIUM = "medium"
TIER_LOWER = "lower"

PRIORITY_TIERS = (TIER_VERY_HIGH, TIER_HIGH, TIER_MEDIUM, TIER_LOWER)


@dataclass(frozen=True)
class PriorityResult:
    priority_score: float
    priority_tier: str
    priority_breakdown: dict[str, Any]


def competition_score(applicant_count: int | None) -> tuple[float, str]:
    if applicant_count is None:
        return 65.0, "unknown_applicant_count_neutral"
    if applicant_count < 50:
        return 100.0, "very_high_competition_advantage"
    if applicant_count <= 100:
        return 80.0, "high_competition_advantage"
    if applicant_count <= 250:
        return 55.0, "medium_competition"
    return 30.0, "lower_competition_crowded"


def freshness_score(
    *,
    posting_date: str | None,
    first_discovered_at: datetime | None,
    now: datetime | None = None,
) -> tuple[float, str, float | None]:
    """Return (score, label, age_days). Unknown date → neutral 60."""
    now = now or datetime.now(timezone.utc)
    posted_at = _parse_posting_datetime(posting_date) or _as_aware(first_discovered_at)
    if posted_at is None:
        return 60.0, "unknown_date_neutral", None

    age_seconds = max(0.0, (now - posted_at).total_seconds())
    age_days = age_seconds / 86400.0
    if age_days <= 1.0:
        return 100.0, "posted_within_24h", round(age_days, 3)
    if age_days <= 3.0:
        return 85.0, "posted_2_to_3_days", round(age_days, 3)
    if age_days <= 7.0:
        return 65.0, "posted_4_to_7_days", round(age_days, 3)
    if age_days <= 14.0:
        return 45.0, "posted_8_to_14_days", round(age_days, 3)
    return 25.0, "posted_over_14_days", round(age_days, 3)


def location_work_mode_score(job: JobPosting, profile: CandidateProfile) -> tuple[float, str]:
    preferences = [str(p).strip().lower() for p in (profile.location_preferences or []) if str(p).strip()]
    if not preferences:
        return 70.0, "no_location_preferences_neutral"

    job_location = (job.location or "").strip().lower()
    job_mode = infer_work_mode(job.location, job.employment_type, job.job_description) or ""
    wants_remote = any(p in {"remote", "wfh", "work from home"} for p in preferences)

    if wants_remote and job_mode == "remote":
        return 100.0, "remote_preference_matched"
    if job_location and any(pref in job_location or job_location in pref for pref in preferences):
        return 100.0, "location_preference_exact_match"
    if job_mode and any(pref == job_mode for pref in preferences):
        return 85.0, "work_mode_preference_matched"
    if job_location and any(_token_overlap(pref, job_location) for pref in preferences):
        return 70.0, "location_preference_partial_match"
    return 35.0, "location_work_mode_mismatch"


def experience_fit_score(job: JobPosting, profile: CandidateProfile) -> tuple[float, float, str]:
    """Return (score, fit_0_100_used_elsewhere, label)."""
    required = _parse_experience_years(job.experience_required)
    pmin = profile.experience_min
    pmax = profile.experience_max

    if required is None or (pmin is None and pmax is None):
        return 70.0, 70.0, "experience_unknown_neutral"

    lo, hi = required
    cand_lo = pmin if pmin is not None else (pmax if pmax is not None else lo)
    cand_hi = pmax if pmax is not None else (pmin if pmin is not None else hi)

    # Overlap between candidate range and required range.
    overlap_lo = max(lo, float(cand_lo))
    overlap_hi = min(hi, float(cand_hi))
    if overlap_lo <= overlap_hi:
        span = max(hi - lo, 1.0)
        overlap = overlap_hi - overlap_lo
        fit = round(min(100.0, 70.0 + (overlap / span) * 30.0), 2)
        return fit, fit, "experience_range_overlap"

    # Distance outside the band.
    if float(cand_hi) < lo:
        gap = lo - float(cand_hi)
    else:
        gap = float(cand_lo) - hi
    if gap <= 1:
        return 55.0, 55.0, "experience_near_range"
    if gap <= 3:
        return 35.0, 35.0, "experience_moderate_gap"
    return 20.0, 20.0, "experience_large_gap"


def map_priority_tier(priority_score: float, competition: float) -> str:
    """Map combined score with competition signal into a clear tier."""
    # Slight competition nudge so low-applicant jobs surface as Very High when overall strong.
    adjusted = priority_score + (5.0 if competition >= 100 else 0.0) - (5.0 if competition <= 30 else 0.0)
    if adjusted >= 80:
        return TIER_VERY_HIGH
    if adjusted >= 65:
        return TIER_HIGH
    if adjusted >= 50:
        return TIER_MEDIUM
    return TIER_LOWER


def calculate_job_priority(
    job: JobPosting,
    profile: CandidateProfile,
    match_score: float,
    experience_fit: float | None = None,
    *,
    now: datetime | None = None,
) -> PriorityResult:
    match = max(0.0, min(100.0, float(match_score)))
    comp, comp_label = competition_score(job.applicant_count)
    fresh, fresh_label, age_days = freshness_score(
        posting_date=job.posting_date,
        first_discovered_at=job.first_discovered_at,
        now=now,
    )
    loc, loc_label = location_work_mode_score(job, profile)
    if experience_fit is None:
        exp, exp_fit, exp_label = experience_fit_score(job, profile)
    else:
        exp = max(0.0, min(100.0, float(experience_fit)))
        _, exp_fit, exp_label = experience_fit_score(job, profile)
        exp_label = f"{exp_label}_override"

    priority = round(
        match * WEIGHT_MATCH
        + comp * WEIGHT_COMPETITION
        + fresh * WEIGHT_FRESHNESS
        + loc * WEIGHT_LOCATION
        + exp * WEIGHT_EXPERIENCE,
        2,
    )
    tier = map_priority_tier(priority, comp)

    estimate_note = None
    if job.applicant_count is not None and bool(getattr(job, "applicant_count_is_estimate", True)):
        estimate_note = (
            f"Applicant count ~{job.applicant_count} is an approximate portal estimate "
            "and is not the sole priority factor (Business Rule 7)."
        )
    elif job.applicant_count is None:
        estimate_note = "Applicant count unreported; competition used a neutral baseline (65)."

    explanation_parts = [
        f"Match {match:.0f}% (weight 45%)",
        f"Competition {comp:.0f} ({comp_label}, weight 25%)",
        f"Freshness {fresh:.0f} ({fresh_label}, weight 15%)",
        f"Location/work-mode {loc:.0f} ({loc_label}, weight 10%)",
        f"Experience {exp:.0f} ({exp_label}, weight 5%)",
        f"Combined priority {priority:.1f} → tier {tier}",
    ]
    if estimate_note:
        explanation_parts.append(estimate_note)

    breakdown: dict[str, Any] = {
        "weights": {
            "match": WEIGHT_MATCH,
            "competition": WEIGHT_COMPETITION,
            "freshness": WEIGHT_FRESHNESS,
            "location": WEIGHT_LOCATION,
            "experience": WEIGHT_EXPERIENCE,
        },
        "factors": {
            "match_score": match,
            "competition_score": comp,
            "competition_label": comp_label,
            "freshness_score": fresh,
            "freshness_label": fresh_label,
            "age_days": age_days,
            "location_score": loc,
            "location_label": loc_label,
            "experience_score": exp,
            "experience_fit": exp_fit if experience_fit is None else exp,
            "experience_label": exp_label,
        },
        "applicant_count": job.applicant_count,
        "applicant_count_is_estimate": bool(getattr(job, "applicant_count_is_estimate", True)),
        "estimate_note": estimate_note,
        "explanation": "; ".join(explanation_parts),
    }
    return PriorityResult(priority_score=priority, priority_tier=tier, priority_breakdown=breakdown)


def _as_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_posting_datetime(value: str | None) -> datetime | None:
    if not value or not str(value).strip():
        return None
    text = str(value).strip()
    # ISO-ish
    for candidate in (text, text.replace("Z", "+00:00")):
        try:
            parsed = datetime.fromisoformat(candidate)
            return _as_aware(parsed)
        except ValueError:
            pass
    # Common date-only forms
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%m/%d/%Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    # Relative hints: "2 days ago"
    relative = re.match(r"^(\d+)\s*(hour|hours|day|days|week|weeks)\s*ago$", text.lower())
    if relative:
        amount = int(relative.group(1))
        unit = relative.group(2)
        if unit.startswith("hour"):
            seconds = amount * 3600
        elif unit.startswith("week"):
            seconds = amount * 7 * 86400
        else:
            seconds = amount * 86400
        return datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - seconds, tz=timezone.utc)
    return None


def _parse_experience_years(value: str | None) -> tuple[float, float] | None:
    if not value:
        return None
    text = str(value).lower()
    range_match = re.search(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)", text)
    if range_match:
        lo = float(range_match.group(1))
        hi = float(range_match.group(2))
        return (min(lo, hi), max(lo, hi))
    plus_match = re.search(r"(\d+(?:\.\d+)?)\s*\+", text)
    if plus_match:
        lo = float(plus_match.group(1))
        return (lo, lo + 5.0)
    single = re.search(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)", text)
    if single:
        years = float(single.group(1))
        return (max(0.0, years - 1.0), years + 1.0)
    return None


def _token_overlap(a: str, b: str) -> bool:
    tokens_a = {t for t in re.split(r"[\s,/|]+", a) if len(t) > 2}
    tokens_b = {t for t in re.split(r"[\s,/|]+", b) if len(t) > 2}
    return bool(tokens_a & tokens_b)
