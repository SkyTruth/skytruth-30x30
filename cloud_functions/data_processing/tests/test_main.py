from unittest.mock import MagicMock

import pytest

import src.methods.publisher as main
from src.core.params import HABITAT_PROCESSING_PARAMS, MARINE_HABITAT_PARAMS
from src.core.retry_params import ScheduleRetry


@pytest.fixture
def call_log():
    """Shared accumulator of (name, args, kwargs) across patched functions."""
    return []


def make_recorder(call_log, name, return_value=None, side_effect=None):
    """
    Create a stub that records all calls.
    - If side_effect is provided, it will be raised when called.
    - Otherwise returns return_value.
    """

    def _recorder(*args, **kwargs):
        call_log.append((name, args, kwargs))
        if side_effect:
            raise side_effect
        return return_value

    return _recorder


@pytest.fixture
def patched_all(monkeypatch, call_log):
    """
    Patch all functions that might get called from main
    """
    simple_targets = [
        "process_gadm_geoms",
        "process_eez_geoms",
        "process_eez_land_union",
        "download_marine_habitats",
        "process_terrestrial_biome_raster",
        "process_mangrove_raster",
        "process_climate_resilient_corals_raster",
        "process_marine_habitat_geoms",
        "generate_terrestrial_biome_stats_country",
        "download_mpatlas",
        "download_protected_seas",
        "download_protected_planet",
        "download_and_process_protected_planet_pas",
        "generate_iho_pa_intersections",
        "generate_protected_areas_diff_table",
        "generate_terrestrial_biome_stats_pa",
        "generate_habitat_protection_table",
        "generate_protection_coverage_stats_table",
        "generate_marine_protection_level_stats_table",
        "generate_fishing_protection_table",
        "upload_locations",
        "generate_total_area_minus_pa",
        "generate_location_minus_fhp_mpa",
        "generate_marine_habitat_minus_pa",
        "generate_raster_habitat_tiles",
        "update_cb_raster",
        "create_and_update_marine_habitat_tileset",
        "create_and_update_iho_seas_tileset",
    ]
    for name in simple_targets:
        return_value = {"ok": True}
        monkeypatch.setattr(
            main,
            name,
            make_recorder(call_log, name, return_value=return_value),
            raising=True,
        )

    # The downloader with positional args + kwargs
    monkeypatch.setattr(
        main,
        "download_zip_to_gcs",
        make_recorder(call_log, "download_zip_to_gcs", return_value={"ok": True}),
        raising=True,
    )
    monkeypatch.setattr(
        main,
        "download_and_duplicate_zipfile",
        make_recorder(call_log, "download_and_duplicate_zipfile"),
        raising=True,
    )

    monkeypatch.setattr(
        main,
        "create_task",
        make_recorder(call_log, "create_task", return_value=MagicMock(name="tasks/fake123")),
        raising=True,
    )
    monkeypatch.setattr(
        main,
        "long_running_tasks",
        make_recorder(call_log, "long_running_tasks", return_value=("OK", 200)),
        raising=True,
    )

    monkeypatch.setattr(main, "LONG_RUNNING_TASKS", [], raising=False)

    return call_log


# Single function call methods
@pytest.mark.parametrize(
    "method, expected_call",
    [
        ("process_gadm", "process_gadm_geoms"),
        ("process_eezs", "process_eez_geoms"),
        ("process_eez_land_union", "process_eez_land_union"),
        ("process_terrestrial_biomes", "process_terrestrial_biome_raster"),
        ("process_mangrove_raster", "process_mangrove_raster"),
        ("process_climate_resilient_corals_raster", "process_climate_resilient_corals_raster"),
        ("generate_terrestrial_biome_stats_country", "generate_terrestrial_biome_stats_country"),
        ("download_mpatlas", "download_mpatlas"),
        ("download_protected_seas", "download_protected_seas"),
        (
            "download_protected_planet_pas",
            "download_and_process_protected_planet_pas",
        ),
        ("generate_protected_areas_table", "generate_protected_areas_diff_table"),
        ("generate_protection_coverage_stats_table", "generate_protection_coverage_stats_table"),
        (
            "generate_marine_protection_level_stats_table",
            "generate_marine_protection_level_stats_table",
        ),
        ("generate_fishing_protection_table", "generate_fishing_protection_table"),
        ("update_locations", "upload_locations"),
        ("update_iho_seas_tileset", "create_and_update_iho_seas_tileset"),
    ],
)
def test_single_call_methods_route_and_pass_verbose(patched_all, method, expected_call):
    """Each simple METHOD should call exactly one target with only verbose kwarg."""
    resp = main.run_from_payload({"METHOD": method})

    if method == "update_locations":
        # Split this out because update_locations passes on its return value
        assert resp == ('{"ok": true}', 200)
    else:
        assert resp == ("OK", 200)

    # Exactly one call recorded
    assert len(patched_all) == 1
    name, args, kwargs = patched_all[0]

    assert name == expected_call
    assert args == ()
    assert "verbose" in kwargs
    if method == "update_locations":
        assert kwargs["request"] == {"METHOD": "update_locations"}


def test_protected_planet_pas_receives_the_tolerance(patched_all):
    """The PA job simplifies once, at the single pipeline tolerance.

    It used to be dispatched once per tolerance, which meant two full WDPA
    downloads and two downstream chains that could interleave.
    """
    resp = main.run_from_payload({"METHOD": "download_protected_planet_pas"})

    assert resp == ("OK", 200)
    _, _, kwargs = patched_all[0]
    assert kwargs["tolerance"] == main.TOLERANCE
    assert "tolerances" not in kwargs


@pytest.mark.parametrize(
    "method",
    [
        "generate_gadm_minus_pa",
        "generate_location_minus_mpa",
        "generate_location_minus_fhp_mpa",
        "generate_terrestrial_habitats_minus_pa",
    ],
)
def test_conservation_builder_methods_use_the_pipeline_tolerance(patched_all, method):
    """Each subtraction job builds at the single pipeline tolerance.

    All three used to read it from the payload, which meant the value was
    whatever the first configured tolerance happened to be.
    """
    resp = main.run_from_payload({"METHOD": method})

    assert resp == ("OK", 200)
    _, _, kwargs = patched_all[0]
    assert kwargs["tolerance"] == main.TOLERANCE


def _next_step_payloads(call_log):
    """The payloads of every downstream task the dispatch enqueued."""
    return [args[0] for name, args, _ in call_log if name == "create_task"]


def _fetched_habitats(call_log):
    """The habitats the download step fetched, in the order it fetched them."""
    return [
        kwargs["habitats"] for name, _, kwargs in call_log if name == "download_marine_habitats"
    ]


@pytest.mark.parametrize(
    "habitat",
    ["cold-water-corals", ["cold-water-corals", "saltmarshes", "seagrasses"]],
    ids=["single", "list"],
)
def test_download_marine_habitats_forwards_habitat_selection(patched_all, habitat):
    """HABITAT selects which source zips to fetch, one name or a list of them.

    They are fetched one at a time so the step can record which ones already landed.
    """
    resp = main.run_from_payload({"METHOD": "download_marine_habitats", "HABITAT": habitat})

    assert resp == ("OK", 200)
    assert _fetched_habitats(patched_all) == ([habitat] if isinstance(habitat, str) else habitat)
    assert all(
        kwargs.keys() == {"habitats", "verbose"}
        for name, _, kwargs in patched_all
        if name == "download_marine_habitats"
    )


def test_download_marine_habitats_without_habitat_downloads_everything(patched_all):
    """Omitting HABITAT means all of them, so the monthly job needs no extra config."""
    resp = main.run_from_payload({"METHOD": "download_marine_habitats"})

    assert resp == ("OK", 200)
    assert _fetched_habitats(patched_all) == list(MARINE_HABITAT_PARAMS)


@pytest.mark.parametrize(
    ("habitat", "expected_steps", "expected_habitat"),
    [
        (None, ["process_marine_habitat_geoms"], list(HABITAT_PROCESSING_PARAMS)),
        ("mangroves", ["process_marine_habitat_geoms"], ["mangroves"]),
        ("saltmarshes", ["process_marine_habitat_geoms"], ["saltmarshes"]),
        (
            ["mangroves", "seagrasses"],
            ["process_marine_habitat_geoms"],
            ["mangroves", "seagrasses"],
        ),
        (
            ["seamounts", "saltmarshes"],
            ["process_marine_habitat_geoms"],
            ["seamounts", "saltmarshes"],
        ),
        ("seamounts", ["process_marine_habitat_geoms"], ["seamounts"]),
    ],
    ids=["all", "mangroves", "one_unep", "mangroves_and_unep", "seamounts_and_unep", "seamounts"],
)
def test_download_marine_habitats_launches_the_step_that_processes_each_habitat(
    patched_all, habitat, expected_steps, expected_habitat
):
    """Every marine habitat shares one processing step.

    An empty HABITAT downloads everything and forwards every processable habitat.
    """
    main.run_from_payload(
        {"METHOD": "download_marine_habitats", "HABITAT": habitat, "TRIGGER_NEXT": True}
    )

    payloads = _next_step_payloads(patched_all)

    assert [payload["METHOD"] for payload in payloads] == expected_steps

    if payloads:
        assert payloads[0]["HABITAT"] == expected_habitat


@pytest.mark.parametrize(
    ("habitat", "expected_processed", "expected_steps", "expected_habitat"),
    [
        (
            None,
            list(HABITAT_PROCESSING_PARAMS)[0],
            ["process_marine_habitat_geoms"],
            list(HABITAT_PROCESSING_PARAMS)[1:],
        ),
        (
            ["saltmarshes", "seagrasses"],
            "saltmarshes",
            ["process_marine_habitat_geoms"],
            ["seagrasses"],
        ),
        (["mangroves"], "mangroves", [], None),
        (["seagrasses"], "seagrasses", [], None),
        ("seagrasses", "seagrasses", [], None),
    ],
    ids=["all", "two_left", "last_mangroves", "last_one", "single_string"],
)
def test_process_marine_habitat_geoms_relays_one_habitat_at_a_time(
    patched_all, habitat, expected_processed, expected_steps, expected_habitat
):
    """Each task processes exactly one habitat and launches the next. The last habitat
    ends the chain - no table generation follows, so the habitat stats are left for the
    monthly run to pick up."""
    payload = {"METHOD": "process_marine_habitat_geoms", "TRIGGER_NEXT": True}
    if habitat is not None:
        payload["HABITAT"] = habitat

    main.run_from_payload(payload)

    processed = [
        kwargs for name, _, kwargs in patched_all if name == "process_marine_habitat_geoms"
    ]
    assert len(processed) == 1
    assert processed[0]["habitats"] == expected_processed

    payloads = _next_step_payloads(patched_all)
    assert [step["METHOD"] for step in payloads] == expected_steps

    if payloads:
        assert payloads[0].get("HABITAT") == expected_habitat


def _retry_payloads(call_log):
    """The payloads of retry tasks, which the retry handler enqueues by keyword."""
    return [
        kwargs["payload"]
        for name, _, kwargs in call_log
        if name == "create_task" and "payload" in kwargs
    ]


@pytest.fixture
def failing_habitat_step(patched_all, monkeypatch):
    """Make both habitat steps fail, so the retry payload can be inspected."""

    def boom(*args, **kwargs):
        raise RuntimeError("habitat step failed")

    monkeypatch.setattr(main, "download_marine_habitats", boom, raising=True)
    monkeypatch.setattr(main, "process_marine_habitat_geoms", boom, raising=True)
    monkeypatch.setattr(main, "send_slack_alert", lambda *args, **kwargs: None, raising=True)
    return patched_all


@pytest.mark.parametrize("method", ["download_marine_habitats", "process_marine_habitat_geoms"])
def test_failed_habitat_step_retries_only_the_outstanding_habitats(failing_habitat_step, method):
    """A retry must not restart habitats that already finished.

    The retry payload is rebuilt from task_config, so the habitats still to run have to
    be recorded there before the work starts rather than after it succeeds.
    """
    resp = main.run_from_payload(
        {"METHOD": method, "HABITAT": ["saltmarshes", "seagrasses"], "MAX_RETRIES": 3}
    )

    assert resp[1] == 202
    retries = _retry_payloads(failing_habitat_step)
    assert len(retries) == 1
    assert retries[0]["METHOD"] == method
    assert retries[0]["HABITAT"] == ["saltmarshes", "seagrasses"]
    assert retries[0]["attempt"] == 2


def test_failed_habitat_step_names_the_habitats_even_when_none_were_requested(
    failing_habitat_step,
):
    """A run started without HABITAT still retries against an explicit list, so the
    resume point never depends on re-deriving the default."""
    main.run_from_payload({"METHOD": "process_marine_habitat_geoms", "MAX_RETRIES": 3})

    assert _retry_payloads(failing_habitat_step)[0]["HABITAT"] == list(HABITAT_PROCESSING_PARAMS)


def test_failed_download_retries_only_the_habitats_that_never_landed(patched_all, monkeypatch):
    """A download failing part-way through must not re-fetch archives already in GCS.

    All the habitats are fetched within one task, so the outstanding list has to shrink as
    each one lands rather than only once the whole set has.
    """
    fetched = []

    def fail_on_seagrasses(habitats, **kwargs):
        if habitats == "seagrasses":
            raise RuntimeError("download failed")
        fetched.append(habitats)

    monkeypatch.setattr(main, "download_marine_habitats", fail_on_seagrasses, raising=True)
    monkeypatch.setattr(main, "send_slack_alert", lambda *args, **kwargs: None, raising=True)

    main.run_from_payload(
        {
            "METHOD": "download_marine_habitats",
            "HABITAT": ["cold-water-corals", "saltmarshes", "seagrasses"],
            "MAX_RETRIES": 3,
        }
    )

    assert fetched == ["cold-water-corals", "saltmarshes"]
    assert _retry_payloads(patched_all)[0]["HABITAT"] == ["seagrasses"]


def test_processing_every_habitat_covers_each_one_once(patched_all):
    """Every dissolved habitat is processed once, in a chain that stops after the last
    one rather than carrying on into the stats tables."""
    launched = [{"METHOD": "download_marine_habitats", "HABITAT": None, "TRIGGER_NEXT": True}]
    steps, processed = [], []

    while launched:
        current = launched.pop(0)
        steps.append(current["METHOD"])
        del patched_all[:]
        main.run_from_payload(current)
        processed += [
            kwargs["habitats"]
            for name, _, kwargs in patched_all
            if name == "process_marine_habitat_geoms"
        ]
        launched.extend(_next_step_payloads(patched_all))

    assert processed == list(HABITAT_PROCESSING_PARAMS)
    assert steps == ["download_marine_habitats"] + ["process_marine_habitat_geoms"] * len(
        HABITAT_PROCESSING_PARAMS
    )


# Tests for functions that directly call download_zip_to_gcs
def _assert_download_zip_call_kwargs(
    call, *, url, bucket_name, blob_name, chunk_size, extra_kwargs=None
):
    """Validate that download_zip_to_gcs was called with ONLY kwargs and expected values."""
    name, args, kwargs = call
    assert name == "download_zip_to_gcs"
    assert args == ()
    assert kwargs.get("url") == url
    assert kwargs.get("bucket_name") == bucket_name
    assert kwargs.get("blob_name") == blob_name  # matches handler param spelling
    assert kwargs.get("chunk_size") == chunk_size
    assert "verbose" in kwargs
    if extra_kwargs:
        for k, v in extra_kwargs.items():
            assert kwargs.get(k) == v


@pytest.mark.parametrize(
    "method, expected, extra",
    [
        pytest.param(
            "download_gadm",
            dict(
                url=lambda m: m.GADM_URL,
                bucket_name=lambda m: m.BUCKET,
                blob_name=lambda m: m.GADM_ZIPFILE_NAME,
                chunk_size=lambda m: m.CHUNK_SIZE,
            ),
            {},  # no extra kwargs for this route
            id="gadm",
        ),
        pytest.param(
            "download_eezs",
            dict(
                url=lambda m: m.MARINE_REGIONS_URL,
                bucket_name=lambda m: m.BUCKET,
                blob_name=lambda m: m.EEZ_PARAMS["zipfile_name"],
                chunk_size=lambda m: m.CHUNK_SIZE,
            ),
            {
                "data": lambda m: m.MARINE_REGIONS_BODY,
                "params": lambda m: m.EEZ_PARAMS,
                "headers": lambda m: m.MARINE_REGIONS_HEADERS,
            },
            id="eezs",
        ),
        pytest.param(
            "download_high_seas",
            dict(
                url=lambda m: m.MARINE_REGIONS_URL,
                bucket_name=lambda m: m.BUCKET,
                blob_name=lambda m: m.HIGH_SEAS_PARAMS["zipfile_name"],
                chunk_size=lambda m: m.CHUNK_SIZE,
            ),
            {
                "data": lambda m: m.MARINE_REGIONS_BODY,
                "params": lambda m: m.HIGH_SEAS_PARAMS,
                "headers": lambda m: m.MARINE_REGIONS_HEADERS,
            },
            id="high_seas",
        ),
        pytest.param(
            "download_eez_land_union",
            dict(
                url=lambda m: m.MARINE_REGIONS_URL,
                bucket_name=lambda m: m.BUCKET,
                blob_name=lambda m: m.EEZ_LAND_UNION_PARAMS["zipfile_name"],
                chunk_size=lambda m: m.CHUNK_SIZE,
            ),
            {
                "data": lambda m: m.MARINE_REGIONS_BODY,
                "params": lambda m: m.EEZ_LAND_UNION_PARAMS,
                "headers": lambda m: m.MARINE_REGIONS_HEADERS,
            },
            id="eez_land_union",
        ),
    ],
)
def test_downloader_zip_routes(patched_all, method, expected, extra):
    """
    Each downloader METHOD must call download_zip_to_gcs keyword-only with the right values.
    Using lambdas defers constant lookup to runtime so imports/fixtures don't break collection.
    """
    resp = main.run_from_payload({"METHOD": method})
    assert resp == ("OK", 200)
    assert len(patched_all) == 1

    call = patched_all[0]
    _assert_download_zip_call_kwargs(
        call,
        url=expected["url"](main),
        bucket_name=expected["bucket_name"](main),
        blob_name=expected["blob_name"](main),
        chunk_size=expected["chunk_size"](main),
        extra_kwargs={k: v(main) for k, v in extra.items()} if extra else None,
    )


def _make_mock_strapi(recorder):
    """
    Build a fake Strapi class that records instantiation and exposes the upsert methods.
    """

    class MockClient:
        def __init__(self):
            recorder["instantiated"] = recorder.get("instantiated", 0) + 1

        # These methods won't be invoked by main; only passed as upload_function.
        # We still provide them to allow isinstance/identity checks.
        def upsert_protection_coverage_stats(self, *a, **k):
            pass

        def upsert_mpaa_protection_level_stats(self, *a, **k):
            pass

        def upsert_fishing_protection_level_stats(self, *a, **k):
            pass

        def upsert_habitat_stats(self, *a, **k):
            pass

    return MockClient


def _patch_upload_stats_to_recorder(monkeypatch, recorder):
    def mock_upload_stats(*, filename, upload_function, verbose=True, **_):
        recorder["filename"] = filename
        recorder["upload_function"] = upload_function
        recorder["verbose"] = verbose
        return ("STATS_OK", 201)

    monkeypatch.setattr(main, "upload_stats", mock_upload_stats, raising=True)


@pytest.mark.parametrize(
    "method, expected_filename_attr, client_method_name",
    [
        (
            "update_protection_coverage_stats",
            "PROTECTION_COVERAGE_FILE_NAME",
            "upsert_protection_coverage_stats",
        ),
        (
            "update_mpaa_protection_level_stats",
            "PROTECTION_LEVEL_FILE_NAME",
            "upsert_mpaa_protection_level_stats",
        ),
        (
            "update_fishing_protection_stats",
            "FISHING_PROTECTION_FILE_NAME",
            "upsert_fishing_protection_level_stats",
        ),
        (
            "update_habitat_protection_stats",
            "HABITAT_PROTECTION_FILE_NAME",
            "upsert_habitat_stats",
        ),
    ],
)
def test_update_stats_routes_instantiate_strapi_and_pass_bound_method(
    monkeypatch, method, expected_filename_attr, client_method_name
):
    """
    Each update_*_stats route should:
      - instantiate Strapi()
      - call upload_stats(filename=<CONST>, upload_function=<client.bound_method>,
        verbose=module.verbose)
      - return whatever upload_stats returns
    """
    recorder = {}

    # Patch Strapi to our fake class
    MockStrapi = _make_mock_strapi(recorder)
    monkeypatch.setattr(main, "Strapi", MockStrapi, raising=True)

    # Patch upload_stats to a recorder
    _patch_upload_stats_to_recorder(monkeypatch, recorder)

    resp = main.run_from_payload({"METHOD": method})
    assert resp == ("STATS_OK", 201)

    # Strapi was instantiated exactly once
    assert recorder.get("instantiated", 0) == 1

    expected_filename = getattr(main, expected_filename_attr)
    assert recorder["filename"] == expected_filename

    upload_fn = recorder["upload_function"]
    assert callable(upload_fn)
    # Method name matches expected
    assert getattr(upload_fn, "__name__", "") == client_method_name
    # Ensure the function is bound (has __self__ set to the MockStrapi instance)
    # this makes sure the API call will be authenticated, since the auth is tied to
    # the class instance
    assert getattr(upload_fn, "__self__", None).__class__ is MockStrapi

    # Verbose propagated from module
    assert recorder["verbose"] is True


# Monthly fan-out
@pytest.fixture
def enqueued_jobs(monkeypatch, call_log):
    """Patch only the two enqueue routes, leaving LONG_RUNNING_TASKS real.

    `patched_all` blanks LONG_RUNNING_TASKS, which is exactly what these tests
    need to exercise, so they patch narrowly instead.
    """
    monkeypatch.setattr(main, "create_task", make_recorder(call_log, "create_task"), raising=True)
    monkeypatch.setattr(
        main, "long_running_tasks", make_recorder(call_log, "long_running_tasks"), raising=True
    )

    def _run():
        main.run_from_payload({"METHOD": "publisher"}, verbose=False)
        return {
            route: [args[0] for name, args, _ in call_log if name == route]
            for route in ("create_task", "long_running_tasks")
        }

    return _run


def test_monthly_publisher_routes_long_running_jobs_to_the_job_runner(enqueued_jobs):
    """Long-running methods must go to a Cloud Run Job, not the task queue."""
    jobs = enqueued_jobs()

    assert {job["METHOD"] for job in jobs["long_running_tasks"]} == {"download_protected_seas"}
    assert {job["METHOD"] for job in jobs["create_task"]} == {"download_mpatlas"}


@pytest.fixture
def chained_jobs(monkeypatch, call_log):
    """Run one method for real and record what it enqueues next.

    Neither existing fixture fits: `enqueued_jobs` leaves the methods unpatched,
    so the step under test would reach the network, while `patched_all` blanks
    LONG_RUNNING_TASKS, which is the routing this needs to exercise. So patch
    the method and the two enqueue routes, and leave LONG_RUNNING_TASKS real.
    """

    def _run(method):
        call_log.clear()
        monkeypatch.setattr(main, method, make_recorder(call_log, method), raising=True)
        monkeypatch.setattr(
            main, "create_task", make_recorder(call_log, "create_task"), raising=True
        )
        monkeypatch.setattr(
            main, "long_running_tasks", make_recorder(call_log, "long_running_tasks"), raising=True
        )
        # Stand in for running as the Cloud Run Job. A long-running method
        # otherwise re-dispatches itself and never reaches its step_list.
        monkeypatch.setenv("RUN_PAYLOAD", "1")

        main.run_from_payload({"METHOD": method, "TRIGGER_NEXT": True}, verbose=False)
        return {
            route: [args[0]["METHOD"] for name, args, _ in call_log if name == route]
            for route in ("create_task", "long_running_tasks")
        }

    return _run


def _all_enqueued(enqueued):
    """Every downstream method, whichever route carried it."""
    return enqueued["create_task"] + enqueued["long_running_tasks"]


def test_chained_pa_download_still_goes_to_the_job_runner(chained_jobs):
    """A long-running job keeps its routing when it is a follow-up step."""
    enqueued = chained_jobs("download_mpatlas")

    assert "download_protected_planet_pas" in enqueued["long_running_tasks"]
    assert "download_protected_planet_pas" not in enqueued["create_task"]


@pytest.mark.parametrize(
    "method",
    ["generate_marine_protection_level_stats_table", "generate_location_minus_fhp_mpa"],
)
def test_pair_file_consumers_are_downstream_of_the_step_that_writes_them(chained_jobs, method):
    """Everything reading the IHO/PA pairs must follow the step that builds them."""
    assert method not in _all_enqueued(chained_jobs("download_mpatlas"))
    assert method in _all_enqueued(chained_jobs("generate_iho_pa_intersections"))


def test_terrestrial_habitat_tiles_follow_the_pa_download(patched_all):
    """The tiles read the terrestrial PAs, so they wait for the step that writes them."""
    main.run_from_payload({"METHOD": "download_protected_planet_pas", "TRIGGER_NEXT": True})

    launched = [payload["METHOD"] for payload in _next_step_payloads(patched_all)]
    assert "generate_terrestrial_habitats_minus_pa" in launched


def test_terrestrial_habitat_tiles_load_the_folder_they_were_written_to(patched_all):
    main.run_from_payload({"METHOD": "generate_terrestrial_habitats_minus_pa"})
    main.run_from_payload({"METHOD": "update_terrestrial_habitats_minus_pa"})

    [generated] = [kw for name, _, kw in patched_all if name == "generate_raster_habitat_tiles"]
    [updated] = [kw for name, _, kw in patched_all if name == "update_cb_raster"]
    assert updated["gcs_dir"] == main.CONSERVATION_BUILDER_HABITAT_TILES_DIR_PATTERN.format(
        habitat=generated["habitat"]
    )
    assert updated["table_name"] == "terrestrial_habitats_minus_pa"


def test_mangrove_tiles_chain_into_their_database_load(patched_all):
    main.run_from_payload({"METHOD": "generate_mangroves_minus_pa", "TRIGGER_NEXT": True})

    assert [payload["METHOD"] for payload in _next_step_payloads(patched_all)] == [
        "update_mangroves_minus_pa"
    ]


def test_mangrove_tiles_load_the_folder_they_were_written_to(patched_all):
    main.run_from_payload({"METHOD": "generate_mangroves_minus_pa"})
    main.run_from_payload({"METHOD": "update_mangroves_minus_pa"})

    [generated] = [kw for name, _, kw in patched_all if name == "generate_raster_habitat_tiles"]
    [updated] = [kw for name, _, kw in patched_all if name == "update_cb_raster"]
    assert updated["gcs_dir"] == main.CONSERVATION_BUILDER_HABITAT_TILES_DIR_PATTERN.format(
        habitat=generated["habitat"]
    )
    assert updated["table_name"] == "mangroves_minus_pa"


def test_climate_resilient_coral_tiles_chain_into_their_database_load(patched_all):
    main.run_from_payload(
        {"METHOD": "generate_climate_resilient_corals_minus_pa", "TRIGGER_NEXT": True}
    )

    assert [payload["METHOD"] for payload in _next_step_payloads(patched_all)] == [
        "update_climate_resilient_corals_minus_pa"
    ]


def test_climate_resilient_coral_tiles_load_the_folder_they_were_written_to(patched_all):
    """Both coral classes share one table, so one load covers other corals too."""
    main.run_from_payload({"METHOD": "generate_climate_resilient_corals_minus_pa"})
    main.run_from_payload({"METHOD": "update_climate_resilient_corals_minus_pa"})

    [generated] = [kw for name, _, kw in patched_all if name == "generate_raster_habitat_tiles"]
    [updated] = [kw for name, _, kw in patched_all if name == "update_cb_raster"]
    assert updated["gcs_dir"] == main.CONSERVATION_BUILDER_HABITAT_TILES_DIR_PATTERN.format(
        habitat=generated["habitat"]
    )
    assert updated["table_name"] == "climate_resilient_corals_minus_pa_v2"


# Non-invoking / generic flows
def test_dry_run_calls_nothing_and_returns_ok(patched_all, monkeypatch):
    """dry_run should print and return OK without calling any target."""
    resp = main.run_from_payload({"METHOD": "dry_run"})
    assert resp == ("OK", 200)
    assert patched_all == []  # no calls made


def test_unknown_method_returns_ok_and_calls_nothing(patched_all):
    """Unknown methods should not call anything; handler still returns OK, 200."""
    resp = main.run_from_payload({"METHOD": "totally_unknown"})
    assert resp == ("OK", 200)
    assert patched_all == []


# Error path
def test_error_bubbles_to_500(monkeypatch, call_log):
    """If any called function raises, handler should catch and return 500."""

    monkeypatch.setattr(
        main,
        "send_slack_alert",
        make_recorder(call_log, "send_slack_alert", return_value={"ok": True}),
        raising=True,
    )

    monkeypatch.setattr(
        main,
        "process_gadm_geoms",
        make_recorder(call_log, "process_gadm_geoms", side_effect=RuntimeError("boom")),
        raising=True,
    )

    resp = main.run_from_payload({"METHOD": "process_gadm", "MAX_RETRIES": 0})
    assert isinstance(resp, tuple)
    body, status = resp
    assert status == 500
    assert "failed after 1 attempts" in body


# ScheduleRetry path
def test_schedule_retry_schedules_task_on_first_attempt(monkeypatch, call_log):
    """ScheduleRetry on attempt 1 should create a delayed Cloud Task."""
    delay_seconds = 86400
    monkeypatch.setattr(
        main,
        "download_mpatlas",
        make_recorder(
            call_log,
            "download_mpatlas",
            side_effect=ScheduleRetry(
                delay_seconds=delay_seconds, max_retries=3, message="not found"
            ),
        ),
        raising=True,
    )
    monkeypatch.setattr(
        main,
        "create_task",
        make_recorder(
            call_log,
            "create_task",
            return_value=MagicMock(name="tasks/retry1"),
        ),
        raising=True,
    )

    resp = main.run_from_payload({"METHOD": "download_mpatlas"})
    assert resp == (f"Retrying in {delay_seconds} seconds", 202)

    # create_task was called with the right delay and incremented attempt
    task_calls = [call for call in call_log if call[0] == "create_task"]
    assert len(task_calls) == 1
    _name, _args, task_kwargs = task_calls[0]
    assert task_kwargs["delay_seconds"] == 86400
    payload = task_kwargs["payload"]
    assert payload["attempt"] == 2
    assert payload["MAX_RETRIES"] == 3


def test_schedule_retry_exhausted_returns_500_and_alerts(monkeypatch, call_log):
    """ScheduleRetry on final attempt should return 500 and send Slack alert."""
    monkeypatch.setattr(
        main,
        "download_mpatlas",
        make_recorder(
            call_log,
            "download_mpatlas",
            side_effect=ScheduleRetry(delay_seconds=86400, max_retries=3, message="not found"),
        ),
        raising=True,
    )
    monkeypatch.setattr(
        main,
        "send_slack_alert",
        make_recorder(call_log, "send_slack_alert", return_value={"ok": True}),
        raising=True,
    )

    # attempt=4 with max_retries=3 means all retries are exhausted
    resp = main.run_from_payload({"METHOD": "download_mpatlas", "attempt": 4})
    body, status = resp
    assert status == 500
    assert "failed after 4 attempts" in body

    # Slack alert was sent
    alert_calls = [call for call in call_log if call[0] == "send_slack_alert"]
    assert len(alert_calls) == 1

    # No retry task was created
    task_calls = [call for call in call_log if call[0] == "create_task"]
    assert len(task_calls) == 0


def test_schedule_retry_does_not_fire_on_success(patched_all):
    """Successful download_mpatlas should return OK, not retry."""
    resp = main.run_from_payload({"METHOD": "download_mpatlas"})
    assert resp == ("OK", 200)

    # No create_task calls (only the download_mpatlas recorder)
    task_calls = [call for call in patched_all if call[0] == "create_task"]
    assert len(task_calls) == 0


def test_schedule_retry_prevents_next_steps(monkeypatch, call_log):
    """When a download raises ScheduleRetry, downstream steps should not run."""
    monkeypatch.setattr(
        main,
        "download_mpatlas",
        make_recorder(
            call_log,
            "download_mpatlas",
            side_effect=ScheduleRetry(delay_seconds=86400, max_retries=3, message="not found"),
        ),
        raising=True,
    )
    monkeypatch.setattr(
        main,
        "create_task",
        make_recorder(
            call_log,
            "create_task",
            return_value=MagicMock(name="tasks/retry1"),
        ),
        raising=True,
    )
    monkeypatch.setattr(
        main,
        "pipe_next_steps",
        make_recorder(call_log, "pipe_next_steps", return_value=None),
        raising=True,
    )

    resp = main.run_from_payload({"METHOD": "download_mpatlas", "TRIGGER_NEXT": True})
    assert resp == (f"Retrying in {86400} seconds", 202)

    # pipe_next_steps was never called
    next_step_calls = [call for call in call_log if call[0] == "pipe_next_steps"]
    assert len(next_step_calls) == 0


def test_eez_land_union_chains_into_the_near_shore_iho_job(patched_all):
    """The buffered marine locations pair the union this step writes with the near-shore
    sea areas, so the two can no longer run as independent siblings: process_near_shore_iho
    builds the combined layer and needs the union already on disk."""
    main.run_from_payload({"METHOD": "process_eez_land_union", "TRIGGER_NEXT": True})

    assert [payload["METHOD"] for payload in _next_step_payloads(patched_all)] == [
        "process_near_shore_iho"
    ]


def test_mangrove_raster_download_keeps_both_copies_and_chains_into_processing(patched_all):
    """The stack lands at the path process_mangrove_raster reads, with an archive copy."""
    main.run_from_payload({"METHOD": "download_mangrove_raster", "TRIGGER_NEXT": True})

    downloads = [
        kwargs for name, _, kwargs in patched_all if name == "download_and_duplicate_zipfile"
    ]
    assert len(downloads) == 1
    assert downloads[0]["url"] == main.MANGROVES_RASTER_URL
    assert downloads[0]["blob_name"] == main.MANGROVES_RASTER_FILE_NAME
    assert downloads[0]["archive_blob_name"] == main.ARCHIVE_MANGROVES_RASTER_FILE_NAME
    assert [payload["METHOD"] for payload in _next_step_payloads(patched_all)] == [
        "process_mangrove_raster"
    ]


@pytest.mark.parametrize(
    "habitat", [habitat for habitat in HABITAT_PROCESSING_PARAMS if habitat != "mangroves"]
)
def test_each_habitat_has_its_own_minus_pa_method(patched_all, habitat):
    """One method per habitat, each dispatching only its own key, so a Workflow can fan
    them out unchanged. Everything else is defaulted inside
    generate_marine_habitat_minus_pa."""
    resp = main.run_from_payload({"METHOD": f"generate_{habitat.replace('-', '_')}_minus_pa"})

    assert resp == ("OK", 200)

    generated = [
        kwargs for name, _, kwargs in patched_all if name == "generate_marine_habitat_minus_pa"
    ]
    assert len(generated) == 1
    assert generated[0]["habitat"] == habitat


def test_only_the_buffered_case_asks_for_the_buffer(patched_all):
    """Both cases call the same method. The unbuffered one writes the pairs the coverage
    stats measure a sea's protected area with, which a near-shore join would overstate,
    and those have to stay clipped to the sea they are measured against."""
    main.run_from_payload({"METHOD": "generate_iho_pa_intersections"})
    main.run_from_payload({"METHOD": "generate_buffered_iho_pa_intersections"})

    assert [
        (kwargs.get("buffer", False), kwargs.get("clip", True))
        for name, _, kwargs in patched_all
        if name == "generate_iho_pa_intersections"
    ] == [(False, True), (True, False)]


def test_buffered_iho_pa_intersections_launches_every_habitat_minus_pa_job(patched_all):
    """The habitat jobs read the PAs keyed to the near-shore sea areas, which only the
    buffered run writes, so they hang off it rather than off the unbuffered step."""
    main.run_from_payload(
        {"METHOD": "generate_buffered_iho_pa_intersections", "TRIGGER_NEXT": True}
    )

    launched = [payload["METHOD"] for payload in _next_step_payloads(patched_all)]

    assert [
        f"generate_{habitat.replace('-', '_')}_minus_pa" for habitat in HABITAT_PROCESSING_PARAMS
    ] + ["generate_climate_resilient_corals_minus_pa"] == [
        method for method in launched if method.endswith("_minus_pa") and "location" not in method
    ]


@pytest.mark.parametrize(
    ("method", "habitat", "layer_name", "output_blob"),
    [
        ("update_mangroves_tileset", "mangroves", "mangroves", "mangroves.pmtiles"),
        ("update_seagrasses_tileset", "seagrasses", "seagrasses", "seagrasses.pmtiles"),
    ],
)
def test_habitat_tileset_methods_publish_their_habitat(
    patched_all, method, habitat, layer_name, output_blob
):
    resp = main.run_from_payload({"METHOD": method})

    assert resp == ("OK", 200)
    [(name, _, kwargs)] = patched_all
    assert name == "create_and_update_marine_habitat_tileset"
    assert kwargs["habitat"] == habitat
    assert kwargs["layer_name"] == layer_name
    assert kwargs["output_blob"] == output_blob
    assert kwargs["method"] == method
