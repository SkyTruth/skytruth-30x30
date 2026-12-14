import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point

import src.methods.generate_static_tables as gen_static_tbl


# Fixtures to stub in data
@pytest.fixture
def crs():
    return "EPSG:4326"


@pytest.fixture
def mock_gadm_gdf(crs):
    """
    Minimal terrestrial frame
    """
    return gpd.GeoDataFrame(
        {
            "location": ["USA", "MEX"],
            "COUNTRY": ["United States", "Mexico"],
            "geometry": [
                Point(-100, 40).buffer(2.0),
                Point(-102, 22).buffer(1.5),
            ],
        },
        crs=crs,
    )


@pytest.fixture
def mock_iho_seas_gdf(crs):
    """
    Minimal bodies of water frame
    """
    return gpd.GeoDataFrame(
        {
            "NAME": ["Gulf of Mexico", "Caribbean Sea", "Aegean Sea", "Mediterranean Region"],
            "ID": ["26", "27", "4", None],
            "Longitude": ["-90.37958525236", "-74.67801130419", "25.0", "18.0"],
            "Latitude": ["24.94231562654", "15.31030445709", "38.5", "38.0"],
            "min_X": ["-98.05392181844", "-89.41292977359", "22.5", "-5.6"],
            "min_Y": ["17.40680801848", "7.70979893208", "35.0", "30.0"],
            "max_X": ["-80.43304073784", "-59.42160093753", "28.3", "42.0"],
            "max_Y": ["31.46484375034", "22.70652472953", "41.0", "47.0"],
            "area": ["1566759", "2852792", "214000", "2970000"],
            "MRGID": ["4288", "4287", "3315", "MEDI"],
            "geometry": [
                Point(-90.37958525236, 24.94231562654).buffer(2.0),
                Point(-74.67801130419, 15.31030445709).buffer(1.5),
                Point(25.0, 38.5).buffer(1.0),
                Point(18.0, 38.0).buffer(5.0),
            ],
        },
        crs=crs,
    )


@pytest.fixture
def mock_related_countries_map():
    """
    Minimal related_countries mock
    """
    return {
        "USA*": ["USA", "PRI"],
        "MEX*": ["MEX"],
        "USA": ["USA"],
    }


@pytest.fixture
def mock_regions_map():
    """
    Minimal regions map mock
    """
    return {
        "NA": ["USA", "MEX"],  # North America region
    }


@pytest.fixture
def mock_national_targets_df():
    """
    Minimal national targets table keyed by location code. Values are strings and blanks are
    empty strings, matching how read_dataframe parses a CSV with keep_default_na=False.
    """
    return pd.DataFrame(
        {
            "Iso Code": ["USA", "MEX", "ZZZ", "FRA", "CAN", "PER"],
            # MEX is fractional, so the locations table has to round it
            "% Marine Target": ["30", "49.6", "30", "", "60", "30"],
            # PER has targets but no dates to reach them by
            "Marine By Year": ["2030", "2025", "2030", "", "2040", ""],
            "Marine Confidence": ["High", "High", "High", "High", "Low", "High"],
            "% Terrestrial Target": ["30", "", "30", "30", "30", "25"],
            "Terrestrial By Year": ["2030", "", "2030", "2030", "2030", ""],
            "Terrestrial Confidence": ["High", "High", "High", "High", "High", "High"],
            "ORT Record": ["CBD NBSAP", "", "CBD NBSAP", "CBD NBSAP", "CBD NBSAP", "CBD NBSAP"],
        }
    )


@pytest.fixture
def upload_recorder():
    """
    Record uploads so tests can assert the target blob name and the resulting dataframe shape.
    """
    calls = []

    def _upload_dataframe(*, bucket_name, df, destination_blob_name, **_):
        assert isinstance(df, (pd.DataFrame, gpd.GeoDataFrame))
        calls.append(
            {
                "bucket_name": bucket_name,
                "destination_blob_name": destination_blob_name,
                "df": df.copy(),
            }
        )

    return calls, _upload_dataframe


# Mocks to patch in for functions and pas the fixtures
def _mock_read_json_df(mock_eez_by_loc_gdf, mock_gadm_gdf, eez_suffix, gadm_suffix):
    """
    Return the right GeoDataFrame based on the filename the function asks for.
    We detect which one by the suffix (tolerance is part of the suffix).
    """

    def _read_json_df(*, bucket_name, filename, verbose=True):
        if filename.endswith(eez_suffix):
            return mock_eez_by_loc_gdf.copy()
        if filename.endswith(gadm_suffix):
            return mock_gadm_gdf.copy()
        raise AssertionError(f"Unexpected filename: {filename}")

    return _read_json_df


def _mock_load_iho_regions(mock_iho_seas_gdf):
    """
    Return the IHO Seas GeoDataFrame
    """

    def _load_iho_regions():
        return mock_iho_seas_gdf.copy()

    return _load_iho_regions


def _mock_read_json_from_gcs(mock_related_countries_map, mock_regions_map):
    def _reader(*, bucket_name, filename, verbose=True):
        if filename == gen_static_tbl.RELATED_COUNTRIES_FILE_NAME:
            return mock_related_countries_map
        if filename == gen_static_tbl.REGIONS_FILE_NAME:
            return mock_regions_map
        raise AssertionError(f"Unexpected JSON filename: {filename}")

    return _reader


def _mock_read_dataframe(mock_locs_translations_df, mock_national_targets_df):
    def _reader(*, bucket_name, filename, verbose=True):
        if filename == gen_static_tbl.LOCATIONS_TRANSLATED_FILE_NAME:
            return mock_locs_translations_df.copy()
        if filename == gen_static_tbl.NATIONAL_TARGETS_FILE_NAME:
            return mock_national_targets_df.copy()
        raise AssertionError(f"Unexpected CSV filename: {filename}")

    return _reader


def test__as_list_happy_cases():
    assert gen_static_tbl._as_list([1, 2]) == [1, 2]
    assert gen_static_tbl._as_list(None) == []
    assert gen_static_tbl._as_list(float("nan")) == []
    assert gen_static_tbl._as_list("USA") == ["USA"]


def test__add_default_types():
    assert gen_static_tbl._add_default_types({"location": "USA"}) == "country"
    assert gen_static_tbl._add_default_types({"location": "ABNJ"}) == "highseas"


def test__add_translations_adds_names_and_keeps_code_column(mock_locs_translations_df):
    out = gen_static_tbl._add_translations(
        gpd.GeoDataFrame({"GID_0": ["USA", "MEX"]}), mock_locs_translations_df
    )

    assert "code" in out.columns
    assert {"name", "name_es", "name_fr", "name_pt"}.issubset(out.columns)
    assert set(out["code"]) == {"USA", "MEX"}


def test__add_groups_creates_group_rows_and_updates_member_lists(crs):
    base = gpd.GeoDataFrame(
        {
            "GID_0": ["ABC", "DEF", "HIG"],
            "geometry": [Point(0, 0).buffer(1), Point(2, 0).buffer(1), Point(4, 0).buffer(1)],
        },
        crs=crs,
    )
    groups = {"AF": ["ABC", "DEF"], "SA": ["HIG"]}

    out = gen_static_tbl._add_groups(base, groups, "region")

    assert {"AF", "SA"}.issubset(set(out["GID_0"]))

    row_af = out[out["GID_0"] == "AF"].iloc[0]
    assert row_af["type"] == "region"
    assert row_af["members"] == ["ABC", "DEF"]
    assert row_af.geometry is not None

    # Member rows received 'groups' lists with the region code
    assert out.loc[out["GID_0"] == "ABC", "groups"].iloc[0] == ["AF"]
    assert out.loc[out["GID_0"] == "HIG", "groups"].iloc[0] == ["SA"]


def test_process_national_targets(monkeypatch, mock_locs_translations_df, mock_national_targets_df):
    monkeypatch.setattr(
        gen_static_tbl,
        "read_dataframe",
        _mock_read_dataframe(mock_locs_translations_df, mock_national_targets_df),
        raising=True,
    )

    out = gen_static_tbl.process_national_targets(bucket="test-bucket", verbose=False).set_index(
        "code"
    )

    assert all(str(out[col].dtype) == "Float64" for col in out.columns if col.endswith("target"))
    assert all(str(out[col].dtype) == "Float64" for col in out.columns if col.endswith("year"))

    assert (out.loc["USA", "marine_target"], out.loc["USA", "marine_target_year"]) == (30, 2030)

    # Fractional targets are kept as published here; rounding happens in the locations table
    assert out.loc["MEX", "marine_target"] == 49.6

    # A target the review was not confident in is discarded along with its year, but the row
    # stays because its terrestrial target survived
    assert pd.isna(out.loc["CAN", "marine_target"])
    assert pd.isna(out.loc["CAN", "marine_target_year"])
    assert out.loc["CAN", "terrestrial_target"] == 30

    # PER's targets both lack a date, so nothing is left and the row is dropped entirely
    assert "PER" not in out.index

    # Blank cells stay missing rather than becoming zeros
    assert pd.isna(out.loc["FRA", "marine_target"])
    assert out.loc["FRA", "terrestrial_target"] == 30

    # The global target is hardcoded, since the CBD file has no row for it
    assert (out.loc["GLOB", "marine_target"], out.loc["GLOB", "marine_target_year"]) == (30, 2030)
    assert (out.loc["GLOB", "terrestrial_target"], out.loc["GLOB", "terrestrial_target_year"]) == (
        30,
        2030,
    )
    assert out.loc["GLOB", "ort_record"].startswith("https://www.cbd.int/")

    # The backing record is kept as text rather than coerced away with the numeric columns
    assert out.loc["USA", "ort_record"] == "CBD NBSAP"
    assert pd.isna(out.loc["MEX", "ort_record"])


def test_generate_locations_table_happy(
    monkeypatch,
    mock_eez_by_loc_gdf,
    mock_gadm_gdf,
    mock_iho_seas_gdf,
    mock_related_countries_map,
    mock_regions_map,
    mock_locs_translations_df,
    mock_national_targets_df,
    upload_recorder,
):
    calls, upload_mock = upload_recorder

    # Fix the tolerance so the code resolves eez/gadm filenames deterministically
    tolerance = 0.1

    # The filenames the function will compute internally
    eez_suffix = gen_static_tbl.EEZ_FILE_NAME.replace(".geojson", "_0.1.geojson")
    gadm_suffix = gen_static_tbl.GADM_FILE_NAME.replace(".geojson", "_0.1.geojson")

    # Patch I/O internal bu imported helpers
    monkeypatch.setattr(
        gen_static_tbl,
        "read_json_df",
        _mock_read_json_df(mock_eez_by_loc_gdf, mock_gadm_gdf, eez_suffix, gadm_suffix),
        raising=True,
    )
    monkeypatch.setattr(
        gen_static_tbl,
        "load_iho_regions",
        _mock_load_iho_regions(mock_iho_seas_gdf),
        raising=True,
    )
    monkeypatch.setattr(
        gen_static_tbl,
        "read_json_from_gcs",
        _mock_read_json_from_gcs(mock_related_countries_map, mock_regions_map),
        raising=True,
    )
    monkeypatch.setattr(
        gen_static_tbl,
        "read_dataframe",
        _mock_read_dataframe(mock_locs_translations_df, mock_national_targets_df),
        raising=True,
    )
    monkeypatch.setattr(gen_static_tbl, "upload_dataframe", upload_mock, raising=True)

    # Patch the helpers that do work with geometries to keep it fast and deterministic
    monkeypatch.setattr(
        gen_static_tbl, "get_area_km2", lambda geom: 123.4, raising=True
    )  # -> rounds to 123
    monkeypatch.setattr(
        gen_static_tbl, "round_to_list", lambda s: [round(x, 5) for x in s], raising=True
    )

    gen_static_tbl.generate_locations_table(
        output_file_name="locations.csv",
        bucket="test-bucket",
        tolerance=tolerance,
        verbose=False,
    )

    assert len(calls) == 1
    uploaded = calls[0]
    assert uploaded["bucket_name"] == "test-bucket"
    assert uploaded["destination_blob_name"] == "locations.csv"

    df = uploaded["df"]

    assert {"code", "name", "name_es", "name_fr", "name_pt"}.issubset(df.columns)
    assert {
        "marine_bounds",
        "terrestrial_bounds",
        "total_marine_area",
        "total_terrestrial_area",
        "has_shared_marine_area",
    }.issubset(df.columns)

    # Totals were rounded and cast to nullable integers
    assert str(df["total_terrestrial_area"].dtype) == "Int64"
    assert str(df["total_marine_area"].dtype) == "Int64"

    # Required fields that are present in eez and not gadm so could get lost after merger
    assert df["total_marine_area"].isna().sum() == 0
    assert df["has_shared_marine_area"].isna().sum() == 0

    # make sure regions and soverign roll ups made it in
    assert any(code in set(df["code"].astype(str)) for code in ["NA", "USA*", "MEX*"])

    # Make sure Gulf of Mexico IHO Sea Area made it in
    assert (
        (df["name"] == "Gulf of Mexico")
        & (df["code"].astype(str) == "4288")
        & (df["type"] == "sea")
    ).any()

    seas = df[df["type"] == "sea"].set_index("code")
    assert seas.loc["4288", "marine_bounds"] == [-98.05392, 17.40681, -80.43304, 31.46484]

    # Member seas and the stitched Mediterranean Region point at each other
    assert seas.loc["3315", "groups"] == ["MEDI"]
    assert "3315" in seas.loc["MEDI", "members"]

    # Every target column reaches the locations table; narrowing to what Strapi accepts is
    # upload_locations' job
    assert {
        "marine_target",
        "marine_target_year",
        "terrestrial_target",
        "terrestrial_target_year",
        "ort_record",
    }.issubset(df.columns)

    usa = df[df["code"] == "USA"].iloc[0]
    assert (usa["marine_target"], usa["marine_target_year"]) == (30, 2030)

    # Fractional targets are kept as published; rounding happens at upload
    mex = df[df["code"] == "MEX"].iloc[0]
    assert (mex["marine_target"], mex["marine_target_year"]) == (49.6, 2025)

    # Locations absent from the targets file are left unset
    assert pd.isna(df.loc[df["code"].astype(str) == "4288", "marine_target"].iloc[0])

    # A target for an unknown code does not add a location
    assert "ZZZ" not in set(df["code"].astype(str))


def test_generate_locations_table_read_failure(
    monkeypatch,
    mock_gadm_gdf,
    mock_iho_seas_gdf,
    mock_related_countries_map,
    mock_regions_map,
    mock_locs_translations_df,
    mock_national_targets_df,
    upload_recorder,
):
    calls, upload_mock = upload_recorder

    tolerance = 0.1

    eez_suffix = gen_static_tbl.EEZ_FILE_NAME.replace(".geojson", "_0.1.geojson")

    # Fail when attempting to load the EEZ file
    def failing_read_json_df(*, bucket_name, filename, verbose=True):
        if filename.endswith(eez_suffix):
            raise RuntimeError("EEZ load failed")
        return mock_gadm_gdf.copy()

    monkeypatch.setattr(gen_static_tbl, "read_json_df", failing_read_json_df, raising=True)
    # Stubbed even though the EEZ read fails first, so a reordering can't reach the network.
    monkeypatch.setattr(
        gen_static_tbl,
        "load_iho_regions",
        _mock_load_iho_regions(mock_iho_seas_gdf),
        raising=True,
    )
    monkeypatch.setattr(
        gen_static_tbl,
        "read_json_from_gcs",
        _mock_read_json_from_gcs(mock_related_countries_map, mock_regions_map),
        raising=True,
    )
    monkeypatch.setattr(
        gen_static_tbl,
        "read_dataframe",
        _mock_read_dataframe(mock_locs_translations_df, mock_national_targets_df),
        raising=True,
    )
    monkeypatch.setattr(gen_static_tbl, "upload_dataframe", upload_mock, raising=True)
    monkeypatch.setattr(gen_static_tbl, "get_area_km2", lambda geom: 1.0, raising=True)
    monkeypatch.setattr(gen_static_tbl, "round_to_list", lambda s: list(s), raising=True)

    with pytest.raises(RuntimeError, match="EEZ load failed"):
        gen_static_tbl.generate_locations_table(
            bucket="test-bucket", tolerance=tolerance, verbose=False
        )

    assert calls == []
