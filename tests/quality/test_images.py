"""Synthetic pixels, no real documents. Use the desktop's local worker protocol."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import pymupdf as fitz
from PIL import Image, PngImagePlugin
from run import HOME, ROOT, ask, digest


class ImageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        code = b"".join((ROOT/"Anonymizer"/name).read_bytes()+b"\n"
                        for name in ("core.py", "audio/redaction.py", "worker.py"))
        self.proc = subprocess.Popen([sys.executable, "-I", "-B", "-u", "-X", "utf8", "-c",
            f"import sys;engine_source=sys.stdin.buffer.read({len(code)});exec(compile(engine_source,'engine','exec'))",
            str(HOME)], cwd=HOME, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(self.close_worker)
        self.proc.stdin.write(code)

    def close_worker(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.assertEqual(self.proc.wait(timeout=15), 0)

    def load(self, src):
        return ask(self.proc, "open", path=str(src))["count"]

    def export(self, dest, angle=0, count=1, boxes=None, expected="ok"):
        area = [[0, 0, .5, .5]] if boxes is None else boxes
        result = ask(self.proc, "save", path=str(dest), cap=False,
                     pages=[dict(angle=angle, boxes=area)]*count)
        self.assertEqual(result["kind"], expected, result)

    def test_formats_and_rotation(self):
        original = Image.new("RGB", (240, 160), "white")
        original.paste("red", (0, 0, 120, 80))
        for ext in ("jpg", "jpeg", "jfif", "png", "bmp", "webp", "gif", "tif", "tiff"):
            with self.subTest(ext=ext):
                src = self.root / ("скан."+ext)
                original.save(src)
                before = digest(src)
                self.assertEqual(self.load(src), 1)
                dest = self.root / (ext+".png")
                self.export(dest, angle=90)
                with Image.open(dest) as result:
                    self.assertEqual(result.size, (160, 240))
                    self.assertEqual(result.getpixel((35, 40)), (0, 0, 0))
                    self.assertGreater(result.getpixel((130, 40))[0], 220)
                    self.assertLess(result.getpixel((130, 40))[2], 30)
                    self.assertGreater(min(result.getpixel((35, 210))), 225)
                self.assertEqual(digest(src), before)

    def test_strip_metadata_and_alpha(self):
        src = self.root/"source.png"
        original = Image.new("RGBA", (320, 200), (255, 0, 0, 0))
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "private-comment")
        original.save(src, pnginfo=info)
        self.load(src)
        self.export(self.root/"flat.png")
        with Image.open(self.root/"flat.png") as result:
            self.assertEqual(result.mode, "RGB")
            self.assertEqual(result.getpixel((251, 151)), (255, 255, 255))
            self.assertNotIn("Comment", result.info)
        src = self.root/"photo.jpg"
        exif = Image.Exif()
        exif[274] = 6
        exif[315] = "private-author"
        original.convert("RGB").save(src, exif=exif)
        self.load(src)
        for ext in ("png", "jpg", "jpeg", "webp", "bmp", "tiff", "tif"):
            with self.subTest(ext=ext):
                dest = self.root / ("copy."+ext)
                self.export(dest)
                with Image.open(dest) as result:
                    self.assertEqual(result.size, (200, 320))
                    self.assertLess(max(result.getpixel((45, 80))), 10)
                    self.assertGreater(result.getpixel((151, 205))[0], 235)
                    self.assertNotIn(315, result.getexif())
                self.assertNotIn(b"private-author", dest.read_bytes())
        self.export(self.root/"copy.pdf")
        self.assertNotIn(b"private-author", (self.root/"copy.pdf").read_bytes())

    def test_multiple_pages_and_animation(self):
        frames = [Image.new("RGB", (200, 100), color) for color in ("white", "red")]
        for ext in ("gif", "png", "webp", "tiff"):
            src = self.root / ("frames."+ext)
            frames[0].save(src, save_all=True, append_images=frames[1:])
            if ext != "tiff":
                with self.assertRaisesRegex(RuntimeError, "Анимация"):
                    self.load(src)
        self.assertEqual(self.load(src), 2)
        self.export(self.root/"missing-page.jpg", count=2, expected="error")
        self.export(self.root/"both.pdf", count=2)
        with fitz.open(self.root/"both.pdf") as pdf:
            self.assertEqual(len(pdf), 2)
            for i, page in enumerate(pdf):
                self.assertEqual(page.get_text(), "")
                self.assertEqual(len(page.get_images()), 1)
                pix = page.get_pixmap()
                self.assertLess(max(pix.pixel(10, 10)), 15)
                self.assertEqual(pix.pixel(76, 34)[1] > 200, i == 0)

    def test_reject_invalid_source_and_masks(self):
        src = self.root/"single.jpg"
        Image.new("RGB", (80, 120), "gray").save(src)
        self.load(src)
        bad = self.root/"fake.png"
        bad.write_bytes(src.read_bytes())
        with self.assertRaises(RuntimeError):
            self.load(bad)
        dest = self.root/"copy.jpg"
        self.export(src, expected="error")
        self.export(dest, boxes=[], expected="error")
        self.export(dest, boxes=[[0, 0, 1.1, 1]], expected="error")
        self.export(dest, angle=45, expected="error")
        self.assertFalse(dest.exists())
        self.export(dest)
        self.export(dest, expected="error")
        src.write_bytes(b"changed")
        self.export(self.root/"changed.jpg", expected="error")
        self.assertFalse(list(self.root.glob("anon_*.tmp")))

