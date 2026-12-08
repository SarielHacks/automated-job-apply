"""API v1 router. Later milestones register their own route modules here."""

from fastapi import APIRouter

from app.api.routes import health, imports, profiles, resumes, settings

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(profiles.router, tags=["profiles"])
api_router.include_router(resumes.profile_router)
api_router.include_router(resumes.router)
api_router.include_router(imports.router)
api_router.include_router(settings.router)
