from pathlib import Path
from types import SimpleNamespace
import importlib.util
import sys

import pymupdf


base = Path(__file__).parent
font = Path("C:/Windows/Fonts/arial.ttf")
width, height = 560, 340
dpi = 300
text = "\n".join((
    "Проверочный документ для внутреннего использования",
    "В этом разделе приведено описание стандартной процедуры.",
    "Для проверки документа требуется двадцать минут.",
    "Ответственный сотрудник: Иван Петров",
    "Контакт: demo@example.com",
    "Контрольный абзац должен остаться полностью читаемым.",
    "Повторная проверка проводится после завершения работы.",
))
pymupdf.TOOLS.set_small_glyph_heights(True)


def create():
    with pymupdf.open() as source, pymupdf.open() as scans:
        page = source.new_page(width=width, height=height)
        page.insert_font(fontname="arial", fontfile=font)
        page.insert_text((35, 48), text, fontsize=16, fontname="arial", lineheight=1.3)
        source.save(base / "orientation_native.pdf")
        for angle in (0, 90, 180, 270):
            matrix = pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(angle)
            image = page.get_pixmap(matrix=matrix)
            scanned_width, scanned_height = (height, width) if angle in (90, 270) else (width, height)
            scanned = scans.new_page(width=scanned_width, height=scanned_height)
            scanned.insert_image(scanned.rect, pixmap=image)
            if angle == 270:
                scanned.insert_text((35, 48), "broken hidden OCR layer", render_mode=3)
        scans.save(base / "orientation_scans.pdf", deflate=True)


def check(stem, count):
    with pymupdf.open(base / "orientation_native.pdf") as source, pymupdf.open(base / f"{stem}.pdf") as redacted:
        original = source[0]
        before = original.get_pixmap(dpi=dpi)
        words = original.get_text("words")
        assert len(redacted) == count
        for page in redacted:
            assert page.rect == original.rect, (page.number, page.rect)
            assert not page.get_text().strip()
            after = page.get_pixmap(dpi=dpi)
            for word in words:
                value = word[4]
                if value not in {"Иван", "Петров", "demo@example.com", "двадцать", "Контрольный"}:
                    continue
                x0, y0, x1, y1 = (value * dpi / 72 for value in word[:4])
                pixels = [(x, y) for x in range(round(x0 + 5), round(x1 - 5), 3)
                          for y in range(round(y0 + 10), round(y1 - 10), 3)]
                if value in {"двадцать", "Контрольный"}:
                    white = sum(after.pixel(*pixel)[0] > 230 for pixel in pixels)
                    assert white > len(pixels) * 0.42, (page.number, value, white, len(pixels))
                else:
                    dark = sum(after.pixel(*pixel)[0] <= 25 for pixel in pixels)
                    assert dark >= len(pixels) * 0.95, (page.number, value, dark, len(pixels))
            print(f"Page {page.number + 1} verified")


def mapping():
    spec = importlib.util.spec_from_file_location("pii_local", base.parent / "outputs" / "pii_local.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = "начало пять один семь два середина Иван Петров конец".split()
    original = [(i, 0, i + 1, 1, word, 0, 0, i) for i, word in enumerate(source)]
    normalized = "начало 5172 середина Иван Петров конец"
    phone = {"start": normalized.index("5172"), "end": normalized.index("5172") + 4}
    name = {"start": normalized.index("Иван"), "end": normalized.index("Петров") + len("Петров")}

    class Detector:
        def anonymize(self, texts, **kwargs):
            assert texts == [" ".join(source)]
            return SimpleNamespace(normalized_texts=[normalized], entities=[[phone, name]])

    regions, ambiguous = module.find_regions(original, Detector(), [])
    assert {rect[0] for rect in regions} == {1, 2, 3, 4, 6, 7}
    assert ambiguous == 0
    print("Normalization map verified")


if sys.argv[1] == "create":
    create()
    mapping()
else:
    check(sys.argv[2], int(sys.argv[3]))
