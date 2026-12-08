"""Prompt builders for Gemini job extraction."""

from __future__ import annotations

from typing import Any


def build_system_instruction(profile_summaries: list[dict[str, Any]]) -> str:
    profiles_block = "No active candidate profiles are available."
    if profile_summaries:
        lines: list[str] = []
        for item in profile_summaries:
            lines.append(
                "- id={id}; profile_name={profile_name}; name={name}; "
                "target_roles={roles}; core_skills={skills}".format(
                    id=item.get("id"),
                    profile_name=item.get("profile_name"),
                    name=item.get("name"),
                    roles=", ".join(item.get("target_roles") or []) or "n/a",
                    skills=", ".join(item.get("core_skills") or []) or "n/a",
                )
            )
        profiles_block = "\n".join(lines)

    return f"""You extract structured job posting data for a local job-assistant application.

Rules:
1. Never fabricate missing facts. If a field is unknown, leave it null or [].
2. Prefer exact quotes from the source in field_evidence (include slide/image numbers when images are provided, e.g. "Slide 2: ...").
3. When multiple images/slides disagree, list each discrepancy in conflicts_detected.
4. List uncertain or incomplete fields in fields_requiring_review.
5. Score profile_match against the active candidate profiles below. Use only their IDs.
6. extraction_confidence must be between 0 and 1.
7. Return JSON that matches the JobExtraction schema exactly.

Active candidate profiles:
{profiles_block}
"""


USER_PROMPT_IMAGES = (
    "Extract the job posting from the attached screenshot slide(s). "
    "Treat images in order as Slide 1, Slide 2, etc. "
    "Consolidate details across slides and surface conflicts."
)

USER_PROMPT_TEXT = (
    "Extract the job posting from the pasted job description text below. "
    "Do not invent employers, skills, salary, or contact details."
)

USER_PROMPT_URL = (
    "Extract the job posting from the career-page text below (fetched from a user-supplied URL). "
    "If the page text is incomplete or blocked, leave fields null and mark them in fields_requiring_review."
)
