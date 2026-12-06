from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.alerts import router as alerts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.companies import router as companies_router
from app.api.v1.job_states import router as job_states_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.locations import router as locations_router
from app.api.v1.profile import router as profile_router
from app.api.v1.saved_searches import router as saved_searches_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(admin_router)
api_router.include_router(alerts_router)
api_router.include_router(auth_router)
api_router.include_router(companies_router)
api_router.include_router(locations_router)
api_router.include_router(jobs_router)
api_router.include_router(job_states_router)
api_router.include_router(profile_router)
api_router.include_router(saved_searches_router)
