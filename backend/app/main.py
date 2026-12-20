"""FastAPI entrypoint for the AMBULANCE GREEN CORRIDOR backend."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.routes import router as api_router
from backend.app.api.websocket import ws_router
from backend.app.core.config import get_settings
from backend.app.core.logging import configure_logging
from backend.app.models.simulation import HealthResponse
from backend.app.services.simulation_service import SimulationService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Initializing %s v%s", settings.app_name, settings.app_version)
    service = SimulationService(settings)
    app.state.simulation_service = service
    health = service.get_health()
    logger.info(
        "SUMO available=%s | TraCI available=%s | Network loaded=%s",
        health.sumo_available,
        health.traci_available,
        health.network_loaded,
    )
    yield
    logger.info("Shutting down simulation service...")
    await service.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Ambulance Green Corridor API",
        description=(
            "Emergency Vehicle Priority and Traffic Simulation System powered by "
            "Eclipse SUMO and TraCI. Strictly simulation-only (no live traffic hardware)."
        ),
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    app.include_router(ws_router)

    @app.get("/", tags=["Root"])
    async def root() -> dict:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "health": "/api/health",
            "websocket": "/ws/simulation",
            "safety_mode": "simulation_only_no_hardware",
        }

    @app.get("/health", response_model=HealthResponse, tags=["Root"])
    async def root_health() -> HealthResponse:
        service: SimulationService = app.state.simulation_service
        return service.get_health()

    return app


app = create_app()
