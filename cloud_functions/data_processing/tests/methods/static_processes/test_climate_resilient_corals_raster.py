import shutil

import numpy as np
import pytest
import rasterio
from rasterio.crs import CRS
from rasterio.transform import from_origin

import src.methods.static_processes.climate_resilient_corals_raster as corals_raster
from src.core.params import CLIMATE_RESILIENT_CORALS_RASTER_PATH
from src.methods.static_processes.climate_resilient_corals_raster import (
    NODATA,
    build_climate_resilient_corals_raster,
)
from src.utils.geo import compute_pixel_area_map_km2

SIZE = 1200  # about three 512-pixel blocks a side once warped
PIXEL_M = 250.0


@pytest.fixture
def mock_source(tmp_path):
    path = tmp_path / "corals_source.tif"
    values = np.full((SIZE, SIZE), np.nan, dtype="float32")
    values[10:60, 10:60] = 1
    values[1000:1080, 1050:1150] = 0
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=SIZE,
        height=SIZE,
        count=1,
        dtype="float32",
        transform=from_origin(-8_900_000, 2_000_000, PIXEL_M, PIXEL_M),
        nodata=np.nan,
    ) as dst:
        dst.write(values, 1)
    return path, values


def _class_areas_km2(values, transform, crs):
    pixel_areas = compute_pixel_area_map_km2(transform, values.shape[1], values.shape[0], crs)
    return {value: pixel_areas[values == value].sum() for value in (0, 1)}


def test_writes_8_bit_lon_lat_pixels(tmp_path, mock_source):
    source_path, _ = mock_source
    out_path = tmp_path / "corals.tif"

    build_climate_resilient_corals_raster(str(source_path), str(out_path))

    with rasterio.open(out_path) as out:
        assert out.count == 1
        assert out.dtypes == ("uint8",)
        assert out.nodata == NODATA
        assert out.crs == CRS.from_epsg(4326)
        assert set(np.unique(out.read(1))) == {0, 1, NODATA}


def test_each_class_keeps_its_area(tmp_path, mock_source):
    """Nearest neighbor keeps each pixel's class, so warping moves each class's area by
    no more than the resampling along its edges."""
    source_path, values = mock_source
    out_path = tmp_path / "corals.tif"

    build_climate_resilient_corals_raster(str(source_path), str(out_path))

    with rasterio.open(source_path) as src:
        expected = _class_areas_km2(values, src.transform, CRS.from_epsg(3857))
    with rasterio.open(out_path) as out:
        actual = _class_areas_km2(out.read(1), out.transform, out.crs)
    assert actual == pytest.approx(expected, rel=0.05)


def test_leaves_blocks_without_coral_unwritten(tmp_path, mock_source):
    source_path, _ = mock_source
    out_path = tmp_path / "corals.tif"

    build_climate_resilient_corals_raster(str(source_path), str(out_path))

    with rasterio.open(out_path) as out:
        pixels = out.read(1)
        blocks = [
            (row, col) for row in range(0, out.height, 512) for col in range(0, out.width, 512)
        ]
        written = {
            (row, col)
            for row, col in blocks
            if out.get_tag_item(f"BLOCK_OFFSET_{col // 512}_{row // 512}", "TIFF", bidx=1)
        }
    holding_coral = {
        (row, col)
        for row, col in blocks
        if (pixels[row : row + 512, col : col + 512] != NODATA).any()
    }
    assert written == holding_coral
    assert len(written) < len(blocks)


def test_rejects_values_that_are_not_a_class(tmp_path, mock_source):
    source_path, values = mock_source
    with rasterio.open(source_path, "r+") as dst:
        values[600, 600] = 2
        dst.write(values, 1)

    with pytest.raises(ValueError, match="values outside 0–1"):
        build_climate_resilient_corals_raster(str(source_path), str(tmp_path / "corals.tif"))


def test_process_uploads_to_the_path_the_tiles_read(tmp_path, monkeypatch, mock_source):
    source_path, _ = mock_source
    uploads = {}

    def mock_download(bucket, blob_name, destination, verbose=True):
        shutil.copy(source_path, destination)

    def mock_upload(bucket, file_name, blob_name):
        uploaded = tmp_path / "uploaded.tif"
        shutil.copy(file_name, uploaded)
        uploads[blob_name] = uploaded

    monkeypatch.setattr(corals_raster, "download_file_from_gcs", mock_download)
    monkeypatch.setattr(corals_raster, "upload_file_to_gcs", mock_upload)

    corals_raster.process_climate_resilient_corals_raster(bucket="mock-bucket", verbose=False)

    assert list(uploads) == [CLIMATE_RESILIENT_CORALS_RASTER_PATH]
    with rasterio.open(uploads[CLIMATE_RESILIENT_CORALS_RASTER_PATH]) as out:
        assert out.crs == CRS.from_epsg(4326)
