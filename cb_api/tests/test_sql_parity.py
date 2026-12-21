"""Guards that the ported analysis still sends the cloud function's SQL, apart from
these intended changes to the stats query: its join, splitting the drawn shape at
the antimeridian, materializing user_data_stats and stats, projecting by SRID, and
skipping the intersection for data rows inside the drawn shape.

Compares the strings input to sqlalchemy.text() at runtime,
so src/services/vector.py can be reformatted as long as the statements the database
receives are unchanged, apart from the stats query's whitespace. Delete once the
cloud function is removed.
"""

import importlib.util
import pathlib
from collections.abc import Callable
from types import ModuleType

import pytest
import sqlalchemy

from src.services.geometry import USER_DATA_CTES
from src.services.vector import get_locations_stats

ORIGINAL = (
    pathlib.Path(__file__).resolve().parents[2]
    / "cloud_functions"
    / "analysis"
    / "src"
    / "analysis.py"
)

GEOMETRY = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
TABLE = "eez_minus_mpa_v2"

CLOUD_FUNCTION_JOIN = f"""                        FROM
                            data.{TABLE},
                            user_data_stats
                        WHERE
                            ST_Intersects(the_geom, user_data_stats.geom)
"""
CB_API_JOIN = f"""                        FROM
                            user_data_stats
                            LEFT JOIN data.{TABLE}
                                ON ST_Intersects(the_geom, user_data_stats.geom)
"""
CLOUD_FUNCTION_USER_DATA = """user_data AS (
                        SELECT ST_MakeValid(ST_UnaryUnion(ST_GeomFromGeoJSON(:geometry))) AS geom
                    ),"""
# The CTEs cb_api runs in place of CLOUD_FUNCTION_USER_DATA, up to user_data_stats
CB_API_USER_DATA = USER_DATA_CTES.split("user_data_stats AS")[0]
# The cloud function's statement and what cb_api sends in its place, after normalize()
STATS_CHANGES = {
    ", user_data_stats AS (": ", user_data_stats AS MATERIALIZED (",
    ", stats AS (": ", stats AS MATERIALIZED (",
    "GROUP BY location": "GROUP BY location ORDER BY location",
    "'+proj=longlat +datum=WGS84 +no_defs +type=crs', "
    "'+proj=moll +lon_0=0 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +type=crs'": "54009",
    "ST_Transform( ST_MakeValid(ST_Intersection(the_geom, user_data_stats.geom))": (
        "ST_Transform(CASE WHEN ST_Covers(user_data_stats.geom, the_geom) THEN the_geom "
        "ELSE ST_MakeValid(ST_Intersection(the_geom, user_data_stats.geom)) END"
    ),
}


def normalize(sql: str) -> str:
    """The statement with whitespace collapsed"""
    return " ".join(sql.split())


pytestmark = pytest.mark.skipif(
    not ORIGINAL.exists(), reason="the analysis cloud function has been removed"
)


class FakeRow(dict):
    """A result row readable by name, as cb_api reads it, and by position, as the cloud
    function reads it."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class FakeResult:
    def mappings(self):
        return self

    def one(self):
        return {"geom_type": "ST_Polygon", "is_empty": False}

    def scalar_one(self):
        return 0.0

    def all(self):
        # What the stats query returns when nothing intersects
        return [FakeRow(location=None, portion_area_km2=None, user_area_km2=0.0)]


class FakeConnection:
    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def execute(self, statement, parameters=None):
        return FakeResult()


class FakeEngine:
    def connect(self):
        return FakeConnection()


def load_original() -> ModuleType:
    spec = importlib.util.spec_from_file_location("legacy_analysis", ORIGINAL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def capture_sql(run: Callable[[], object]) -> list[str]:
    """Record every string passed to sqlalchemy.text() while `run` executes."""
    statements: list[str] = []
    original_text = sqlalchemy.text

    def spy(statement: str):
        statements.append(statement)
        return original_text(statement)

    sqlalchemy.text = spy
    try:
        run()
    finally:
        sqlalchemy.text = original_text
    return statements


def test_runtime_sql_is_identical_to_the_cloud_function():
    ported = capture_sql(lambda: get_locations_stats(FakeEngine(), GEOMETRY, TABLE))
    legacy = load_original()
    original = capture_sql(
        lambda: legacy.get_locations_stats("marine", FakeEngine(), GEOMETRY, TABLE)
    )

    assert len(original) == 2, "expected a topology check and a stats query"
    assert len(ported) == 3, "expected a topology check, an area check and a stats query"
    assert ported[0] == original[0]
    # Intended differences: a LEFT JOIN so a shape intersecting nothing still returns its
    # area, the antimeridian split, materialized CTEs, an explicit ORDER BY, the SRID and
    # the covered-row shortcut. Whitespace is ignored, as the shared CTEs are indented
    # differently
    expected = normalize(
        original[1]
        .replace(CLOUD_FUNCTION_JOIN, CB_API_JOIN)
        .replace(CLOUD_FUNCTION_USER_DATA, CB_API_USER_DATA)
    )
    for cloud_function, cb_api in STATS_CHANGES.items():
        assert cloud_function in expected, f"the cloud function no longer has `{cloud_function}`"
        expected = expected.replace(cloud_function, cb_api)
    assert normalize(ported[2]) == expected
    assert CLOUD_FUNCTION_JOIN in original[1], "the cloud function's join has changed"
    assert CLOUD_FUNCTION_USER_DATA in original[1], "the cloud function's user_data has changed"


def test_the_table_name_reaches_the_statement():
    statements = capture_sql(lambda: get_locations_stats(FakeEngine(), GEOMETRY, TABLE))

    assert f"data.{TABLE}" in statements[-1]
