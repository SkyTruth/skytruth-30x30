import struct
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

import src.core.raster_pa_stats as raster_pa_stats
import src.methods.subtract_geometries.raster_habitat as raster_habitat


@pytest.fixture
def mock_raster(tmp_path):
    """A 40x40 EPSG:3857 raster of 1 km pixels, nodata 255.

    Two 100-pixel blocks, one per class, plus a stray class-1 pixel outside the
    country below so the country clip has something to exclude.
    """
    path = tmp_path / "corals.tif"
    data = np.full((40, 40), 255, dtype="uint8")
    data[5:15, 5:15] = 1
    data[20:30, 20:30] = 0
    data[32, 32] = 1

    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=40,
        width=40,
        count=1,
        dtype="uint8",
        crs="EPSG:3857",
        transform=from_origin(0, 1_000_000, 1000.0, 1000.0),
        nodata=255,
    ) as dst:
        dst.write(data, 1)

    return str(path)


def _country(code, geom_3857):
    return gpd.GeoDataFrame({"location": [code]}, geometry=[geom_3857], crs="EPSG:3857").to_crs(
        "EPSG:4326"
    )


@pytest.fixture
def mock_raster_country():
    """Covers both class blocks but stops short of the stray pixel at [32, 32]."""
    return _country("AAA", box(0, 1_000_000 - 32_000, 32_000, 1_000_000))


@pytest.fixture
def mock_raster_pa():
    """Covers the left half of the class-1 block: 50 of its 100 pixels."""
    return gpd.GeoDataFrame(
        geometry=[box(0, 1_000_000 - 15_000, 10_000, 1_000_000 - 5_000)], crs="EPSG:3857"
    ).to_crs("EPSG:4326")


@pytest.fixture
def no_pas():
    return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")


# --- raster tiles -------------------------------------------------------------------

TILE_PX = 16
CHUNK_PX = 32
WKB_HEADER = "<BHHddddddiHH"


def _decode_tile(wkb):
    """Reads back the header fields and pixels of one PostGIS raster WKB tile."""
    fields = struct.unpack_from(WKB_HEADER, wkb)
    flags, nodata = struct.unpack_from("<BB", wkb, struct.calcsize(WKB_HEADER))
    width, height = fields[-2], fields[-1]
    pixels = np.frombuffer(wkb, dtype="uint8", offset=struct.calcsize(WKB_HEADER) + 2)
    return fields, flags, nodata, pixels.reshape(height, width)


def _tiles(country, pas, raster):
    out_path = Path(raster).parent / "tiles.parquet"
    n_tiles = raster_habitat.process_location_raster_tiles(
        country, pas, raster, out_path, tile_size_pixels=TILE_PX, chunk_size_pixels=CHUNK_PX
    )
    tiles = pd.read_parquet(out_path)
    assert len(tiles) == n_tiles
    return tiles


def _pixel_counts(tiles):
    values = np.concatenate([_decode_tile(wkb)[3].ravel() for wkb in tiles["rast"]])
    return dict(zip(*np.unique(values, return_counts=True), strict=True))


def test_tile_wkb_follows_the_postgis_raster_layout():
    pixels = np.arange(6, dtype="uint8").reshape(2, 3)
    transform = from_origin(10.0, 20.0, 0.5, 0.25)

    fields, flags, nodata, decoded = _decode_tile(
        raster_habitat.raster_tile_wkb(pixels, transform, 4326, 0)
    )

    assert fields == (1, 0, 1, 0.5, -0.25, 10.0, 20.0, 0.0, 0.0, 4326, 3, 2)
    assert flags == raster_habitat.PT_8BUI | raster_habitat.BAND_HAS_NODATA
    assert nodata == 0
    np.testing.assert_array_equal(decoded, pixels)


def test_protected_and_outside_pixels_become_nodata(
    mock_raster, mock_raster_country, mock_raster_pa
):
    """Class 1 keeps the 50 unprotected pixels of its block and loses the stray pixel
    outside the country; class 0 keeps all 100."""
    counts = _pixel_counts(_tiles(mock_raster_country, mock_raster_pa, mock_raster))

    assert counts[1] == 50
    assert counts[0] == 100


def test_each_tile_carries_its_pixel_count_per_class(
    mock_raster, mock_raster_country, mock_raster_pa
):
    """The counts match the tile's pixels, nodata aside."""
    tiles = _tiles(mock_raster_country, mock_raster_pa, mock_raster)

    for wkb, values, counts in zip(
        tiles["rast"], tiles["class_values"], tiles["class_counts"], strict=True
    ):
        _, _, nodata, pixels = _decode_tile(wkb)
        present, present_counts = np.unique(pixels[pixels != nodata], return_counts=True)
        assert list(values) == present.tolist()
        assert list(counts) == present_counts.tolist()


def test_class_zero_is_counted_when_it_is_not_nodata(
    mock_raster, mock_raster_country, mock_raster_pa
):
    """Other corals are pixel value 0, with nodata 255."""
    tiles = _tiles(mock_raster_country, mock_raster_pa, mock_raster)

    totals = {}
    for values, counts in zip(tiles["class_values"], tiles["class_counts"], strict=True):
        for value, count in zip(values, counts, strict=True):
            totals[value] = totals.get(value, 0) + count
    assert totals == {0: 100, 1: 50}


def test_tiles_holding_only_nodata_are_dropped(mock_raster, mock_raster_country, no_pas):
    """Of the four 16-pixel tiles over the country, only the two holding a class block
    have any habitat."""
    tiles = _tiles(mock_raster_country, no_pas, mock_raster)

    assert len(tiles) == 2


def test_tiles_are_written_one_row_group_per_chunk(
    mock_raster, mock_raster_country, no_pas, tmp_path
):
    """The two class blocks fall in different 16-pixel chunks, so each chunk's tiles
    reach the file on their own and are never all held in memory together."""
    out_path = tmp_path / "tiles.parquet"

    raster_habitat.process_location_raster_tiles(
        mock_raster_country, no_pas, mock_raster, out_path, TILE_PX, chunk_size_pixels=16
    )

    assert pq.ParquetFile(out_path).num_row_groups == 2


def test_chunks_holding_only_nodata_are_not_rasterised(
    mock_raster, mock_raster_country, mock_raster_pa, tmp_path, monkeypatch
):
    """Of the four 16-pixel chunks over the country, only the two holding a class block
    have any pixels, so the location and PAs are rasterised over those two alone."""
    rasterised = []
    original_rasterize = raster_pa_stats.rasterize

    def mock_rasterize(shapes, out_shape, transform, **kwargs):
        rasterised.append(transform)
        return original_rasterize(shapes, out_shape=out_shape, transform=transform, **kwargs)

    monkeypatch.setattr(raster_pa_stats, "rasterize", mock_rasterize)

    raster_habitat.process_location_raster_tiles(
        mock_raster_country,
        mock_raster_pa,
        mock_raster,
        tmp_path / "tiles.parquet",
        TILE_PX,
        chunk_size_pixels=16,
    )

    assert len(set(rasterised)) == 2


def test_a_location_outside_the_raster_has_no_tiles(mock_raster, no_pas):
    far = _country("BBB", box(5_000_000, 5_000_000, 5_010_000, 5_010_000))

    tiles = _tiles(far, no_pas, mock_raster)

    assert tiles.empty
    assert list(tiles.columns) == ["location", "rast", "class_values", "class_counts"]


@pytest.fixture
def tiles_job_mocks(monkeypatch, tmp_path, mock_raster, mock_raster_country, mock_raster_pa):
    """Serve the job's locations and PAs through read_geo_df, and capture its file
    uploads and stale-file cleanup instead of running them."""
    monkeypatch.chdir(tmp_path)

    locations = pd.concat(
        [mock_raster_country, _country("BBB", box(5_000_000, 5_000_000, 5_010_000, 5_010_000))],
        ignore_index=True,
    )
    pas = mock_raster_pa.assign(ISO3="AAA", STATUS="Designated", DESIG_ENG="Marine Park", PA_DEF=1)
    reads = {
        "locations_0.001.parquet": gpd.GeoDataFrame(locations, crs="EPSG:4326"),
        "pas_0.001.parquet": pas,
    }
    uploads = {}
    cleanups = []

    monkeypatch.setattr(raster_habitat, "download_file_from_gcs", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        raster_habitat,
        "read_geo_df",
        lambda bucket_name, filename, verbose=True: reads[filename].copy(),
    )
    monkeypatch.setattr(
        raster_habitat,
        "upload_file_to_gcs",
        lambda bucket, file_name, blob_name, **_: uploads.__setitem__(
            blob_name, pd.read_parquet(file_name)
        ),
    )
    monkeypatch.setattr(
        raster_habitat,
        "delete_stale_blobs",
        lambda bucket_name, prefix, current, **_: cleanups.append((prefix, current)),
    )
    return uploads, cleanups


def _run_tiles_job():
    return raster_habitat.generate_raster_habitat_tiles(
        habitat="terrestrial-habitats",
        raster_file_name="raw/corals.tif",
        total_area_file="locations.parquet",
        pa_file="pas.parquet",
        tolerance=0.001,
        bucket="mock-bucket",
        n_jobs=1,
        verbose=False,
    )


def test_each_location_with_habitat_gets_a_file(tiles_job_mocks):
    """BBB lies outside the raster, so it gets no file."""
    uploads, _ = tiles_job_mocks

    _run_tiles_job()

    assert set(uploads) == {"conservation_builder/terrestrial-habitats_minus_pa_tiles/AAA.parquet"}


def test_stale_files_are_cleared_against_this_runs_files(tiles_job_mocks):
    """Anything else in the live folder, such as BBB's file from an earlier run, would
    otherwise still be loaded."""
    _, cleanups = tiles_job_mocks

    written = _run_tiles_job()

    assert cleanups == [("conservation_builder/terrestrial-habitats_minus_pa_tiles/", written)]
    assert written == {"conservation_builder/terrestrial-habitats_minus_pa_tiles/AAA.parquet"}
