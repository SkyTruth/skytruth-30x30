import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine

from src.config import ALLOWED_ORIGINS, MAX_REQUEST_BYTES, get_settings
from src.db import create_db_engine
from src.errors import BadRequestError, register_error_handlers
from src.middleware import RequestSizeLimitMiddleware
from src.schemas import (
    AnalysisRequest,
    Environment,
    HabitatRequest,
    HabitatsStats,
    LocationStats,
    ProtectionLevelRequest,
)
from src.services.raster import get_raster_habitats_stats
from src.services.vector import get_locations_stats

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Connect to the database and store the pooled engine on app.state."""
    engine = create_db_engine(get_settings())
    app.state.engine = engine
    try:
        yield
    finally:
        engine.dispose()


app = FastAPI(title="Conservation Builder API", lifespan=lifespan)

app.add_middleware(RequestSizeLimitMiddleware, max_bytes=MAX_REQUEST_BYTES)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "PUT", "POST", "HEAD"],
    allow_headers=["Content-Type"],
    max_age=3600,
)

register_error_handlers(app)


def get_engine(request: Request) -> Engine:
    """Hand routes the pooled engine, and give tests one point to override."""
    return request.app.state.engine


PooledEngine = Annotated[Engine, Depends(get_engine)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/coverage", response_model=LocationStats)
def coverage(body: AnalysisRequest, engine: PooledEngine) -> dict:
    """How much of the given area will have added protection coverage,
    broken down by location.
    """
    return get_locations_stats(engine, body.geometry, body.environment.table)


@app.post("/protection-level", response_model=LocationStats)
def protection_level(body: ProtectionLevelRequest, engine: PooledEngine) -> dict:
    """How much of the given area will have added protection at `level`,
    broken down by location.
    """
    if body.level.marine_only and body.environment is not Environment.MARINE:
        raise BadRequestError(
            f"{body.level} is not available for the {body.environment} environment"
        )
    return get_locations_stats(engine, body.geometry, body.level.table)


@app.post("/habitats", response_model=HabitatsStats)
def habitats(body: HabitatRequest, engine: PooledEngine) -> dict:
    """How much of the given area's `habitat` will have added protection, broken down by
    location and habitat. `terrestrial-habitats` reports every terrestrial habitat at once.
    """
    if body.habitat.raster:
        return get_raster_habitats_stats(engine, body.geometry, body.habitat.raster)

    stats = get_locations_stats(engine, body.geometry, body.habitat.table)
    return {
        "locations": [
            {
                "code": location["code"],
                "habitats": [{"habitat": body.habitat.value, "added_area": location["added_area"]}],
            }
            for location in stats["locations"]
        ],
        "total_area": stats["total_area"],
    }
