"""FastAPI application entry point."""  # REQ-001

from fastapi import FastAPI

from src.core.router import router as core_router
from src.database.config import settings
from src.modules.auth.router import router as auth_router

app = FastAPI(title=settings.APP_NAME)

app.include_router(auth_router)
app.include_router(core_router)


@app.get("/health")
async def health_check() -> dict:
    """Basic health check endpoint."""
    return {"status": "ok"}
