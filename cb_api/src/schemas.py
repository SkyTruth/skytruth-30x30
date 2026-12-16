from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from src.services.constants import (
    CLIMATE_RESILIENT_CORALS,
    MANGROVES,
    OTHER_CORALS,
    TERRESTRIAL_HABITATS,
    RasterHabitats,
)
from src.services.vector import AnalysisTable


class Environment(StrEnum):
    MARINE = "marine"
    TERRESTRIAL = "terrestrial"

    @property
    def table(self) -> AnalysisTable:
        if self is Environment.TERRESTRIAL:
            return AnalysisTable.TERRESTRIAL
        return AnalysisTable.MARINE


class ProtectionLevel(StrEnum):
    FULLY_HIGHLY_PROTECTED = "fully-highly-protected"

    @property
    def table(self) -> AnalysisTable:
        return AnalysisTable.FULLY_HIGHLY_PROTECTED

    @property
    def marine_only(self) -> bool:
        """No protection level has a terrestrial table yet."""
        return True


class Habitat(StrEnum):
    MANGROVES = "mangroves"
    SALTMARSHES = "saltmarshes"
    SEAGRASSES = "seagrasses"
    SEAMOUNTS = "seamounts"
    COLD_WATER_CORALS = "cold-water-corals"
    CLIMATE_RESILIENT_CORALS = "climate-resilient-corals"
    OTHER_CORALS = "other-corals"
    TERRESTRIAL_HABITATS = "terrestrial-habitats"

    @property
    def raster(self) -> RasterHabitats | None:
        """The raster table of a habitat read from one, or None for a vector habitat."""
        return {
            Habitat.MANGROVES: MANGROVES,
            Habitat.CLIMATE_RESILIENT_CORALS: CLIMATE_RESILIENT_CORALS,
            Habitat.OTHER_CORALS: OTHER_CORALS,
            Habitat.TERRESTRIAL_HABITATS: TERRESTRIAL_HABITATS,
        }.get(self)

    @property
    def table(self) -> AnalysisTable:
        """The vector table of a habitat with no raster."""
        return AnalysisTable[self.name]


class GeometryRequest(BaseModel):
    """The area to analyze, shared by every endpoint."""

    geometry: dict

    @field_validator("geometry")
    @classmethod
    def _geometry_is_not_empty(cls, value: dict) -> dict:
        """An empty object is treated as no geometry at all."""
        if not value:
            raise ValueError("Geometry is required")
        return value


class AnalysisRequest(GeometryRequest):
    """Request body for POST /coverage."""

    environment: Environment = Environment.MARINE


class ProtectionLevelRequest(AnalysisRequest):
    """Request body for POST /protection-level."""

    level: ProtectionLevel = ProtectionLevel.FULLY_HIGHLY_PROTECTED


class HabitatRequest(GeometryRequest):
    """Request body for POST /habitats.

    No environment: each marine habitat has exactly one table, and terrestrial-habitats
    reports every terrestrial habitat at once.
    """

    habitat: Habitat


class Location(BaseModel):
    code: str
    added_area: float = Field(
        description="Area of the drawn shape in this location that is not yet protected, in km²"
    )


class LocationStats(BaseModel):
    """Response body for POST /coverage and POST /protection-level."""

    locations: list[Location]
    total_area: float = Field(description="Area of the drawn shape, in km²")


class HabitatArea(BaseModel):
    habitat: str
    added_area: float = Field(
        description="Area of this habitat in the drawn shape and location that is not yet "
        "protected, in km²"
    )


class LocationHabitats(BaseModel):
    code: str
    habitats: list[HabitatArea] = Field(
        description="Every habitat the drawn shape adds in this location"
    )


class HabitatsStats(BaseModel):
    """Response body for POST /habitats."""

    locations: list[LocationHabitats]
    total_area: float = Field(description="Area of the drawn shape, in km²")
