from pathlib import Path
import sys

import pymupdf


work = Path(__file__).parent
text = "Иван Петров\nКонтакт: demo@example.com\nПроверочный текст"
dpi = 300
if sys.argv[1] == "create":
    (work / "pii_fixture.txt").write_text(text, encoding="utf-8")
    with pymupdf.open() as source, pymupdf.open() as scan:
        for rotation in (0, 90):
            page = source.new_page(width=400, height=230)
            page.insert_font(fontname="arial", fontfile="C:/Windows/Fonts/arial.ttf")
            page.insert_text((42, 52), text, fontsize=15, fontname="arial")
            page.set_rotation(rotation)
        source.save(work / "pii_fixture.pdf")
        page = source[0]
        image = page.get_pixmap(dpi=dpi)
        new_page = scan.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, pixmap=image)
        scan.save(work / "pii_scan_fixture.pdf")
else:
    stem = sys.argv[2]
    with pymupdf.open(work / f"{stem}.pdf") as original, pymupdf.open(work / f"{stem}_redacted.pdf") as edited:
        assert len(original) == len(edited)
        for before, after in zip(original, edited):
            assert not after.get_text().strip()
            assert not after.get_links()
            assert not list(after.annots() or [])
            assert len(after.get_images()) == 1
            assert after.rect == before.rect
            preview = after.get_pixmap(dpi=dpi)
            assert preview.pixel(5, 5) == (255, 255, 255)
            if stem == "pii_fixture":
                for word in before.get_text("words"):
                    if word[4] in {"Иван", "Петров", "demo@example.com"}:
                        area = pymupdf.Rect(word[:4]) * before.rotation_matrix
                        x = round((area.x0 + area.x1) / 2 * dpi / 72)
                        y = round((area.y0 + area.y1) / 2 * dpi / 72)
                        assert preview.pixel(x, y) == (0, 0, 0), word
            after.get_pixmap(dpi=112).save(work / f"{stem}_p{after.number + 1}.png")
        print(f"PDF OK. {len(edited)} pages")
    if stem == "pii_fixture":
        output_text = (work / "pii_fixture_redacted.txt").read_text(encoding="utf-8-sig")
        assert all(value not in output_text for value in ("Иван", "Петров", "demo@example.com"))
        assert "Проверочный текст" in output_text
        print("TXT OK")
