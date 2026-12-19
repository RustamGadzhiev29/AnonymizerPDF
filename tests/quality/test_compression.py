"""Exercise local export without loading model weights or using real PDFs."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import pymupdf as fitz

from run import HOME, ROOT, ask, digest

sys.path.insert(0, str(ROOT/"Anonymizer"))
import core


class CompressionTests(unittest.TestCase):
    def test_preserve_small_color_marks(self):
        p = fitz.Pixmap(fitz.csRGB, fitz.IRect(0,0,600,600), False)
        p.clear_with(180)
        gray = core.compact_colors(p)
        self.assertEqual(gray.n, 1)
        self.assertEqual(gray.pixel(42, 17), (180,))
        p.set_pixel(599,599,(180,179,180))
        self.assertIs(core.compact_colors(p), p)

    def test_floor(self):
        for dpi,q in core.COMPRESSION_SETTINGS:
            self.assertGreaterEqual(dpi, 150)
            self.assertGreaterEqual(q, 35)
        resolutions = [p[0] for p in core.COMPRESSION_SETTINGS]
        self.assertEqual(resolutions, sorted(resolutions, reverse=True))

    def test_gray_contrast_does_not_reveal_redactions(self):
        bounds = fitz.IRect(0,0,300,400)
        src = fitz.Pixmap(fitz.csGRAY, bounds, False)
        src.clear_with(200)
        src.set_rect(fitz.IRect(23,84,80,300), (0,))
        dest = core.sharpen_gray(src)
        for y in (84,127,128,129,255,256,257,299):
            self.assertEqual(dest.pixel(23,y), (0,))
            self.assertEqual(dest.pixel(79,y), (0,))
            self.assertEqual(dest.pixel(0,y), (200,))
        self.assertEqual(src.pixel(80,129), (200,))
        self.assertGreater(dest.pixel(80,129)[0], 200)

    def test_export(self):
        code = b"".join((ROOT/"Anonymizer"/name).read_bytes()+b"\n" for name in ("core.py","worker.py"))
        cmd = [sys.executable,"-I","-B","-u","-X","utf8","-c",
               f"import sys;engine_source=sys.stdin.buffer.read({len(code)});exec(compile(engine_source,'engine','exec'))",str(HOME)]
        with tempfile.TemporaryDirectory() as tmp, subprocess.Popen(
            cmd,cwd=HOME,env=dict(os.environ,HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1"),
            stdin=subprocess.PIPE,stdout=subprocess.PIPE) as p:
            p.stdin.write(code)
            base = Path(tmp)
            src = base/"source.pdf"
            with fitz.open() as pdf:
                for i in range(5):
                    page = pdf.new_page(width=144,height=144)
                    page.insert_text((10,35),"secret",fontsize=11)
                    if i:
                        page.draw_rect((97,97,115,115),fill=(0,0,1))
                pdf.embfile_add("private.bin", b"unused synthetic data"*200)
                pdf.save(src)
            original = digest(src)
            # A non-multiple of the pool size exercises the final short batch.
            pages = [dict(angle=0,boxes=[[0,.08,.5,.4],[.1*i,.7,.1*i+.06,.8]])
                     for i in range(5)]
            self.assertEqual(ask(p,"open",path=str(src))["count"],5)
            target = base/"result.pdf"
            save = ask(p,"save",path=str(target),pages=pages,cap=False)
            self.assertEqual(save["dpi"],300)
            with fitz.open(target) as result:
                self.assertEqual(result.embfile_count(),0)
                self.assertEqual(len(result),5)
                self.assertEqual(result[0].get_images()[0][5],"DeviceGray")
                for page in result:
                    self.assertEqual(page.get_text().strip(),"")
                    preview = page.get_pixmap()
                    self.assertLess(max(preview.pixel(20,30)),25)
                    for j in range(5):
                        self.assertEqual(max(preview.pixel(round((.1*j+.03)*144),108))<25,
                                         page.number == j)
                r,g,b = result[1].get_pixmap().pixel(103,103)
                self.assertGreater(b-max(r,g),150)
            self.assertEqual(ask(p,"save",path=str(target),pages=pages,cap=True)["kind"],"error")
            self.assertEqual(digest(src),original)
            # No viable encoding of a dense vector page within a tiny source.
            tiny = base/"tiny.pdf"
            with fitz.open() as pdf:
                page = pdf.new_page()
                page.insert_text((12,32),"Repeated text " * 6 + ("\nRepeated text " * 35))
                pdf.save(tiny,deflate=True)
            ask(p,"open",path=str(tiny))
            rejected = base/"rejected.pdf"
            err = ask(p,"save",path=str(rejected),pages=pages[:1],cap=True)
            self.assertEqual(err["kind"],"error")
            self.assertIn("150 dpi",err["message"])
            self.assertFalse(rejected.exists())
            self.assertFalse(list(base.glob("anon_*.tmp")))
            p.stdin.close()
            self.assertEqual(p.wait(timeout=15), 0)


if __name__ == "__main__":
    unittest.main()
