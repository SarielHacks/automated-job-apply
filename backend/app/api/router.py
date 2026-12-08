"""API v1 router. Later milestones register their own route modules here."""

from fastapi import APIRouter

from app.api.routes import health, profiles

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(profiles.router, tags=["profiles"])
