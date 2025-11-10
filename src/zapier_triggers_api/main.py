"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from zapier_triggers_api.config import settings
from zapier_triggers_api.routes import events, inbox

app = FastAPI(
    title="Zapier Triggers API",
    description="RESTful API for webhook ingestion and delivery to Zapier workflows",
    version="0.1.0",
    docs_url="/docs" if settings.environment == "development" else None,
    redoc_url="/redoc" if settings.environment == "development" else None,
)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.environment == "development" else [],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# Include routers
app.include_router(events.router)
app.include_router(inbox.router)


@app.get("/")
async def root() -> dict[str, str]:
    """Health check endpoint."""
    return {"status": "ok", "message": "Zapier Triggers API"}


@app.get("/health")
async def health() -> dict[str, str]:
    """Detailed health check."""
    return {"status": "healthy"}
