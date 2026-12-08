"""API v1 router. Later milestones register their own route modules here."""

from fastapi import APIRouter

from app.api.routes import dashboard, discovery, evaluations, gmail, health, imports, jobs, profiles, resumes, settings

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(dashboard.router)
api_router.include_router(profiles.router, tags=["profiles"])
api_router.include_router(resumes.profile_router)
api_router.include_router(resumes.router)
api_router.include_router(imports.router)
api_router.include_router(jobs.router)
api_router.include_router(evaluations.router)
api_router.include_router(evaluations.profile_router)
api_router.include_router(discovery.router)
api_router.include_router(discovery.profile_router)
api_router.include_router(gmail.router)
api_router.include_router(gmail.profile_router)
api_router.include_router(settings.router)
