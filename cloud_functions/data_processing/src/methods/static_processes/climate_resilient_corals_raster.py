import tempfile
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject, transform_bounds
from rasterio.windows import Window, from_bounds

from src.core.params import (
    BUCKET,
    CLIMATE_RES_CORAL_SOURCE_FILE,
    CLIMATE_RESILIENT_CORALS_HABITATS,
    CLIMATE_RESILIENT_CORALS_RASTER_PATH,
)
from src.utils.gcp import download_file_from_gcs, upload_file_to_gcs
from src.utils.logger import Logger

logger = Logger()

SOURCE_CRS = "EPSG:3857"
TARGET_CRS = "EPSG:4326"
NODATA = 255
BLOCK_SIZE = 512


def build_climate_resilient_corals_raster(
    src_path: str,
    out_path: str,
    n_classes: int = len(CLIMATE_RESILIENT_CORALS_HABITATS),
) -> None:
    """
    Converts the climate-resilient corals raster to uint8 in EPSG:4326.

    The source is a float32 Web Mercator raster with 0 for other corals, 1 for
    climate-resilient corals and NaN elsewhere. NaN becomes NODATA, pixels are resampled
    by nearest neighbor, and only blocks holding coral are written.

    Parameters
    ----------
    src_path : str
        Local path to the source raster.
    out_path : str
        Local path of the GeoTIFF to write.
    n_classes : int
        Number of classes in the source, as 0 to n_classes - 1.
    """
    with rasterio.open(src_path) as src:
        transform, width, height = calculate_default_transform(
            SOURCE_CRS, TARGET_CRS, src.width, src.height, *src.bounds
        )
        profile = {
            "driver": "GTiff",
            "width": width,
            "height": height,
            "count": 1,
            "dtype": "uint8",
            "crs": TARGET_CRS,
            "transform": transform,
            "nodata": NODATA,
            "tiled": True,
            "blockxsize": BLOCK_SIZE,
            "blockysize": BLOCK_SIZE,
            "compress": "deflate",
            "predictor": 2,
            "sparse_ok": True,
            "bigtiff": "yes",
        }
        source_extent = Window(0, 0, src.width, src.height)

        with rasterio.open(out_path, "w", **profile) as dst:
            # The source is stored in one-row strips, so read it in full-width bands
            for row in range(0, height, BLOCK_SIZE):
                band = Window(0, row, width, min(BLOCK_SIZE, height - row))

                bounds = transform_bounds(TARGET_CRS, SOURCE_CRS, *dst.window_bounds(band))
                rows = from_bounds(*bounds, src.transform).round_offsets().round_lengths()
                source_window = Window(
                    0, rows.row_off - 1, src.width, rows.height + 2
                ).intersection(source_extent)

                values = src.read(1, window=source_window)
                is_coral = ~np.isnan(values)
                if not is_coral.any():
                    continue

                unexpected = np.setdiff1d(np.unique(values[is_coral]), np.arange(n_classes))
                if unexpected.size:
                    raise ValueError(
                        f"{src_path} holds values outside 0–{n_classes - 1}: {unexpected}"
                    )
                source = np.where(is_coral, values, NODATA).astype("uint8")
                del values, is_coral

                pixels = np.full((band.height, width), NODATA, dtype="uint8")
                reproject(
                    source,
                    pixels,
                    src_transform=src.window_transform(source_window),
                    src_crs=SOURCE_CRS,
                    src_nodata=NODATA,
                    dst_transform=dst.window_transform(band),
                    dst_crs=TARGET_CRS,
                    dst_nodata=NODATA,
                    resampling=Resampling.nearest,
                )

                for col in range(0, width, BLOCK_SIZE):
                    block = pixels[:, col : col + BLOCK_SIZE]
                    if (block != NODATA).any():
                        window = Window(col, row, block.shape[1], block.shape[0])
                        dst.write(block, 1, window=window)


def process_climate_resilient_corals_raster(
    file_name: str = CLIMATE_RES_CORAL_SOURCE_FILE,
    bucket: str = BUCKET,
    verbose: bool = True,
) -> None:
    """
    Converts the climate-resilient corals raster and uploads it to GCS.

    Parameters
    ----------
    file_name : str
        GCS path of the source raster.
    bucket : str
        GCS bucket name.
    verbose : bool
        Whether to print progress messages.
    """
    with tempfile.TemporaryDirectory() as tmp_dir:
        src_path = Path(tmp_dir) / "climate_resilient_corals_source.tif"
        download_file_from_gcs(bucket, file_name, str(src_path), verbose=verbose)

        if verbose:
            logger.info({"message": f"Resampling {file_name} to {TARGET_CRS}..."})
        out_path = Path(tmp_dir) / "climate_resilient_corals.tif"
        build_climate_resilient_corals_raster(str(src_path), str(out_path))
        upload_file_to_gcs(bucket, str(out_path), CLIMATE_RESILIENT_CORALS_RASTER_PATH)

    if verbose:
        logger.info(
            {
                "message": "Uploaded the climate-resilient corals raster to "
                f"{CLIMATE_RESILIENT_CORALS_RASTER_PATH}"
            }
        )
