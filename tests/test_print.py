"""Printing pages as images (exporter.render_page_as_image)."""
import io
import os
import sys
import unittest

import cairo
import gi
import pikepdf

gi.require_version("Poppler", "0.18")
from gi.repository import GLib, Poppler

from pdfarranger import exporter

HERE = os.path.dirname(os.path.abspath(__file__))


def poppler_page(name, npage=0):
    uri = GLib.filename_to_uri(os.path.join(HERE, name), None)
    doc = Poppler.Document.new_from_file(uri, None)
    return doc, doc.get_page(npage)


def dark_pixels(surface):
    surface.flush()
    data = bytes(surface.get_data())
    stride = surface.get_stride()
    count = 0
    for y in range(surface.get_height()):
        row = data[y * stride:y * stride + surface.get_width() * 4]
        for x in range(0, len(row), 4):
            if min(row[x], row[x + 1], row[x + 2]) < 200:
                count += 1
    return count


def render(page, draw):
    width, height = page.get_size()
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, int(width), int(height))
    cr = cairo.Context(surface)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    draw(page, cr)
    return surface


class PrintImageScaleTest(unittest.TestCase):
    def test_letter_page_uses_print_dpi(self):
        self.assertAlmostEqual(exporter.print_image_scale(612, 792), 300 / 72)

    def test_large_page_is_capped(self):
        width, height = 2384, 3370  # A0 in points
        scale = exporter.print_image_scale(width, height, max_pixels=10_000_000)
        self.assertLess(scale, 300 / 72)
        self.assertAlmostEqual(width * height * scale * scale, 10_000_000, delta=1)

    def test_empty_page_does_not_divide_by_zero(self):
        self.assertAlmostEqual(exporter.print_image_scale(0, 0), 300 / 72)


class RenderPageAsImageTest(unittest.TestCase):
    def test_draws_the_same_content_as_vector_printing(self):
        for name in ('test.pdf', 'test_raster_image_text.pdf'):
            with self.subTest(name=name):
                _doc, page = poppler_page(name)
                vector = dark_pixels(render(page, lambda p, cr: p.render_for_printing(cr)))
                image = dark_pixels(render(page, exporter.render_page_as_image))
                self.assertGreater(vector, 0)
                self.assertAlmostEqual(image, vector, delta=vector * 0.05)

    def test_bitmap_is_opaque_where_poppler_drew_images(self):
        # Poppler leaves the unused RGB24 byte at 0 under embedded images, and
        # PDFCreator 6.4 reads that byte as alpha.
        _doc, page = poppler_page('test_raster_image_text.pdf')
        image, _scale = exporter.render_page_bitmap(page)
        data = bytes(image.get_data())
        unused = 3 if sys.byteorder == 'little' else 0
        self.assertEqual(set(data[unused::4]), {0xff})

    def test_printer_receives_one_bitmap(self):
        _doc, page = poppler_page('test_raster_image_text.pdf')
        width, height = page.get_size()
        out = io.BytesIO()
        surface = cairo.PDFSurface(out, width, height)
        exporter.render_page_as_image(page, cairo.Context(surface))
        surface.finish()
        pdf = pikepdf.open(io.BytesIO(out.getvalue()))
        images = []

        def collect(resources):
            for _name, xobject in resources.get('/XObject', {}).items():
                if xobject.get('/Subtype') == '/Image':
                    images.append(xobject)
                elif '/Resources' in xobject:
                    collect(xobject.Resources)

        collect(pdf.pages[0].Resources)
        # The source page holds two images inside forms; printed as an image it is one opaque bitmap.
        self.assertEqual(len(images), 1)
        self.assertNotIn('/SMask', images[0])
        self.assertGreaterEqual(int(images[0].Width), int(page.get_size()[0] * 300 / 72))


if __name__ == '__main__':
    unittest.main()
