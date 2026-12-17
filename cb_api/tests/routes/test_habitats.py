"""Route-level checks for POST /habitats."""

import pytest

from src.schemas import Habitat
from src.services.constants import (
    CLIMATE_RESILIENT_CORALS,
    MANGROVES,
    OTHER_CORALS,
    TERRESTRIAL_HABITATS,
)
from src.services.vector import AnalysisTable
from tests.routes.helpers import ENGINE, HABITATS_STATS, POLYGON, RouteTestClient

PATH = "/habitats"

VECTOR_HABITATS = [habitat for habitat in Habitat if habitat.raster is None]
RASTER_HABITATS = [habitat for habitat in Habitat if habitat.raster is not None]


# --- the happy path ----------------------------------------------------------------


@pytest.mark.parametrize("habitat", VECTOR_HABITATS)
def test_each_vector_habitat_returns_its_area_by_location(api: RouteTestClient, habitat: Habitat):
    response = api.client.post(PATH, json={"geometry": POLYGON, "habitat": habitat.value})

    assert response.status_code == 200
    assert response.json() == {
        "locations": [
            {"code": "ESP", "habitats": [{"habitat": habitat.value, "added_area": 30.0}]}
        ],
        "total_area": 100.0,
    }


@pytest.mark.parametrize("habitat", VECTOR_HABITATS)
def test_each_vector_habitat_reads_its_own_table(api: RouteTestClient, habitat: Habitat):
    api.client.post(PATH, json={"geometry": POLYGON, "habitat": habitat.value})

    _, _, table = api.calls[0]
    assert table is habitat.table


def test_the_vector_habitats_read_distinct_tables():
    """A copy-paste slip in the enum would quietly serve one habitat's numbers
    for another."""
    tables = {habitat.table for habitat in VECTOR_HABITATS}

    assert len(tables) == len(VECTOR_HABITATS)


@pytest.mark.parametrize(
    ("habitat", "raster"),
    [
        ("terrestrial-habitats", TERRESTRIAL_HABITATS),
        ("mangroves", MANGROVES),
        ("climate-resilient-corals", CLIMATE_RESILIENT_CORALS),
        ("other-corals", OTHER_CORALS),
    ],
)
def test_each_raster_habitat_returns_the_stats_of_its_raster(
    api: RouteTestClient, habitat: str, raster
):
    response = api.client.post(PATH, json={"geometry": POLYGON, "habitat": habitat})

    assert response.status_code == 200
    assert response.json() == HABITATS_STATS
    assert api.calls == [(ENGINE, POLYGON, raster)]


def test_no_two_raster_habitats_report_the_same_pixels():
    pixels = [
        (habitat.raster.table, value)
        for habitat in RASTER_HABITATS
        for value in habitat.raster.classes
    ]

    assert len(set(pixels)) == len(pixels)


def test_other_is_not_reported():
    """The progress tracker leaves "Other" out, so the two would not add up."""
    assert 255 not in TERRESTRIAL_HABITATS.classes


@pytest.mark.parametrize("habitat", ["seagrasses", "mangroves", "terrestrial-habitats"])
def test_the_geometry_is_passed_through_untouched(api: RouteTestClient, habitat: str):
    feature = {"type": "Feature", "geometry": POLYGON, "properties": {}}

    api.client.post(PATH, json={"geometry": feature, "habitat": habitat})

    assert api.calls[0][1] == feature


# --- rejections --------------------------------------------------------------------


def test_the_habitat_is_required(api: RouteTestClient):
    """Unlike `level`, there is no sensible default habitat."""
    response = api.client.post(PATH, json={"geometry": POLYGON})

    assert response.status_code == 400
    assert response.json() == {"error": "Habitat is required"}
    assert api.calls == []


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"habitat": "mangroves"}, "Geometry is required"),
        ({"geometry": {}, "habitat": "mangroves"}, "Geometry is required"),
        ({"geometry": POLYGON, "habitat": "kelp"}, "Invalid habitat"),
        ({"geometry": POLYGON, "habitat": "warm-water-corals"}, "Invalid habitat"),
        ({"geometry": POLYGON, "habitat": "coldwatercorals"}, "Invalid habitat"),
        ({"geometry": POLYGON, "habitat": "forest"}, "Invalid habitat"),
    ],
    ids=[
        "missing-geometry",
        "empty-geometry",
        "unknown-habitat",
        "habitat-not-loaded",
        "renamed-habitat",
        "single-terrestrial-habitat",
    ],
)
def test_an_unusable_body_is_a_400_naming_the_cause(api: RouteTestClient, body: dict, message: str):
    response = api.client.post(PATH, json=body)

    assert response.status_code == 400
    assert response.json() == {"error": message}
    assert api.calls == []


# --- the enum ----------------------------------------------------------------------


def test_every_vector_habitat_maps_to_a_table():
    for habitat in VECTOR_HABITATS:
        assert isinstance(habitat.table, AnalysisTable)
