import pytest
import sqlalchemy

from src.errors import BadRequestError
from src.services.constants import MAX_AREA_KM2, MAX_VERTICES
from src.services.geometry import (
    count_vertices,
    get_geojson,
    validate_geometry_area,
    validate_geometry_topology,
)
from src.services.vector import AnalysisTable, get_locations_stats, serialize_response

POLYGON = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}


# --- get_geojson -------------------------------------------------------------------


def test_bare_geometry_is_returned_unchanged():
    assert get_geojson(POLYGON) == POLYGON


def test_feature_is_unwrapped_to_its_geometry():
    feature = {"type": "Feature", "properties": {}, "geometry": POLYGON}

    assert get_geojson(feature) == POLYGON


def test_feature_collection_unwraps_its_first_feature():
    collection = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {}, "geometry": POLYGON},
            {"type": "Feature", "properties": {}, "geometry": {"type": "Point"}},
        ],
    }

    assert get_geojson(collection) == POLYGON


@pytest.mark.parametrize(
    "geojson",
    [
        {"type": "FeatureCollection", "features": []},
        {"type": "FeatureCollection"},
        {"type": "FeatureCollection", "features": {"type": "Feature"}},
        {"type": "FeatureCollection", "features": ["x"]},
        "not an object",
    ],
)
def test_malformed_wrappers_are_rejected(geojson):
    with pytest.raises(BadRequestError, match="Invalid geometry: unable to parse input geometry"):
        get_geojson(geojson)


# --- serialize_response ------------------------------------------------------------


def test_single_row_reports_the_user_area_and_one_location():
    assert serialize_response(
        [{"location": "ESP", "portion_area_km2": 30, "user_area_km2": 100}]
    ) == {
        "total_area": 100,
        "locations": [{"code": "ESP", "added_area": 30}],
    }


def test_distinct_locations_are_listed_separately():
    result = serialize_response(
        [
            {"location": "ESP", "portion_area_km2": 30, "user_area_km2": 100},
            {"location": "PRT", "portion_area_km2": 20, "user_area_km2": 100},
        ]
    )

    assert result["locations"] == [
        {"code": "ESP", "added_area": 30},
        {"code": "PRT", "added_area": 20},
    ]


def test_repeated_locations_accumulate():
    result = serialize_response(
        [
            {"location": "ESP", "portion_area_km2": 30, "user_area_km2": 100},
            {"location": "ESP", "portion_area_km2": 20, "user_area_km2": 100},
        ]
    )

    assert result["locations"] == [{"code": "ESP", "added_area": 50}]


def test_rows_without_a_location_contribute_nothing():
    """A null location is skipped entirely: it adds no entry and no area."""
    result = serialize_response(
        [
            {"location": "ESP", "portion_area_km2": 30, "user_area_km2": 100},
            {"location": None, "portion_area_km2": 999, "user_area_km2": 100},
        ]
    )

    assert result["locations"] == [{"code": "ESP", "added_area": 30}]
    assert result["total_area"] == 100


def test_a_shape_touching_nothing_still_reports_its_area():
    """With nothing intersecting, the query's LEFT JOIN returns a single row with no
    location and no portion, but still the drawn area."""
    result = serialize_response(
        [{"location": None, "portion_area_km2": None, "user_area_km2": 7865.0}]
    )

    assert result == {"locations": [], "total_area": 7865.0}


# --- validate_geometry_topology ----------------------------------------------------


class FakeConnection:
    """Stands in for a Connection, returning one mapping row or raising."""

    def __init__(self, row: dict | None = None, error: Exception | None = None):
        self._row = row
        self._error = error

    def execute(self, statement, parameters=None):
        if self._error is not None:
            raise self._error
        return self

    def mappings(self):
        return self

    def one(self):
        return self._row


@pytest.mark.parametrize("geom_type", ["ST_Polygon", "ST_MultiPolygon"])
def test_polygons_pass_validation(geom_type: str):
    conn = FakeConnection({"geom_type": geom_type, "is_empty": False})

    assert validate_geometry_topology(conn, POLYGON) is None


def test_empty_geometry_is_rejected():
    conn = FakeConnection({"geom_type": "ST_Polygon", "is_empty": True})

    with pytest.raises(BadRequestError, match="Invalid geometry: input geometry is empty"):
        validate_geometry_topology(conn, POLYGON)


def test_non_polygon_geometry_is_rejected():
    conn = FakeConnection({"geom_type": "ST_LineString", "is_empty": False})

    with pytest.raises(
        BadRequestError, match="Invalid geometry: input geometry must be a Polygon or MultiPolygon"
    ):
        validate_geometry_topology(conn, POLYGON)


def box(xmin: float, xmax: float) -> list:
    return [[[xmin, 0], [xmax, 0], [xmax, 1], [xmin, 1], [xmin, 0]]]


@pytest.mark.parametrize(
    "geometry",
    [
        {"type": "Polygon", "coordinates": box(-180, 180.5)},
        {"type": "MultiPolygon", "coordinates": [box(0, 1), box(100, 461)]},
    ],
    ids=["polygon", "one-part-of-a-multipolygon"],
)
def test_a_polygon_wider_than_the_world_is_rejected(geometry: dict):
    conn = FakeConnection({"geom_type": "ST_Polygon", "is_empty": False})

    with pytest.raises(BadRequestError, match="spans more than 360° of longitude") as exc:
        validate_geometry_topology(conn, geometry)

    assert exc.value.code == "too-wide"
    assert exc.value.details["value"] > exc.value.details["limit"] == 360


@pytest.mark.parametrize(
    "geometry",
    [
        {"type": "Polygon", "coordinates": box(-180, 180)},
        {"type": "MultiPolygon", "coordinates": [box(-200, -100), box(500, 600)]},
    ],
    ids=["circling-the-globe", "parts-on-different-world-copies"],
)
def test_polygons_up_to_the_world_wide_pass_validation(geometry: dict):
    conn = FakeConnection({"geom_type": "ST_MultiPolygon", "is_empty": False})

    assert validate_geometry_topology(conn, geometry) is None


def ring(vertices: int) -> list:
    """A ring of `vertices` vertices, closed by repeating the first."""
    steps = [i / vertices for i in range(vertices)]
    return [[x, x * x] for x in steps] + [[0, 0]]


def test_vertices_are_counted_across_rings_and_parts():
    geometry = {"type": "MultiPolygon", "coordinates": [[ring(5), ring(4)], [ring(6)]]}

    assert count_vertices(geometry) == 15


def test_a_shape_at_the_vertex_limit_passes_validation():
    conn = FakeConnection({"geom_type": "ST_Polygon", "is_empty": False})
    geometry = {"type": "Polygon", "coordinates": [ring(MAX_VERTICES)]}

    assert validate_geometry_topology(conn, geometry) is None


def test_a_shape_over_the_vertex_limit_is_rejected_with_its_count():
    conn = FakeConnection({"geom_type": "ST_MultiPolygon", "is_empty": False})
    geometry = {"type": "MultiPolygon", "coordinates": [[ring(MAX_VERTICES)], [ring(4)]]}

    with pytest.raises(BadRequestError, match="Invalid geometry: the shape has") as error:
        validate_geometry_topology(conn, geometry)

    assert error.value.to_content() == {
        "error": f"Invalid geometry: the shape has {MAX_VERTICES + 4:,} vertices, over the "
        f"{MAX_VERTICES:,} limit",
        "code": "too-many-vertices",
        "value": MAX_VERTICES + 4,
        "limit": MAX_VERTICES,
    }


def test_unparseable_geometry_is_rejected():
    conn = FakeConnection(error=sqlalchemy.exc.ProgrammingError("stmt", None, Exception("bad")))

    with pytest.raises(BadRequestError, match="Invalid geometry: unable to parse input geometry"):
        validate_geometry_topology(conn, POLYGON)


def test_a_lost_connection_during_validation_is_not_blamed_on_the_caller():
    error = sqlalchemy.exc.InterfaceError(
        "stmt", None, Exception("network error"), connection_invalidated=True
    )
    conn = FakeConnection(error=error)

    with pytest.raises(sqlalchemy.exc.InterfaceError):
        validate_geometry_topology(conn, POLYGON)


# --- validate_geometry_area --------------------------------------------------------


class AreaConnection:
    """Stands in for a Connection, returning the given drawn area."""

    def __init__(self, area: float):
        self._area = area

    def execute(self, statement, parameters=None):
        return self

    def scalar_one(self):
        return self._area


def test_an_area_at_the_limit_passes_validation():
    assert validate_geometry_area(AreaConnection(MAX_AREA_KM2), POLYGON) is None


def test_an_area_over_the_limit_is_rejected_with_its_size():
    with pytest.raises(BadRequestError, match="Invalid geometry: the area is") as error:
        validate_geometry_area(AreaConnection(12_345_678.9), POLYGON)

    assert error.value.to_content() == {
        "error": "Invalid geometry: the area is 12,345,679 km², over the 10,000,000 km² limit",
        "code": "area-too-large",
        "value": 12_345_678.9,
        "limit": MAX_AREA_KM2,
    }


# --- table name handling -----------------------------------------------------------


class RecordingEngine:
    """An engine whose connection records the SQL it is handed and returns one row
    with no location, as the stats query does when nothing intersects."""

    def __init__(self):
        self.statements: list[str] = []

    def connect(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def execute(self, statement, parameters=None):
        self.statements.append(str(statement))
        return self

    def mappings(self):
        return self

    def one(self):
        return {"geom_type": "ST_Polygon", "is_empty": False}

    def scalar_one(self):
        return 7865.0

    def all(self):
        return [{"location": None, "portion_area_km2": None, "user_area_km2": 7865.0}]


@pytest.mark.parametrize("table", list(AnalysisTable))
def test_every_allowed_table_reaches_the_query(table: AnalysisTable):
    engine = RecordingEngine()

    get_locations_stats(engine, POLYGON, table)

    assert f"data.{table.value}" in engine.statements[-1]


def test_plain_string_naming_an_allowed_table_is_accepted():
    engine = RecordingEngine()

    get_locations_stats(engine, POLYGON, "eez_minus_mpa_v2")

    assert "data.eez_minus_mpa_v2" in engine.statements[-1]


@pytest.mark.parametrize(
    "table_name",
    [
        "not_a_table",
        "eez_minus_mpa",
        "eez_minus_mpa_v2; DROP TABLE data.eez_minus_mpa_v2--",
        "eez_minus_mpa_v2 UNION SELECT 1,2,3",
        "",
    ],
)
def test_unknown_table_names_never_reach_the_database(table_name: str):
    engine = RecordingEngine()

    with pytest.raises(LookupError):
        get_locations_stats(engine, POLYGON, table_name)

    assert engine.statements == []


# --- database failures -------------------------------------------------------------


class ExplodingEngine(RecordingEngine):
    """Passes topology and area validation, then raises the given error from the analysis
    query."""

    def __init__(self, error: Exception):
        super().__init__()
        self._error = error

    def execute(self, statement, parameters=None):
        self.statements.append(str(statement))
        if len(self.statements) > 2:
            raise self._error
        return self


TOPOLOGY_ERROR = {
    "S": "ERROR",
    "C": "XX000",
    "M": "lwgeom_intersection_prec: GEOS Error: TopologyException: "
    "Input geom 0 is invalid: Self-intersection at 0.5 0.5",
}


@pytest.mark.parametrize(
    "error",
    [
        sqlalchemy.exc.ProgrammingError("stmt", None, Exception("GEOSIntersection")),
        sqlalchemy.exc.ProgrammingError("stmt", None, Exception("canceling statement")),
        sqlalchemy.exc.InterfaceError("stmt", None, Exception("network error")),
        # Only an invalid row in our tables can cause a topology error since the query
        # repairs the user's shape
        sqlalchemy.exc.ProgrammingError("stmt", None, Exception(TOPOLOGY_ERROR)),
    ],
)
def test_analysis_query_failures_are_not_blamed_on_the_caller(
    error: sqlalchemy.exc.DBAPIError,
):
    """The geometry has already passed validation, so it is not an error from the caller."""
    with pytest.raises(type(error)):
        get_locations_stats(ExplodingEngine(error), POLYGON, AnalysisTable.MARINE)
