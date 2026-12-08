"""Dashboard aggregate metrics schema."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class DashboardStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_profiles: int
    canonical_jobs: int
    evaluations: int
    pending_imports: int
    unreviewed_imports: int
    reviewed_imports: int
    confirmed_imports: int
    high_priority_opportunities: int = 0
    active_discovery_schedules: int = 0
    jobs_discovered_today: int = 0
