from pathlib import Path
import sys

import numpy as np
import pymupdf


root = Path(__file__).parent
native_path = root / "initials_fixture.pdf"
scan_path = root / "initials_fixture_scan.pdf"
entries = (
    "Эксперт Иванов И.О. подписал заключение.",
    "Врач Сидорова М. А. подготовила справку.",
    "Исследователь И. О. Кузнецов подготовил отчёт.",
    "Врач Петрова-Сидорова А. Б. провела осмотр.",
    "Свидетель Иван Иванович Петров назвал адрес.",
    "Контакт: demo@example.com",
    "Телефон: +7 900 111-22-33.",
    "Показатель И.О. измерен дважды.",
)
masked = ("Иванов И.О.", "Сидорова М. А.", "И. О. Кузнецов", "Петрова-Сидорова А. Б.")
visible = ("Эксперт", "подписал заключение", "Иван Иванович Петров", "demo@example.com", "111-22-33", "Показатель И.О.")
dpi = 300


def pixels(pixmap):
    return np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)


if sys.argv[1] == "create":
    with pymupdf.open() as native, pymupdf.open() as scan:
        page = native.new_page(width=555, height=360)
        page.insert_font(fontname="arial", fontfile="C:/Windows/Fonts/arial.ttf")
        page.insert_text((34, 49), "\n".join(entries), fontsize=16, fontname="arial", lineheight=1.45)
        native.save(native_path, deflate=True)
        raster_page = scan.new_page(width=page.rect.width, height=page.rect.height)
        raster_page.insert_image(raster_page.rect, pixmap=page.get_pixmap(dpi=dpi))
        scan.save(scan_path, deflate=True)
else:
    pymupdf.TOOLS.set_small_glyph_heights(True)
    with pymupdf.open(native_path) as source, pymupdf.open(root / sys.argv[2]) as output:
        assert len(output) == 1
        assert not output[0].get_text().strip()
        before = pixels(source[0].get_pixmap(dpi=dpi))
        after = pixels(output[0].get_pixmap(dpi=dpi))
        for phrase in masked + visible:
            locations = source[0].search_for(phrase) or source[0].search_for(phrase.replace("-", "\u00ad"))
            assert locations, phrase
            rect = locations[0] * pymupdf.Matrix(dpi / 72, dpi / 72)
            x0, y0, x1, y1 = map(round, rect)
            original = before[y0+15:y1-12, x0+6:x1-6]
            result = after[y0+15:y1-12, x0+6:x1-6]
            black_before = (original.max(axis=2) < 20).mean()
            black_after = (result.max(axis=2) < 20).mean()
            if phrase in masked:
                assert black_after > 0.60, (phrase, black_after)
            else:
                assert abs(black_after - black_before) < 0.07, (phrase, black_before, black_after)
        print("Four formatted names masked. Full name, phone, email and abbreviation verified as visible.")
        output[0].get_pixmap(dpi=108).save(root / (Path(sys.argv[2]).stem + "_preview.png"))
