from pathlib import Path
import sys

import numpy as np
import pymupdf


root = Path(__file__).parent
native = root / "names_passport_native.pdf"
scan = root / "names_passport_scan.pdf"
dpi = 300
rows = (
    "Эксперт Иванов И.О. подписал заключение.",
    "Исследователь И. О. Кузнецов подготовил отчёт.",
    "Свидетель Петров Иван Иванович назвал адрес.",
    "Паспорт РФ: серия 99 99, номер 000001.",
    "Паспорт: 99 98 000002, выдан 15.04.2022.",
    "Телефон: +7 900 111-22-33, email: demo@example.com.",
)
hidden = ("Иванов И.О.", "И. О. Кузнецов", "Петров Иван Иванович", "99 99", "000001", "99 98 000002")
visible = ("подписал заключение", "15.04.2022", "demo@example.com", "900")


def bitmap(page):
    pixmap = page.get_pixmap(dpi=dpi)
    return np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)


if sys.argv[1] == "create":
    with pymupdf.open() as source, pymupdf.open() as image_document:
        page = source.new_page(width=560, height=330)
        page.insert_font(fontname="arial", fontfile="C:/Windows/Fonts/arial.ttf")
        page.insert_text((34, 49), "\n".join(rows), fontsize=16, fontname="arial", lineheight=1.45)
        source.save(native, deflate=True)
        image_page = image_document.new_page(width=page.rect.width, height=page.rect.height)
        image_page.insert_image(image_page.rect, pixmap=page.get_pixmap(dpi=dpi))
        image_document.save(scan, deflate=True)
else:
    pymupdf.TOOLS.set_small_glyph_heights(True)
    path = root / sys.argv[2]
    with pymupdf.open(native) as source, pymupdf.open(path) as result:
        assert len(result) == 1 and not result[0].get_text().strip()
        before, after = bitmap(source[0]), bitmap(result[0])
        for phrase in hidden + visible:
            area = source[0].search_for(phrase)[0] * pymupdf.Matrix(dpi / 72, dpi / 72)
            x0, y0, x1, y1 = map(round, area)
            original = before[y0+15:y1-12, x0+5:x1-5]
            output = after[y0+15:y1-12, x0+5:x1-5]
            if phrase in hidden:
                new_black = (output.max(axis=2) < 20).mean()
                assert new_black > 0.68, (phrase, new_black)
            else:
                old_black = (original.max(axis=2) < 140).mean()
                new_black = (output.max(axis=2) < 140).mean()
                assert abs(new_black - old_black) < 0.08, (phrase, old_black, new_black)
        print("Full name, both initials orders, two passport formats and selective masking verified.")
        result[0].get_pixmap(dpi=104).save(path.with_suffix(".png"))
