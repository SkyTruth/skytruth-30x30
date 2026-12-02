import sqlalchemy

from src.errors import BadRequestError
from src.services.constants import MAX_AREA_KM2, MAX_VERTICES

type JSON = dict[str, JSON] | list[JSON] | str | int | float | bool | None

# SQL CTEs parsing :geometry into user_data_stats (geom, Mollweide user_area_km2). Each
# polygon is moved back into -180–180 and split at the antimeridian, where the data stops.
# `MATERIALIZED` so the area is measured once, not per joined data row
USER_DATA_CTES = """
    user_parts AS (
        SELECT
            ST_WrapX(
                ST_Translate(part.geom, -360 * floor((ST_XMin(part.geom) + 180) / 360), 0),
                180,
                -360
            ) AS geom
        FROM ST_Dump(ST_GeomFromGeoJSON(:geometry)) AS dumped,
            LATERAL ST_MakeValid(dumped.geom) AS part(geom)
    ),
    user_data AS (
        SELECT ST_MakeValid(ST_UnaryUnion(ST_Collect(geom))) AS geom
        FROM user_parts
    ),
    user_data_stats AS MATERIALIZED (
        SELECT *,
            ST_Area(ST_Transform(geom,
                '+proj=longlat +datum=WGS84 +no_defs +type=crs',
                '+proj=moll +lon_0=0 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs +type=crs'))/1e6
            AS user_area_km2
        FROM user_data
    )"""


def get_geojson(geojson: JSON) -> dict:
    if not isinstance(geojson, dict):
        raise BadRequestError("Invalid geometry: unable to parse input geometry")

    if geojson.get("type") == "FeatureCollection":
        features = geojson.get("features")
        if not isinstance(features, list) or not features:
            raise BadRequestError("Invalid geometry: unable to parse input geometry")
        return get_geojson(features[0])
    elif geojson.get("type") == "Feature":
        return geojson.get("geometry")
    else:
        return geojson


def validate_geometry_topology(conn: sqlalchemy.engine.Connection, geometry: dict) -> None:
    stmt = sqlalchemy.text(
        """
        WITH g AS (
            SELECT ST_SetSRID(ST_GeomFromGeoJSON(:geometry), 4326) AS geom
        )
        SELECT
            ST_GeometryType(geom) AS geom_type,
            ST_IsEmpty(geom) AS is_empty
        FROM g
        """
    )
    try:
        validation = conn.execute(stmt, parameters={"geometry": geometry}).mappings().one()
    except sqlalchemy.exc.DBAPIError as exc:
        # This statement only parses the geometry, so any error the database returns
        # is caused by the input. A lost connection is the exception.
        if exc.connection_invalidated:
            raise
        raise BadRequestError("Invalid geometry: unable to parse input geometry") from exc

    if validation["is_empty"]:
        raise BadRequestError("Invalid geometry: input geometry is empty")

    if validation["geom_type"] not in {"ST_Polygon", "ST_MultiPolygon"}:
        raise BadRequestError("Invalid geometry: input geometry must be a Polygon or MultiPolygon")

    vertices = count_vertices(geometry)
    if vertices > MAX_VERTICES:
        raise BadRequestError(
            f"Invalid geometry: the shape has {vertices:,} vertices, over the "
            f"{MAX_VERTICES:,} limit",
            code="too-many-vertices",
            value=vertices,
            limit=MAX_VERTICES,
        )

    if widest_polygon_degrees(geometry) > 360:
        raise BadRequestError("Invalid geometry: a polygon spans more than 360° of longitude")


def validate_geometry_area(conn: sqlalchemy.engine.Connection, geometry: dict) -> None:
    """Reject a drawn area over MAX_AREA_KM2, as measured by the stats queries. Run after
    validate_geometry_topology, which rejects geometry these CTEs cannot parse."""
    stmt = sqlalchemy.text(f"WITH {USER_DATA_CTES} SELECT user_area_km2 FROM user_data_stats")
    area = conn.execute(stmt, parameters={"geometry": geometry}).scalar_one()

    if area > MAX_AREA_KM2:
        raise BadRequestError(
            f"Invalid geometry: the area is {area:,.0f} km², over the {MAX_AREA_KM2:,} km² limit",
            code="area-too-large",
            value=area,
            limit=MAX_AREA_KM2,
        )


def multipolygon_coordinates(geometry: dict) -> list:
    """The coordinates of a Polygon or MultiPolygon as one list of rings per polygon."""
    coordinates = geometry["coordinates"]
    return coordinates if geometry["type"] == "MultiPolygon" else [coordinates]


def count_vertices(geometry: dict) -> int:
    """The vertices of a Polygon or MultiPolygon."""
    return sum(len(ring) - 1 for polygon in multipolygon_coordinates(geometry) for ring in polygon)


def widest_polygon_degrees(geometry: dict) -> float:
    """The widest longitude span of the outer rings of a Polygon or MultiPolygon."""
    return max(
        (
            max(point[0] for point in polygon[0]) - min(point[0] for point in polygon[0])
            for polygon in multipolygon_coordinates(geometry)
            if polygon
        ),
        default=0,
    )
