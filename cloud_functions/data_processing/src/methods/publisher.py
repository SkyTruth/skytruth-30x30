import json
import os
import traceback
from datetime import UTC, datetime, timedelta

from google.api_core import exceptions as gax_exceptions
from google.cloud import run_v2, tasks_v2
from google.protobuf import timestamp_pb2

from src.core import map_params
from src.core.commons import download_and_duplicate_zipfile, send_slack_alert
from src.core.params import (
    ARCHIVE_CONSERVATION_BUILDER_MARINE_DATA,
    ARCHIVE_CONSERVATION_BUILDER_NON_FULLY_HIGHLY_PROTECTED_MARINE_DATA,
    ARCHIVE_CONSERVATION_BUILDER_TERRESTRIAL_DATA,
    ARCHIVE_MANGROVES_RASTER_FILE_NAME,
    BUCKET,
    BUFFERED_MARINE_LOCATIONS_FILE_NAME,
    CHUNK_SIZE,
    CLIMATE_RESILIENT_CORALS_RASTER_PATH,
    CONSERVATION_BUILDER_HABITAT_DATA_PATTERN,
    CONSERVATION_BUILDER_HABITAT_TILES_DIR_PATTERN,
    CONSERVATION_BUILDER_MARINE_DATA,
    CONSERVATION_BUILDER_NON_FULLY_HIGHLY_PROTECTED_MARINE_DATA,
    CONSERVATION_BUILDER_TERRESTRIAL_DATA,
    EEZ_LAND_UNION_PARAMS,
    EEZ_PARAMS,
    FISHING_PROTECTION_FILE_NAME,
    GADM_FILE_NAME,
    GADM_URL,
    GADM_ZIPFILE_NAME,
    HABITAT_PROCESSING_PARAMS,
    HABITAT_PROTECTION_FILE_NAME,
    HIGH_SEAS_PARAMS,
    LONG_RUNNING_TASKS,
    MANGROVES_RASTER_FILE_NAME,
    MANGROVES_RASTER_PATH,
    MANGROVES_RASTER_URL,
    MARINE_HABITAT_PARAMS,
    MARINE_LOCATIONS_FILE_NAME,
    MARINE_REGIONS_BODY,
    MARINE_REGIONS_HEADERS,
    MARINE_REGIONS_URL,
    MPATLAS_WITH_SEAS_FILE_NAME,
    PROCESSED_BIOME_RASTER_PATH,
    PROTECTION_COVERAGE_FILE_NAME,
    PROTECTION_LEVEL_FILE_NAME,
    TOLERANCE,
    WDPA_MARINE_FILE_NAME,
    WDPA_MARINE_WITH_SEAS_FILE_NAME,
    WDPA_TERRESTRIAL_FILE_NAME,
    WDPA_WITH_BUFFERED_SEAS_FILE_NAME,
)
from src.core.retry_params import DEFAULT_RETRY_CONFIG, ScheduleRetry
from src.core.strapi import Strapi
from src.methods.database_uploads import (
    upload_locations,
    upload_protected_areas,
    upload_stats,
)
from src.methods.download_and_process import (
    download_and_process_protected_planet_pas,
    download_mpatlas,
    download_protected_planet,
    download_protected_seas,
)
from src.methods.generate_static_tables import generate_locations_table
from src.methods.generate_tables import (
    generate_fishing_protection_table,
    generate_habitat_protection_table,
    generate_marine_protection_level_stats_table,
    generate_protected_areas_diff_table,
    generate_protection_coverage_stats_table,
)
from src.methods.iho_pa_intersections import generate_iho_pa_intersections
from src.methods.static_processes import (
    download_marine_habitats,
    generate_terrestrial_biome_stats_country,
    process_climate_resilient_corals_raster,
    process_eez_geoms,
    process_eez_land_union,
    process_gadm_geoms,
    process_mangrove_raster,
    process_marine_habitat_geoms,
    process_near_shore_iho,
    process_terrestrial_biome_raster,
)
from src.methods.subtract_geometries import (
    generate_location_minus_fhp_mpa,
    generate_marine_habitat_minus_pa,
    generate_raster_habitat_tiles,
    generate_total_area_minus_pa,
)
from src.methods.terrestrial_habitats import generate_terrestrial_biome_stats_pa
from src.methods.tileset_processes import (
    create_and_update_climate_resilient_coral_tileset,
    create_and_update_country_tileset,
    create_and_update_eez_tileset,
    create_and_update_iho_seas_tileset,
    create_and_update_marine_habitat_tileset,
    create_and_update_marine_regions_tileset,
    create_and_update_mpatlas_tileset,
    create_and_update_protected_area_tileset,
    create_and_update_terrestrial_regions_tileset,
)
from src.utils.database import update_cb, update_cb_raster
from src.utils.gcp import download_zip_to_gcs
from src.utils.logger import Logger
from src.utils.resource_handling import release_memory

logger = Logger()


def long_running_tasks(payload, timeout=5, verbose=True):
    if verbose:
        method = payload.get("METHOD", "")
        logger.info(
            {"message": f"Launching Long-Running Cloudfunction: {method}: {json.dumps(payload)}"}
        )

    client = run_v2.JobsClient()

    project_id = payload.get("PROJECT")
    location = payload.get("LOCATION")
    job_name = payload.get("JOB_NAME")

    run_payload = json.dumps(payload)
    job_resource_name = f"projects/{project_id}/locations/{location}/jobs/{job_name}"

    request = run_v2.RunJobRequest(
        name=job_resource_name,
        overrides=run_v2.RunJobRequest.Overrides(
            container_overrides=[
                run_v2.RunJobRequest.Overrides.ContainerOverride(
                    env=[
                        run_v2.EnvVar(name="RUN_PAYLOAD", value=run_payload),
                    ]
                )
            ]
        ),
    )

    try:
        # Start the job execution
        operation = client.run_job(request=request, timeout=timeout)

        op_name = getattr(operation, "operation", None)
        op_name = getattr(op_name, "name", None) if op_name else None
        logger.info(
            {
                "message": "Cloud Run Job execution started",
                "job": job_resource_name,
                "operation": op_name,
            }
        )

    except gax_exceptions.DeadlineExceeded:
        # Don't wait for completion, and don't error if timeout
        pass
    except Exception as e:
        logger.error(
            {
                "message": "Error triggering Cloud Run Job",
                "error": str(e),
                "job": job_resource_name,
            }
        )

    return "OK", 200


def create_task(
    payload,
    delay_seconds: int | None = None,
    verbose: bool = True,
):
    """Create a single Cloud Task to POST JSON to a Cloud Function."""

    project_id = payload.get("PROJECT", "")
    location = payload.get("LOCATION", "")
    queue = payload.get("QUEUE_NAME", "")
    target_url = payload.get("TARGET_URL", "")
    service_account_email = payload.get("INVOKER_SA", "")

    task = {
        "http_request": {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": target_url,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(payload).encode(),
            "oidc_token": {"service_account_email": service_account_email},
        },
    }

    if delay_seconds is not None:
        scheduled_time = datetime.now(UTC) + timedelta(seconds=delay_seconds)
        timestamp = timestamp_pb2.Timestamp()
        timestamp.FromDatetime(scheduled_time)
        task["schedule_time"] = timestamp

    try:
        client = tasks_v2.CloudTasksClient()
        parent = client.queue_path(project_id, location, queue)
        response = client.create_task(request={"parent": parent, "task": task})
        if verbose:
            logger.info({"message": f"Created task: {response.name}: {json.dumps(payload)}"})
        return response
    except Exception as e:
        logger.error({"message": f"Error creating Cloud Task: {e}"})
        raise


def monthly_job_publisher(task_config, long_running_task_list=None, verbose=True):
    """Enqueue the monthly tasks into Cloud Tasks."""

    jobs = [
        {
            "METHOD": "download_mpatlas",
            **task_config,
        },
        {
            "METHOD": "download_protected_seas",
            **task_config,
        },
    ]

    for job in jobs:
        if long_running_task_list and job["METHOD"] in long_running_task_list:
            long_running_tasks(job, verbose=verbose)
        else:
            create_task(job, verbose=verbose)


def launch_next_step(
    next_method: str,
    task_config: dict,
    task_type: str = "queue",
    verbose: bool = True,
):
    """Enqueue exactly one downstream task."""

    payload = {"METHOD": next_method, **task_config}

    if verbose:
        logger.info({"message": f"Launching next step with {task_type}: {next_method}"})

    if task_type == "queue":
        create_task(payload, verbose=verbose)
    elif task_type == "long_running_task":
        long_running_tasks(payload, verbose=verbose)


def pipe_next_steps(
    step_list: list,
    task_config: dict,
    long_running_task_list: list = None,
    verbose: bool = True,
):
    """Enqueue a sequence of downstream steps."""

    for next_method in step_list:
        if long_running_task_list and next_method in long_running_task_list:
            launch_next_step(
                next_method,
                task_config,
                task_type="long_running_task",
                verbose=verbose,
            )
        else:
            launch_next_step(
                next_method,
                task_config,
                task_type="queue",
                verbose=verbose,
            )


def dispatch_publisher(
    method,
    task_config,
    data,
    trigger_next=False,
    env="staging",
    verbose=True,
):
    # By default, do not continue onto the next step
    step_list = None

    match method:
        case "dry_run":
            logger.info({"message": "Dry Run Complete!"})

        case "test_long_running_tasks":
            logger.info({"message": "Long Tasks Dry Run Complete!"})

        case "publisher":
            monthly_job_publisher(
                task_config, long_running_task_list=LONG_RUNNING_TASKS, verbose=verbose
            )

        # ------------------------------------------------------
        #                    Nearly Static
        # ------------------------------------------------------
        case "download_gadm":
            download_zip_to_gcs(
                url=GADM_URL,
                bucket_name=BUCKET,
                blob_name=GADM_ZIPFILE_NAME,
                chunk_size=CHUNK_SIZE,
                verbose=verbose,
            )
            step_list = ["process_gadm"]

        case "download_eezs":
            download_zip_to_gcs(
                url=MARINE_REGIONS_URL,
                bucket_name=BUCKET,
                blob_name=EEZ_PARAMS["zipfile_name"],
                data=MARINE_REGIONS_BODY,
                params=EEZ_PARAMS,
                headers=MARINE_REGIONS_HEADERS,
                chunk_size=CHUNK_SIZE,
                verbose=verbose,
            )
            step_list = ["process_eezs"]

        case "download_high_seas":
            download_zip_to_gcs(
                url=MARINE_REGIONS_URL,
                bucket_name=BUCKET,
                blob_name=HIGH_SEAS_PARAMS["zipfile_name"],
                data=MARINE_REGIONS_BODY,
                params=HIGH_SEAS_PARAMS,
                headers=MARINE_REGIONS_HEADERS,
                chunk_size=CHUNK_SIZE,
                verbose=verbose,
            )
            step_list = ["process_eezs"]

        case "download_eez_land_union":
            download_zip_to_gcs(
                url=MARINE_REGIONS_URL,
                bucket_name=BUCKET,
                blob_name=EEZ_LAND_UNION_PARAMS["zipfile_name"],
                data=MARINE_REGIONS_BODY,
                params=EEZ_LAND_UNION_PARAMS,
                headers=MARINE_REGIONS_HEADERS,
                chunk_size=CHUNK_SIZE,
                verbose=verbose,
            )
            step_list = ["process_eez_land_union"]

        case "process_gadm":
            process_gadm_geoms(verbose=verbose)
            step_list = ["generate_locations_table"]
            if env == "production":
                step_list = step_list + [
                    "update_country_tileset",
                    "update_terrestrial_regions_tileset",
                ]

        case "process_eezs":
            process_eez_geoms(verbose=verbose)
            step_list = ["generate_locations_table"]
            if env == "production":
                step_list = step_list + [
                    "update_eez_tileset",
                    "update_marine_regions_tileset",
                ]

        case "process_eez_land_union":
            process_eez_land_union(verbose=verbose)
            step_list = ["process_near_shore_iho"]

        case "download_marine_habitats":
            requested = data.get("HABITAT") or list(MARINE_HABITAT_PARAMS)
            outstanding = [requested] if isinstance(requested, str) else list(requested)

            for index, habitat in enumerate(outstanding):
                task_config["HABITAT"] = outstanding[index:]
                download_marine_habitats(habitats=habitat, verbose=verbose)

            geom_requested = [name for name in outstanding if name in HABITAT_PROCESSING_PARAMS]

            task_config.pop("HABITAT", None)
            step_list = []
            if geom_requested:
                task_config["HABITAT"] = geom_requested
                step_list = ["process_marine_habitat_geoms"]

        case "process_terrestrial_biomes":
            process_terrestrial_biome_raster(verbose=verbose)
            step_list = ["generate_terrestrial_biome_stats_country"]

        case "download_mangrove_raster":
            download_and_duplicate_zipfile(
                url=MANGROVES_RASTER_URL,
                bucket=BUCKET,
                blob_name=MANGROVES_RASTER_FILE_NAME,
                archive_blob_name=ARCHIVE_MANGROVES_RASTER_FILE_NAME,
                chunk_size=CHUNK_SIZE,
                verbose=verbose,
            )
            step_list = ["process_mangrove_raster"]

        case "process_mangrove_raster":
            process_mangrove_raster(verbose=verbose)

        case "process_climate_resilient_corals_raster":
            process_climate_resilient_corals_raster(verbose=verbose)

        case "process_near_shore_iho":
            process_near_shore_iho(verbose=verbose)
            step_list = ["process_marine_habitat_geoms"]

        case "process_marine_habitat_geoms":
            requested = data.get("HABITAT") or list(HABITAT_PROCESSING_PARAMS)
            outstanding = [requested] if isinstance(requested, str) else list(requested)
            current, remaining = outstanding[0], outstanding[1:]

            task_config["HABITAT"] = outstanding

            process_marine_habitat_geoms(habitats=current, verbose=verbose)

            # TODO: When we move to Workflows (TECH-3777), we can fan out to parallel
            # rather than sequentially. For now, we process one habitat at a time.
            if remaining:
                task_config["HABITAT"] = remaining
                step_list = ["process_marine_habitat_geoms"]

        case "generate_terrestrial_biome_stats_country":
            generate_terrestrial_biome_stats_country(verbose=verbose)

        # ------------------------------------------------------
        #                    Update monthly
        # ------------------------------------------------------

        # ------------------
        #     Downloads
        # ------------------
        case "download_mpatlas":
            download_mpatlas(verbose=verbose)
            step_list = ["download_protected_planet_pas"]

        case "download_protected_seas":
            download_protected_seas(verbose=verbose)
            step_list = ["generate_fishing_protection_table"]

        case "download_protected_planet":
            download_protected_planet(verbose=verbose)
            step_list = ["generate_protection_coverage_stats_table"]

        case "download_protected_planet_pas":
            download_and_process_protected_planet_pas(
                verbose=verbose,
                tolerance=TOLERANCE,
                batch_size=1000,
            )
            step_list = [
                "generate_iho_pa_intersections",
                "generate_gadm_minus_pa",
                "generate_terrestrial_habitats_minus_pa",
            ]

        case "generate_iho_pa_intersections":
            generate_iho_pa_intersections(verbose=verbose)
            step_list = [
                "generate_marine_protection_level_stats_table",
                "generate_protected_areas_table",
                "generate_terrestrial_biome_stats",
                "generate_location_minus_mpa",
                "generate_location_minus_fhp_mpa",
                "generate_buffered_iho_pa_intersections",
                "download_protected_planet",
            ]

        case "generate_buffered_iho_pa_intersections":
            generate_iho_pa_intersections(buffer=True, clip=False, verbose=verbose)
            step_list = [
                "generate_mangroves_minus_pa",
                "generate_seamounts_minus_pa",
                "generate_cold_water_corals_minus_pa",
                "generate_saltmarshes_minus_pa",
                "generate_seagrasses_minus_pa",
                "generate_climate_resilient_corals_minus_pa",
            ]

        # ------------------
        #   Table updates
        # ------------------

        case "generate_terrestrial_biome_stats":
            _ = generate_terrestrial_biome_stats_pa(verbose=verbose)
            step_list = ["generate_habitat_protection_table"]

        case "generate_habitat_protection_table":
            # TODO: When we move to Workflows (TECH-3777), we can fan out each
            # terrestrial biome and marine habitat to parallel rather than sequentially.
            _ = generate_habitat_protection_table(verbose=verbose)
            step_list = ["update_habitat_protection_stats"]

        case "generate_protection_coverage_stats_table":
            _ = generate_protection_coverage_stats_table(verbose=verbose)
            step_list = ["update_protection_coverage_stats"]

        case "generate_marine_protection_level_stats_table":
            _ = generate_marine_protection_level_stats_table(verbose=verbose)
            step_list = ["update_mpaa_protection_level_stats"]
            if env in ("staging", "production"):
                step_list.extend(["update_mpatlas_tileset"])

        case "generate_fishing_protection_table":
            _ = generate_fishing_protection_table(verbose=verbose)
            step_list = ["update_fishing_protection_stats"]

        case "generate_locations_table":
            generate_locations_table(verbose=verbose)
            step_list = ["update_locations"]

        case "generate_protected_areas_table":
            updates = generate_protected_areas_diff_table(verbose=verbose)
            if updates:
                step_list = ["update_protected_areas"]
                if env in ("staging", "production"):
                    step_list.extend(
                        [
                            "update_marine_protected_areas_tileset",
                            "update_terrestrial_protected_areas_tileset",
                        ]
                    )

        # ------------------------------------
        #   Conservation Builder table updates
        # ------------------------------------

        case "generate_gadm_minus_pa":
            generate_total_area_minus_pa(
                total_area_file=GADM_FILE_NAME,
                pa_file=WDPA_TERRESTRIAL_FILE_NAME,
                out_file=CONSERVATION_BUILDER_TERRESTRIAL_DATA,
                archive_out_file=ARCHIVE_CONSERVATION_BUILDER_TERRESTRIAL_DATA,
                tolerance=TOLERANCE,
                verbose=verbose,
            )
            step_list = ["update_gadm_minus_pa"]

        case "generate_location_minus_mpa":
            generate_total_area_minus_pa(
                total_area_file=MARINE_LOCATIONS_FILE_NAME,
                pa_file=WDPA_MARINE_WITH_SEAS_FILE_NAME,
                out_file=CONSERVATION_BUILDER_MARINE_DATA,
                archive_out_file=ARCHIVE_CONSERVATION_BUILDER_MARINE_DATA,
                tolerance=TOLERANCE,
                verbose=verbose,
            )
            step_list = ["update_location_minus_mpa"]

        case "generate_location_minus_fhp_mpa":
            generate_location_minus_fhp_mpa(
                mpa_file=MPATLAS_WITH_SEAS_FILE_NAME,
                loc_file=MARINE_LOCATIONS_FILE_NAME,
                out_file=CONSERVATION_BUILDER_NON_FULLY_HIGHLY_PROTECTED_MARINE_DATA,
                archive_out_file=ARCHIVE_CONSERVATION_BUILDER_NON_FULLY_HIGHLY_PROTECTED_MARINE_DATA,
                tolerance=TOLERANCE,
                verbose=verbose,
            )
            step_list = ["update_location_minus_fhp_mpa"]

        # TODO: one method per habitat rather than a single method looping over
        # HABITAT_PROCESSING_PARAMS. When we move to Workflows (TECH-3777), it is easiest to
        # fan out to parallel if they are separate tasks without restructuring anything.
        case "generate_mangroves_minus_pa":
            generate_raster_habitat_tiles(
                habitat="mangroves",
                raster_file_name=MANGROVES_RASTER_PATH,
                total_area_file=BUFFERED_MARINE_LOCATIONS_FILE_NAME,
                pa_file=WDPA_WITH_BUFFERED_SEAS_FILE_NAME,
                tolerance=TOLERANCE,
                verbose=verbose,
            )
            step_list = ["update_mangroves_minus_pa"]

        case "generate_seamounts_minus_pa":
            generate_marine_habitat_minus_pa(
                habitat="seamounts",
                verbose=verbose,
            )
            step_list = ["update_seamounts_minus_pa"]

        case "generate_cold_water_corals_minus_pa":
            generate_marine_habitat_minus_pa(
                habitat="cold-water-corals",
                verbose=verbose,
            )
            step_list = ["update_cold_water_corals_minus_pa"]

        case "generate_saltmarshes_minus_pa":
            generate_marine_habitat_minus_pa(
                habitat="saltmarshes",
                verbose=verbose,
            )
            step_list = ["update_saltmarshes_minus_pa"]

        case "generate_seagrasses_minus_pa":
            generate_marine_habitat_minus_pa(
                habitat="seagrasses",
                verbose=verbose,
            )
            step_list = ["update_seagrasses_minus_pa"]

        case "generate_climate_resilient_corals_minus_pa":
            generate_raster_habitat_tiles(
                habitat="climate-resilient-corals",
                raster_file_name=CLIMATE_RESILIENT_CORALS_RASTER_PATH,
                total_area_file=BUFFERED_MARINE_LOCATIONS_FILE_NAME,
                pa_file=WDPA_WITH_BUFFERED_SEAS_FILE_NAME,
                tolerance=TOLERANCE,
                verbose=verbose,
            )
            step_list = ["update_climate_resilient_corals_minus_pa"]

        case "generate_terrestrial_habitats_minus_pa":
            generate_raster_habitat_tiles(
                habitat="terrestrial-habitats",
                raster_file_name=PROCESSED_BIOME_RASTER_PATH,
                total_area_file=GADM_FILE_NAME,
                pa_file=WDPA_TERRESTRIAL_FILE_NAME,
                tolerance=TOLERANCE,
                verbose=verbose,
            )
            step_list = ["update_terrestrial_habitats_minus_pa"]

        # ------------------
        #   Database updates
        # ------------------

        case "update_locations":
            return upload_locations(request=data, verbose=verbose)

        case "update_protection_coverage_stats":
            client = Strapi()
            return upload_stats(
                filename=PROTECTION_COVERAGE_FILE_NAME,
                upload_function=client.upsert_protection_coverage_stats,
                verbose=verbose,
            )

        case "update_mpaa_protection_level_stats":
            client = Strapi()
            return upload_stats(
                filename=PROTECTION_LEVEL_FILE_NAME,
                upload_function=client.upsert_mpaa_protection_level_stats,
                verbose=verbose,
            )

        case "update_fishing_protection_stats":
            client = Strapi()
            return upload_stats(
                filename=FISHING_PROTECTION_FILE_NAME,
                upload_function=client.upsert_fishing_protection_level_stats,
                verbose=verbose,
            )

        case "update_habitat_protection_stats":
            client = Strapi()
            return upload_stats(
                filename=HABITAT_PROTECTION_FILE_NAME,
                upload_function=client.upsert_habitat_stats,
                verbose=verbose,
            )

        case "update_protected_areas":
            update_segment = data.get("UPDATE_SEGMENT", "all")
            upload_protected_areas(verbose=verbose, update_segment=update_segment)

        case "update_gadm_minus_pa":
            update_cb(
                table_name="gadm_minus_pa_v2",
                gcs_file=CONSERVATION_BUILDER_TERRESTRIAL_DATA,
                verbose=verbose,
            )

        case "update_terrestrial_habitats_minus_pa":
            update_cb_raster(
                table_name="terrestrial_habitats_minus_pa",
                gcs_dir=CONSERVATION_BUILDER_HABITAT_TILES_DIR_PATTERN.format(
                    habitat="terrestrial-habitats"
                ),
                verbose=verbose,
            )

        case "update_location_minus_mpa":
            update_cb(
                table_name="eez_minus_mpa_v2",
                gcs_file=CONSERVATION_BUILDER_MARINE_DATA,
                verbose=verbose,
            )

        case "update_location_minus_fhp_mpa":
            update_cb(
                table_name="location_minus_fhp_mpa",
                gcs_file=CONSERVATION_BUILDER_NON_FULLY_HIGHLY_PROTECTED_MARINE_DATA,
                verbose=verbose,
            )

        case "update_mangroves_minus_pa":
            update_cb_raster(
                table_name="mangroves_minus_pa",
                gcs_dir=CONSERVATION_BUILDER_HABITAT_TILES_DIR_PATTERN.format(habitat="mangroves"),
                verbose=verbose,
            )

        case "update_seamounts_minus_pa":
            update_cb(
                table_name="seamounts_minus_pa",
                gcs_file=CONSERVATION_BUILDER_HABITAT_DATA_PATTERN.format(habitat="seamounts"),
                verbose=verbose,
            )

        case "update_cold_water_corals_minus_pa":
            update_cb(
                table_name="cold_water_corals_minus_pa",
                gcs_file=CONSERVATION_BUILDER_HABITAT_DATA_PATTERN.format(
                    habitat="cold-water-corals"
                ),
                verbose=verbose,
            )

        case "update_saltmarshes_minus_pa":
            update_cb(
                table_name="saltmarshes_minus_pa",
                gcs_file=CONSERVATION_BUILDER_HABITAT_DATA_PATTERN.format(habitat="saltmarshes"),
                verbose=verbose,
            )

        case "update_seagrasses_minus_pa":
            update_cb(
                table_name="seagrasses_minus_pa",
                gcs_file=CONSERVATION_BUILDER_HABITAT_DATA_PATTERN.format(habitat="seagrasses"),
                verbose=verbose,
            )

        case "update_climate_resilient_corals_minus_pa":
            update_cb_raster(
                table_name="climate_resilient_corals_minus_pa_v2",
                gcs_dir=CONSERVATION_BUILDER_HABITAT_TILES_DIR_PATTERN.format(
                    habitat="climate-resilient-corals"
                ),
                verbose=verbose,
            )

        # ------------------
        #   Map Tilesets Updates
        # ------------------

        case "update_eez_tileset":
            create_and_update_eez_tileset(verbose=verbose)

        case "update_marine_regions_tileset":
            create_and_update_marine_regions_tileset(verbose=verbose)

        case "update_country_tileset":
            create_and_update_country_tileset(verbose=verbose)

        case "update_terrestrial_regions_tileset":
            create_and_update_terrestrial_regions_tileset(verbose=verbose)

        case "update_marine_protected_areas_tileset":
            create_and_update_protected_area_tileset(
                source_file=WDPA_MARINE_FILE_NAME,
                output_blob=map_params.MARINE_PA_TILESET_FILE,
                archive_blob=map_params.MARINE_PA_TILESET_ARCHIVE_FILE,
                layer_name=map_params.MARINE_PA_TILESET_ID,
                display_name=map_params.MARINE_PA_TILESET_NAME,
                tolerance=TOLERANCE,
                method="update_marine_protected_areas_tileset",
                verbose=verbose,
            )

        case "update_terrestrial_protected_areas_tileset":
            create_and_update_protected_area_tileset(
                source_file=WDPA_TERRESTRIAL_FILE_NAME,
                output_blob=map_params.TERRESTRIAL_PA_TILESET_FILE,
                archive_blob=map_params.TERRESTRIAL_PA_TILESET_ARCHIVE_FILE,
                layer_name=map_params.TERRESTRIAL_PA_TILESET_ID,
                display_name=map_params.TERRESTRIAL_PA_TILESET_NAME,
                tolerance=TOLERANCE,
                method="update_terrestrial_protected_areas_tileset",
                verbose=verbose,
            )

        case "update_mpatlas_tileset":
            create_and_update_mpatlas_tileset(
                verbose=verbose,
            )

        case "update_iho_seas_tileset":
            create_and_update_iho_seas_tileset(
                verbose=verbose,
            )

        case "update_climate_resilient_coral_tileset":
            create_and_update_climate_resilient_coral_tileset(
                verbose=verbose,
            )

        case "update_mangroves_tileset":
            create_and_update_marine_habitat_tileset(
                habitat="mangroves",
                output_blob=map_params.MANGROVES_TILESET_FILE,
                archive_blob=map_params.MANGROVES_TILESET_ARCHIVE_FILE,
                layer_name=map_params.MANGROVES_TILESET_ID,
                display_name=map_params.MANGROVES_TILESET_NAME,
                method="update_mangroves_tileset",
                verbose=verbose,
            )

        case "update_seagrasses_tileset":
            create_and_update_marine_habitat_tileset(
                habitat="seagrasses",
                output_blob=map_params.SEAGRASSES_TILESET_FILE,
                archive_blob=map_params.SEAGRASSES_TILESET_ARCHIVE_FILE,
                layer_name=map_params.SEAGRASSES_TILESET_ID,
                display_name=map_params.SEAGRASSES_TILESET_NAME,
                method="update_seagrasses_tileset",
                verbose=verbose,
            )

        case _:
            logger.warning({"message": f"METHOD: {method} not a valid option"})

    if trigger_next and step_list:
        pipe_next_steps(step_list, task_config, LONG_RUNNING_TASKS, verbose=verbose)

    return "OK", 200


def run_from_payload(data: dict, verbose: bool = True) -> tuple[str, int]:
    """
    Shared runner used by both Cloud Function and Cloud Run Job.
    Returns (message, status_code_like).
    """

    start_time = datetime.now()

    project = os.environ.get("PROJECT", "")
    env = os.environ.get("ENVIRONMENT", "")
    location = os.environ.get("LOCATION", "")
    webhook_url = os.environ.get("SLACK_ALERTS_WEBHOOK", "")
    method = data.get("METHOD", "dry_run")
    trigger_next = data.get("TRIGGER_NEXT", False)
    max_retries = data.get("MAX_RETRIES", DEFAULT_RETRY_CONFIG["max_retries"])
    attempt = data.get("attempt", 1)

    task_config = {
        "PROJECT": project,
        "LOCATION": location,
        "QUEUE_NAME": data.get("QUEUE_NAME", ""),
        "JOB_NAME": data.get("JOB_NAME", ""),
        "TARGET_URL": data.get("TARGET_URL", ""),
        "INVOKER_SA": data.get("INVOKER_SA", ""),
        "TRIGGER_NEXT": trigger_next,
        "MAX_RETRIES": max_retries,
        "attempt": attempt,
    }

    try:
        logger.info({"message": f"Starting METHOD: {method}"})

        # Determine whether we are running inside a Cloud Run Job (RUN_PAYLOAD set)
        # or in the Cloud Function entrypoint.

        # For long-running methods:
        # - If called from the Cloud Function, launch a Cloud Run Job and return.
        # - If already inside a Job, execute normally.

        # This prevents long-running tasks from being launched recursively.
        is_job = bool(os.environ.get("RUN_PAYLOAD"))
        if (not is_job) and method in LONG_RUNNING_TASKS:
            payload = {"METHOD": method, **task_config, **data}
            resp = long_running_tasks(payload, timeout=5, verbose=verbose)
            logger.info({"message": f"METHOD: {method} triggered as long-running task"})
            return resp

        # Normal (non-long-running) execution path
        resp = dispatch_publisher(
            method,
            task_config,
            data,
            trigger_next=trigger_next,
            env=env,
            verbose=verbose,
        )

        logger.info({"message": f"METHOD: {method} complete!"})

        if isinstance(resp, tuple) and len(resp) == 2 and isinstance(resp[1], int):
            return resp

        return json.dumps(resp), 200

    except ScheduleRetry as e:
        if attempt < e.max_retries:
            logger.warning(
                {
                    "message": (
                        f"METHOD {method} failed"
                        f" (attempt {attempt} of {e.max_retries})"
                        " — scheduling retry"
                    ),
                    "error": str(e),
                }
            )
            task_config["attempt"] = attempt + 1
            task_config["MAX_RETRIES"] = e.max_retries
            payload = {"METHOD": method, **task_config}
            create_task(
                payload=payload,
                verbose=verbose,
                delay_seconds=e.delay_seconds,
            )
            return f"Retrying in {e.delay_seconds} seconds", 202
        else:
            msg = f"METHOD {method} failed after {attempt} attempts"
            logger.error({"message": msg, "error": str(e)})
            send_slack_alert(webhook_url, f"{msg} on {env.upper()}: {e}")
            return f"{msg}: {e}", 500

    except Exception as e:
        if attempt <= max_retries:
            delay_seconds = DEFAULT_RETRY_CONFIG["delay_seconds"](attempt)
            logger.warning(
                {
                    "message": (f"METHOD {method} failed attempt {attempt} of {max_retries}"),
                    "error": str(e),
                    "traceback": traceback.format_exc(),
                }
            )
            task_config["attempt"] = attempt + 1
            payload = {"METHOD": method, **task_config}
            create_task(
                payload=payload,
                verbose=verbose,
                delay_seconds=delay_seconds,
            )
            return f"Retrying in {delay_seconds} seconds", 202
        else:
            logger.error(
                {
                    "message": f"METHOD {method} failed after {attempt} attempts",
                    "error": str(e),
                    "traceback": traceback.format_exc(),
                }
            )
            send_slack_alert(webhook_url, f"METHOD {method} failed on {env.upper()}: {e}")
            return f"METHOD {method} failed after {attempt} attempts: {e}", 500

    finally:
        release_memory(verbose=verbose)
        elapsed = (datetime.now() - start_time).total_seconds() / 60
        logger.info({"message": f"{method} Completed in {elapsed:.2f} minutes"})
