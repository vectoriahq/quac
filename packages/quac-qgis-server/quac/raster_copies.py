"""
How an export compresses a raster layer's copy, a cloud-optimised GeoTIFF
(`copy_data._write_cog`), with no QGIS module, so its tests run anywhere.

By default a copy keeps every cell value: DEFLATE, with the predictor GDAL's
COG driver picks for the data type (`PREDICTOR=YES`). Two choices make a copy
smaller. Each is made by the person, and neither is on by default:

- The project's imagery quality (`IMAGERY_QUALITY_KEY`): imagery, a raster of
  bytes with 3 bands and no colour table, or 4 whose last is an alpha band,
  is written as WebP at that quality. At 100 (`LOSSLESS_WEBP`) GDAL writes
  lossless WebP, which keeps every value, its no-data value included, and
  takes longer to write than DEFLATE. Below 100 it keeps less detail, and
  where it has 3 bands and a no-data value, the cells the first band's no-data
  value leaves out become an alpha band first
  (`Compression.alpha_from_no_data`), since WebP blurs the edge of an area and
  would turn cells outside it into data.
- A layer's own error limit (`MAX_Z_ERROR_PROPERTY`), in the layer's units:
  a raster of one band of floating-point numbers, such as elevation, is
  written with LERC, each cell within the limit of its value, and no-data
  cells kept as they are. LERC_DEFLATE needs only zlib, which every GDAL has.

A raster of any other kind, such as classes, a colour table, integers or
several bands of measurements, keeps every value whatever is chosen. A copy
written another way than DEFLATE says how, and whether with some loss, in its
lineage
(`Compression.lineage`), which an export compares to keep or copy again a
layer's copies (`publish.unchanged_copies`), so a change of either choice
copies again only the layers it changes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional

# The project's imagery quality, kept with the other settings (`QgsProject.writeEntry`, in `publish.SETTINGS_SCOPE`):
# absent or 0 keeps every value.
IMAGERY_QUALITY_KEY = 'catalogue/imagery_quality'
# The imagery quality at which GDAL's COG driver writes lossless WebP, keeping every value.
LOSSLESS_WEBP = 100
# The qualities the QUAC page offers, from the largest copy to the smallest: lossless; 90; and GDAL's default, 75,
# about half the size of 90.
IMAGERY_QUALITIES = (LOSSLESS_WEBP, 90, 75)
# A layer's error limit, kept as the layer's custom property (`QgsMapLayer.setCustomProperty`), so it is saved with
# the layer and goes with it when the layer is duplicated or saved as a layer definition.
MAX_Z_ERROR_PROPERTY = 'quac/max_z_error'

# GDAL's names of the data types whose rasters each choice applies to.
BYTE = 'Byte'
FLOATING_POINT = ('Float32', 'Float64')

# The options of a copy that keeps every value, as before these choices.
LOSSLESS_OPTIONS = ('COMPRESS=DEFLATE', 'PREDICTOR=YES', 'BIGTIFF=IF_SAFER')
# The lineage of a raster's copy, to which a copy compressed with some loss adds how.
COPY_LINEAGE = "Copied from the layer's data by the QUAC plugin for QGIS, as a cloud-optimised GeoTIFF"


@dataclass(frozen=True)
class RasterShape:
    """
    What decides how a raster is compressed: its number of bands, the first
    band's data type by GDAL's name, such as `Byte` or `Float32`, whether the
    first band has a colour table, whether the last band is an alpha band, and
    whether the first band has a no-data value.
    """

    band_count: int
    data_type: str
    colour_table: bool = False
    alpha: bool = False
    no_data: bool = False


@dataclass(frozen=True)
class Compression:
    """
    How a raster's copy is written: the COG driver's creation options; whether
    the first band's no-data value becomes an alpha band first; a clause for
    its lineage where it is written another way than DEFLATE, or None; and
    whether it keeps less than every value.
    """

    options: tuple[str, ...]
    alpha_from_no_data: bool = False
    how: Optional[str] = None
    lossy: bool = False

    @property
    def lineage(self) -> str:
        """The copy's `processing:lineage`: a copy written with DEFLATE has the same as before these choices."""
        return f'{COPY_LINEAGE}{self.how}.' if self.how else f'{COPY_LINEAGE}.'


def is_imagery(shape: RasterShape) -> bool:
    """Whether the imagery quality applies: bytes, with 3 bands and no colour table, or 4 whose last is an alpha band."""
    if shape.data_type != BYTE or shape.colour_table:
        return False
    return shape.band_count == 3 or (shape.band_count == 4 and shape.alpha)


def takes_error_limit(shape: RasterShape) -> bool:
    """Whether a layer's error limit applies: one band of floating-point numbers."""
    return shape.band_count == 1 and shape.data_type in FLOATING_POINT


def raster_compression(shape: RasterShape, imagery_quality: Optional[int], max_z_error: Optional[float], webp: bool = True, lerc: bool = True) -> Compression:
    """
    How to write a raster of `shape`: as WebP at `imagery_quality` where it is
    imagery and a quality is set, lossless at `LOSSLESS_WEBP`, with LERC within
    `max_z_error` where it takes an error limit and one is set, and with
    DEFLATE otherwise, or where this GDAL writes no WebP (`webp`) or no LERC
    (`lerc`).
    """
    if imagery_quality is not None and webp and is_imagery(shape):
        options = ('COMPRESS=WEBP', f'QUALITY={imagery_quality}', 'BIGTIFF=IF_SAFER')
        if imagery_quality == LOSSLESS_WEBP:
            return Compression(options, how=', compressed without loss as WebP')
        alpha = shape.band_count == 3 and shape.no_data
        return Compression(
            options,
            alpha_from_no_data=alpha,
            how=f', compressed with some loss, as WebP at quality {imagery_quality}' + (', its no-data cells left out by an alpha band' if alpha else ''),
            lossy=True,
        )
    if max_z_error is not None and lerc and takes_error_limit(shape):
        limit = error_text(max_z_error)
        return Compression(
            ('COMPRESS=LERC_DEFLATE', f'MAX_Z_ERROR={limit}', 'BIGTIFF=IF_SAFER'),
            how=f', compressed with some loss, by LERC: each cell is within {limit} of its value in the layer, and no-data cells are kept',
            lossy=True,
        )
    return Compression(LOSSLESS_OPTIONS)


def error_text(value: float) -> str:
    """An error limit as written in the options and the lineage: as short as it reads back the same, such as `0.01`."""
    return repr(float(value)) if not float(value).is_integer() else str(int(value))


def read_max_z_error(value: Any) -> Optional[float]:
    """A layer's error limit from its custom property: a number greater than 0, read from text or a number; None for anything else, which keeps every value."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(str(value).strip().replace(',', '.')) if not isinstance(value, (int, float)) else float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) and number > 0 else None


def read_imagery_quality(value: Any) -> Optional[int]:
    """The project's imagery quality from its setting: a whole number from 1 to 100; None for anything else, which keeps every value."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(str(value).strip())
    except ValueError:
        return None
    return number if 1 <= number <= 100 else None


def wide_error(max_z_error: float, minimum: Optional[float], maximum: Optional[float]) -> bool:
    """Whether an error limit is more than 1% of the layer's range of values, which the QUAC page warns of; False where the range is not known."""
    if minimum is None or maximum is None or not (math.isfinite(minimum) and math.isfinite(maximum)):
        return False
    return max_z_error > (maximum - minimum) / 100
