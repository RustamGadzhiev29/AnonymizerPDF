"""Separate multi-page fixtures for export and recognition. Run with the generator Python."""
import hashlib
import io
import json
import re

from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas

from generate import BASE, W, H, scan

PEOPLE = [
    ("Ершов Константин Ильич", "Баженова Л.Н.", "О.Р. Титов"),
    ("Абрамова Светлана Олеговна", "Самойлов Г. В.", "А.М. Трофимов"),
    ("Ларионов Виктор Андреевич", "Лазарева М.Е.", "П.Д. Плотников"),
    ("Васильева Лидия Алексеевна", "Дроздов П. А.", "К.О. Гончаров"),
    ("Сурков Антон Петрович", "Андреева В.К.", "И.Ж. Поляков"),
    ("Некрасова Ева Григорьевна", "Мартынов З. Д.", "В.Н. Павлова"),
]
DOCS = {
    "transfer": [("text", 0, 0), ("text", 0, 0)],
    "mixed": [("text", 0, 0), ("clean", 270, 0)],
    "copies": [("poor", 90, -1.7), ("poor", 180, 1.9)],
}


def sheet(index, mode, angle, skew):
    person, clerk, reviewer = PEOPLE[index]
    data = io.BytesIO()
    canvas = Canvas(data, pagesize=(W,H), invariant=1)
    tokens = []
    def row(y, text, field="", value="", font="Sans", size=11):
        width = lambda s: pdfmetrics.stringWidth(s, font, size)
        if width(text) > W-64:
            raise ValueError(text)
        canvas.setFillColorRGB(.08, .08, .08)
        canvas.setFont(font, size)
        canvas.drawString(32, H-y, text)
        start = text.index(value)
        for m in re.finditer(r"\S+", text):
            key = field if start <= m.start() and m.end() <= start+len(value) else ""
            tokens.append([m[0], key, 32+width(text[:m.start()]), y-size, 32+width(text[:m.end()]), y+size*.3])

    # A small blue mark is the only colour. It must survive conversion.
    canvas.setFillColorRGB(.02, .24, .75)
    canvas.rect(380, H-51, 14, 14, stroke=0, fill=1)
    row(47, "Реестр передачи материалов", font="Bold", size=18)
    row(74, f"Контрольный экземпляр № {850+index}    /    Лист {1+index%2} из 2", size=10)
    for y in (93, 227, 350, 474):
        canvas.setStrokeColorRGB(.6,.6,.6)
        canvas.line(32,H-y,W-32,H-y)
    row(126, "Ответственный за выдачу", font="Bold", size=12)
    row(155, f"Регистратор: {clerk}", "initials0", clerk)
    row(181, f"Проверил: {reviewer}", "initials2", reviewer)
    row(207, "Срок передачи дела в архив составляет пять рабочих дней.", size=10)
    row(259, "Сведения о получателе", font="Bold", size=12)
    row(287, f"Получатель: {person}", "full_regular", person, font="Serif", size=13)
    number = f"99 {30+index} {901000+17*index:06}"
    row(319, f"Паспорт РФ: {number}", "passport0", number, font="Serif", size=13)
    row(387, "Оригинал и копия сверены. Перечень документов прилагается.")
    row(412, "Проверка упаковки завершена без замечаний.")
    row(437, "Дата регистрации 03.06.2025       Номер записи 20589", size=10)
    row(500, "Учебная форма. Все данные вымышлены.", size=10)
    canvas.save()
    pdf = data.getvalue()
    if mode != "text":
        pdf = scan(pdf,mode,angle,skew)
    return pdf, dict(mode=mode, angle=angle, skew=skew, tokens=tokens)


def generate(folder):
    dest = folder/"input"
    dest.mkdir(parents=True)
    cases = []
    for j, (name, modes) in enumerate(DOCS.items()):
        writer, pages = PdfWriter(), []
        for k, settings in enumerate(modes):
            pdf, page = sheet(j*2+k, *settings)
            writer.add_page(PdfReader(io.BytesIO(pdf)).pages[0])
            pages.append(page)
        packet = io.BytesIO()
        writer.write(packet)
        content = packet.getvalue()
        (dest/(name+".pdf")).write_bytes(content)
        cases.append(dict(id=name,sha=hashlib.sha256(content).hexdigest(),pages=pages))
    (folder/"cases.json").write_text(json.dumps(cases,ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    generate(BASE/"validation")
