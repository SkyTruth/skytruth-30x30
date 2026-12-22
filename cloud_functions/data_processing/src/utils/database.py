import os

import psycopg
import pyarrow.parquet as pq
from google.cloud import storage
from psycopg.rows import dict_row
from shapely.geometry import MultiPolygon, Polygon
from sqlalchemy import create_engine, text
from tqdm.auto import tqdm

from src.core.params import BUCKET, PROJECT
from src.utils.gcp import read_parquet_from_gcs
from src.utils.logger import Logger

logger = Logger()


def get_connection(format: str = "psycopg"):
    """
    Establish a connection to the database

    Parameter
    ----------
    format : str
      Method used to connect to database ('psycopg' or 'sqlalchemy')
    """
    try:
        DATABASE_USERNAME = os.environ.get("DATABASE_USERNAME", None)
        DATABASE_PASSWORD = os.environ.get("DATABASE_PASSWORD", None)
        DATABASE_NAME = os.environ.get("DATABASE_NAME", None)
        DATABASE_HOST = os.environ.get("DATABASE_HOST", None)

        if (
            DATABASE_NAME is None
            or DATABASE_PASSWORD is None
            or DATABASE_USERNAME is None
            or DATABASE_HOST is None
        ):
            raise ValueError("Missing DB Crednetials")

        if format == "psycopg":
            return psycopg.connect(
                dbname=DATABASE_NAME,
                user=DATABASE_USERNAME,
                password=DATABASE_PASSWORD,
                host=DATABASE_HOST,
                port=5432,
                row_factory=dict_row,
            )

        elif format == "sqlalchemy":
            return create_engine(
                f"postgresql+psycopg://{DATABASE_USERNAME}:{DATABASE_PASSWORD}@{DATABASE_HOST}:5432/{DATABASE_NAME}"
            )

    except Exception as excep:
        logger.error(
            {"message": "Failed to establish connection with database", "error": str(excep)}
        )
        raise


def update_cb(table_name, gcs_file, verbose: bool = False):
    """
    Update Conservation Builder table from GCS file.

    The data is loaded and indexed in an intermediate table, which then replaces the
    live table in one short transaction, so the API keeps reading the previous
    data until the new data is ready.

    Parameters
    ----------
    table_name : str
      Name of the table to update.
    gcs_file : str
      GCS path of the file.
    verbose : bool
      Whether to print progress messages.
    """
    try:
        conn = get_connection(format="sqlalchemy")
        intermediate = f"{table_name}_new"

        if verbose:
            logger.info({"message": f"Loading {gcs_file}..."})
        gdf = read_parquet_from_gcs(bucket_name=BUCKET, filename=gcs_file)

        # Update geometry for consistency in PostgreSQL database
        gdf = gdf.rename_geometry("the_geom")
        gdf["the_geom"] = gdf["the_geom"].apply(
            lambda geom: MultiPolygon([geom]) if isinstance(geom, Polygon) else geom
        )
        gdf = gdf[["location", "the_geom"]]

        # Upload data to PostgreSQL
        if verbose:
            logger.info({"message": f"Uploading data to PostgreSQL at data.{intermediate}..."})
        gdf.to_postgis(
            name=intermediate,
            schema="data",
            con=conn,
            if_exists="replace",
            dtype={"the_geom": "Geometry(MultiPolygon, 4326)"},
        )

        # Update table in PostgreSQL
        with conn.connect() as connection:
            # Subdivide complex geometries (max 10,000 vertices each)
            connection.execute(
                text(f"""
            WITH complex_areas AS (
                DELETE from data.{intermediate}
                WHERE ST_NPoints(the_geom) > 10000
                RETURNING location, the_geom
            )
            INSERT INTO data.{intermediate} (location, the_geom)
                SELECT location,
                    ST_Multi(ST_Subdivide(the_geom, 10000)) as the_geom
                FROM complex_areas;
            """)
            )

            # Add primary key
            connection.execute(
                text(f"ALTER TABLE data.{intermediate} ADD COLUMN id SERIAL PRIMARY KEY;")
            )

            connection.execute(text(f"ANALYZE data.{intermediate};"))

            # Swap the intermediate table in, renaming the objects tied to its name so
            # the next run's intermediate table can reuse them
            if verbose:
                logger.info({"message": f"Replacing data.{table_name} with data.{intermediate}..."})
            connection.execute(text(f"DROP TABLE IF EXISTS data.{table_name};"))
            connection.execute(text(f"ALTER TABLE data.{intermediate} RENAME TO {table_name};"))
            connection.execute(
                text(
                    f"ALTER TABLE data.{table_name} "
                    f"RENAME CONSTRAINT {intermediate}_pkey TO {table_name}_pkey;"
                )
            )
            connection.execute(
                text(f"ALTER SEQUENCE data.{intermediate}_id_seq RENAME TO {table_name}_id_seq;")
            )
            # geoalchemy2's to_postgis automatically adds a spatial index on the_geom named after
            # the table, and this renames it so it doesn't include the intermediate table name
            connection.execute(
                text(
                    f"ALTER INDEX data.idx_{intermediate}_the_geom "
                    f"RENAME TO idx_{table_name}_the_geom;"
                )
            )
            connection.commit()

    except Exception as excep:
        logger.error({"message": "Failed to update table", "error": str(excep)})
        raise


def update_cb_raster(table_name, gcs_dir, verbose: bool = False, batch_size: int = 1000):
    """
    Update Conservation Builder raster table from a GCS folder of tile files.

    The tiles are loaded and indexed in an intermediate table, which then replaces the
    live table in one short transaction, so the API keeps reading the previous
    tiles until the new ones are ready.

    Each tile also stores its pixel count per class and its pixel area, which
    PostGIS calculates on load.

    Parameters
    ----------
    table_name : str
      Name of the table to update.
    gcs_dir : str
      GCS folder holding one Parquet per location, as written by
      ``process_location_raster_tiles``. Each file is streamed from GCS in batches
      of ``batch_size`` tiles, so no file is held whole in memory.
    verbose : bool
      Whether to print progress messages.
    batch_size : int
      Number of tiles read from a file at a time.
    """
    conn = get_connection(format="sqlalchemy").raw_connection()
    try:
        intermediate = f"{table_name}_new"
        blobs = [
            blob
            for blob in storage.Client(project=PROJECT).list_blobs(BUCKET, prefix=f"{gcs_dir}/")
            if blob.name.endswith(".parquet")
        ]

        with conn.cursor() as cursor:
            cursor.execute(f"DROP TABLE IF EXISTS data.{intermediate};")
            cursor.execute(f"""
                CREATE TABLE data.{intermediate} (
                    location TEXT,
                    rast raster,
                    class_values SMALLINT[],
                    class_counts INTEGER[],
                    pixel_area_km2 DOUBLE PRECISION GENERATED ALWAYS AS (
                        ST_Area(ST_Envelope(rast)::geography) / 1e6
                        / (ST_Width(rast) * ST_Height(rast))
                    ) STORED
                );
            """)
            conn.commit()

            # Upload data to PostgreSQL, streaming the tiles as hex WKB
            if verbose:
                logger.info({"message": f"Uploading {len(blobs)} files to data.{intermediate}..."})
            for blob in tqdm(blobs, disable=not verbose):
                with (
                    blob.open("rb") as parquet,
                    cursor.copy(
                        f"COPY data.{intermediate} (location, rast, class_values, class_counts) "
                        "FROM STDIN"
                    ) as copy,
                ):
                    for batch in pq.ParquetFile(parquet).iter_batches(
                        batch_size=batch_size,
                        columns=["location", "rast", "class_values", "class_counts"],
                    ):
                        for location, rast, values, counts in zip(
                            batch["location"].to_pylist(),
                            batch["rast"].to_pylist(),
                            batch["class_values"].to_pylist(),
                            batch["class_counts"].to_pylist(),
                            strict=True,
                        ):
                            copy.write_row((location, rast.hex(), values, counts))

            # Add primary key
            cursor.execute(f"ALTER TABLE data.{intermediate} ADD COLUMN id SERIAL PRIMARY KEY;")

            # Create GIST index for fast spatial querying
            cursor.execute(f"""
                CREATE INDEX gist_{intermediate}_rast
                ON data.{intermediate}
                USING GIST (ST_ConvexHull(rast));
            """)

            cursor.execute(f"ANALYZE data.{intermediate};")
            conn.commit()

            # Swap the intermediate table in, renaming the objects tied to its name so
            # the next run's intermediate table can reuse them
            if verbose:
                logger.info({"message": f"Replacing data.{table_name} with data.{intermediate}..."})
            cursor.execute(f"DROP TABLE IF EXISTS data.{table_name};")
            cursor.execute(f"ALTER TABLE data.{intermediate} RENAME TO {table_name};")
            cursor.execute(
                f"ALTER TABLE data.{table_name} "
                f"RENAME CONSTRAINT {intermediate}_pkey TO {table_name}_pkey;"
            )
            cursor.execute(
                f"ALTER SEQUENCE data.{intermediate}_id_seq RENAME TO {table_name}_id_seq;"
            )
            cursor.execute(
                f"ALTER INDEX data.gist_{intermediate}_rast RENAME TO gist_{table_name}_rast;"
            )
        conn.commit()

    except Exception as excep:
        logger.error({"message": "Failed to update table", "error": str(excep)})
        raise
    finally:
        conn.close()


def get_pas(verbose: bool = False) -> list[dict]:
    """get all of the PAS and their related values from the DB"""
    try:
        conn = get_connection()

        pas_query = """
      WITH child_ids AS (
        SELECT
          pas.id AS pas_id
          ,jsonb_agg(
            jsonb_build_object('id', c.id)
          ) FILTER (WHERE c.id IS NOT NULL) AS children
        FROM pas pas
          LEFT JOIN pas_children_lnk pcl
          ON pas.id = pcl.pa_id
        LEFT JOIN pas c
          ON pcl.inv_pa_id = c.id
        GROUP BY pas.id
      )
      ,parent_ids AS (
        SELECT
          pas.id AS pas_id
          ,CASE
            WHEN p.id IS NULL THEN NULL
            ELSE jsonb_build_object(
              'id', p.id
            )
        END AS parent
        FROM pas pas
          LEFT JOIN pas_parent_lnk ppl
            ON pas.id = ppl.pa_id
        LEFT JOIN pas p
          ON p.id = ppl.inv_pa_id
      )
      SELECT
        pas.id
        ,pas.document_id AS "documentId"
        ,pas."name"
        ,pas.area
        ,pas."year"
        ,pas.bbox
        ,pas.coverage
        ,pas.wdpaid
        ,pas.wdpa_p_id
        ,pas.zone_id
        ,pas.designation
        ,ps.slug AS protection_status
        ,e.slug AS environment
        ,l.code AS location
        ,ds.slug AS data_source
        ,mpl.slug AS mpaa_protection_level
        ,mic.slug AS iucn_category
        ,mes.slug AS mpaa_establishment_stage
        ,cid.children
        ,pid.parent
      FROM pas pas
      -- Children --
        LEFT JOIN child_ids AS cid
          ON cid.pas_id = pas.id
      -- Parents --
        LEFT JOIN parent_ids AS pid
          ON pid.pas_id = pas.id
      -- protection status --
        LEFT JOIN pas_protection_status_lnk ppsl 
          ON pas.id = ppsl.pa_id
        LEFT JOIN protection_statuses ps
          ON ppsl.protection_status_id = ps.id
      -- Environment
        LEFT JOIN pas_environment_lnk pel 
          ON pas.id = pel.pa_id
        LEFT JOIN environments e
          ON pel.environment_id = e.id
      -- Location --
        LEFT JOIN pas_location_lnk pll  
          ON pas.id = pll.pa_id
        LEFT JOIN locations l
          ON pll.location_id  = l.id
      -- Data Source --
        LEFT JOIN pas_data_source_lnk pdsl  
          ON pas.id = pdsl.pa_id
        LEFT JOIN data_sources ds
          ON pdsl.data_source_id = ds.id
      -- Protection Level --
        LEFT JOIN pas_mpaa_protection_level_lnk pmpll 
          ON pas.id = pmpll.pa_id
        LEFT JOIN mpaa_protection_levels mpl 
          ON pmpll.mpaa_protection_level_id = mpl.id
      -- IUCN Category --
        LEFT JOIN pas_iucn_category_lnk picl 
          ON pas.id = picl.pa_id
        LEFT JOIN mpa_iucn_categories mic 
          ON picl.mpa_iucn_category_id  = mic.id
      -- Establishment Stage --
        LEFT JOIN pas_mpaa_establishment_stage_lnk pmesl 
          ON pas.id = pmesl.pa_id
        LEFT JOIN mpaa_establishment_stages mes 
          ON pmesl.mpaa_establishment_stage_id  = mes.id
      GROUP BY
        pas.id
        ,pas.document_id
        ,ps.slug
        ,e.slug
        ,l.code
        ,ds.slug
        ,mpl.slug
        ,mic.slug
        ,mes.slug
        ,cid.children
        ,pid.parent;
    """
        if verbose:
            print("Fetching PAs...")
        with conn.cursor() as curr:
            curr.execute(pas_query)
            rows = curr.fetchall()

        conn.close()
        return rows
    except Exception as excep:
        logger.error({"message": "Failed to read PAs from the Database", "error": str(excep)})
        raise
