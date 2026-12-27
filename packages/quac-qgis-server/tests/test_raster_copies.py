"""
How an export compresses a raster layer's copy (`quac/raster_copies.py`):
which rasters each choice applies to, the COG options and lineage it gives,
and how the project's and a layer's settings are read.
"""

from __future__ import annotations

import unittest

from .installed_plugin import installed_module

raster_copies = installed_module('raster_copies')
RasterShape = raster_copies.RasterShape
compression = raster_copies.raster_compression

LOSSLESS = ('COMPRESS=DEFLATE', 'PREDICTOR=YES', 'BIGTIFF=IF_SAFER')
LOSSLESS_LINEAGE = "Copied from the layer's data by the QUAC plugin for QGIS, as a cloud-optimised GeoTIFF."

RGB = RasterShape(3, 'Byte')
RGB_NO_DATA = RasterShape(3, 'Byte', no_data=True)
RGBA = RasterShape(4, 'Byte', alpha=True, no_data=True)
ELEVATION = RasterShape(1, 'Float32', no_data=True)


class RasterCompressionTest(unittest.TestCase):
    def test_keeps_every_value_by_default_with_the_lineage_written_before_these_choices(self) -> None:
        for shape in (RGB, RGB_NO_DATA, RGBA, ELEVATION, RasterShape(1, 'Byte'), RasterShape(1, 'Int16')):
            written = compression(shape, None, None)
            self.assertEqual(written.options, LOSSLESS, shape)
            self.assertFalse(written.alpha_from_no_data)
            self.assertIsNone(written.how)
            self.assertFalse(written.lossy)
            self.assertEqual(written.lineage, LOSSLESS_LINEAGE)

    def test_writes_imagery_as_webp_at_the_quality_chosen(self) -> None:
        written = compression(RGB, 75, None)
        self.assertEqual(written.options, ('COMPRESS=WEBP', 'QUALITY=75', 'BIGTIFF=IF_SAFER'))
        self.assertFalse(written.alpha_from_no_data)
        self.assertEqual(written.lineage, "Copied from the layer's data by the QUAC plugin for QGIS, as a cloud-optimised GeoTIFF, compressed with some loss, as WebP at quality 75.")

    def test_writes_imagery_as_lossless_webp_at_100_keeping_its_no_data_value(self) -> None:
        for shape in (RGB, RGB_NO_DATA, RGBA):
            written = compression(shape, 100, None)
            self.assertEqual(written.options, ('COMPRESS=WEBP', 'QUALITY=100', 'BIGTIFF=IF_SAFER'), shape)
            self.assertFalse(written.alpha_from_no_data, shape)
            self.assertFalse(written.lossy, shape)
            self.assertEqual(written.lineage, "Copied from the layer's data by the QUAC plugin for QGIS, as a cloud-optimised GeoTIFF, compressed without loss as WebP.")
        self.assertTrue(compression(RGB, 99, None).lossy)
        self.assertEqual(compression(ELEVATION, 100, None).options, LOSSLESS)

    def test_turns_three_bands_no_data_into_an_alpha_band_and_keeps_a_fourth_alpha_band(self) -> None:
        written = compression(RGB_NO_DATA, 90, None)
        self.assertTrue(written.alpha_from_no_data)
        self.assertEqual(written.options, ('COMPRESS=WEBP', 'QUALITY=90', 'BIGTIFF=IF_SAFER'))
        self.assertTrue(written.lineage.endswith('as WebP at quality 90, its no-data cells left out by an alpha band.'))
        with_alpha = compression(RGBA, 90, None)
        self.assertFalse(with_alpha.alpha_from_no_data)
        self.assertEqual(with_alpha.options[0], 'COMPRESS=WEBP')

    def test_keeps_every_value_of_a_raster_that_is_not_imagery_whatever_the_quality(self) -> None:
        for shape in (
            RasterShape(1, 'Byte'),
            RasterShape(3, 'Byte', colour_table=True),
            RasterShape(4, 'Byte'),
            RasterShape(5, 'Byte'),
            RasterShape(3, 'UInt16'),
            ELEVATION,
        ):
            self.assertEqual(compression(shape, 75, None).options, LOSSLESS, shape)

    def test_writes_one_band_of_floating_point_numbers_with_lerc_within_the_layers_limit(self) -> None:
        for data_type in ('Float32', 'Float64'):
            written = compression(RasterShape(1, data_type, no_data=True), None, 0.01)
            self.assertEqual(written.options, ('COMPRESS=LERC_DEFLATE', 'MAX_Z_ERROR=0.01', 'BIGTIFF=IF_SAFER'))
            self.assertEqual(written.lineage, "Copied from the layer's data by the QUAC plugin for QGIS, as a cloud-optimised GeoTIFF, compressed with some loss, by LERC: each cell is within 0.01 of its value in the layer, and no-data cells are kept.")
        self.assertIn('MAX_Z_ERROR=2', compression(ELEVATION, None, 2.0).options)
        self.assertIn('MAX_Z_ERROR=1e-05', compression(ELEVATION, None, 0.00001).options)

    def test_keeps_every_value_of_a_raster_the_limit_does_not_apply_to(self) -> None:
        for shape in (RasterShape(1, 'Int16'), RasterShape(1, 'Byte'), RasterShape(2, 'Float32'), RGB):
            self.assertEqual(compression(shape, None, 0.01).options, LOSSLESS, shape)

    def test_a_change_of_quality_or_limit_changes_the_lineage(self) -> None:
        self.assertNotEqual(compression(RGB, 75, None).lineage, compression(RGB, 90, None).lineage)
        self.assertNotEqual(compression(ELEVATION, None, 0.01).lineage, compression(ELEVATION, None, 0.05).lineage)

    def test_keeps_every_value_where_this_gdal_writes_no_webp_or_no_lerc(self) -> None:
        self.assertEqual(compression(RGB, 75, None, webp=False).options, LOSSLESS)
        self.assertEqual(compression(ELEVATION, None, 0.01, lerc=False).options, LOSSLESS)


class SettingsTest(unittest.TestCase):
    def test_reads_a_layers_limit_as_a_number_greater_than_zero(self) -> None:
        read = raster_copies.read_max_z_error
        self.assertEqual(read('0.01'), 0.01)
        self.assertEqual(read(' 0,05 '), 0.05)
        self.assertEqual(read(2), 2.0)
        for value in (None, '', ' ', '0', 0, '-1', 'abc', 'nan', 'inf', True):
            self.assertIsNone(read(value), value)

    def test_reads_the_projects_imagery_quality_as_a_whole_number_from_1_to_100(self) -> None:
        read = raster_copies.read_imagery_quality
        self.assertEqual(read('75'), 75)
        self.assertEqual(read(90), 90)
        for value in (None, '', '0', 0, '101', '7.5', 'high', True):
            self.assertIsNone(read(value), value)

    def test_warns_of_a_limit_wider_than_one_hundredth_of_the_range(self) -> None:
        wide = raster_copies.wide_error
        self.assertFalse(wide(0.01, 0.0, 800.0))
        self.assertTrue(wide(0.05, 0.0, 1.0))
        self.assertFalse(wide(0.01, 0.0, 1.0))
        self.assertFalse(wide(5.0, None, 1.0))
        self.assertFalse(wide(5.0, float('nan'), 1.0))


if __name__ == '__main__':
    unittest.main()
