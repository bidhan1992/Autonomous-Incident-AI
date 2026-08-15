"""FastAPI application factory."""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import incidents, investigation, approval, reports, webhooks
from app.config.settings import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)

    app = FastAPI(
        title="Autonomous Incident Investigation Platform",
        description=(
            "Agentic AI system that autonomously investigates production incidents "
            "using logs, deployments, runbooks, and historical data."
        ),
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(incidents.router)
    app.include_router(investigation.router)
    app.include_router(approval.router)
    app.include_router(reports.router)
    app.include_router(webhooks.router)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": "0.1.0"}

    return app


app = create_app()
