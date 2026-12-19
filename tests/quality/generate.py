"""Generate labelled synthetic Russian PDFs, using no user documents."""
import hashlib
import io
import json
import os
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageFilter
from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader

BASE = Path(__file__).resolve().parents[2] / "work/quality"
OUT = BASE / "input"
W, H = 432, 540
for key, file in (("Sans","arial"), ("Bold","arialbd"), ("Serif","times")):
    pdfmetrics.registerFont(TTFont(key, Path(os.environ["WINDIR"],"Fonts",file+".ttf").as_posix()))

TEMPLATES = [
    ("court", "Решение суда", "Истец", "Судья", "Секретарь",
     "Суд исследовал представленные сторонами материалы.",
     "Копию решения направить участникам производства."),
    ("clinic", "Заключение эксперта", "Пациент", "Эксперт", "Врач",
     "Объём движений сохранён. Признаков отёка нет.",
     "На контрольном снимке изменений не выявлено."),
    ("contract", "Договор оказания услуг", "Заказчик", "Исполнитель", "Представитель",
     "Срок исполнения обязательств составляет десять дней.",
     "Расчёт производится после подписания акта приёмки."),
    ("request", "Заявление", "Заявитель", "Представитель", "Сотрудник",
     "Прошу выдать заверенную копию акта и приложения.",
     "Ответ прошу направить по адресу для переписки."),
]
NAMES = [
    ("Иванов Иван Иванович", "Иванову Ивану Ивановичу"),
    ("Петрова Елена Олеговна", "Петровой Елене Олеговне"),
    ("Семёнов Пётр Ильич", "Семёнову Петру Ильичу"),
    ("Орлова Анна Сергеевна", "Орловой Анне Сергеевне"),
    ("Ким Олег Павлович", "Киму Олегу Павловичу"),
    ("Морозов-Лебедев Игорь Юрьевич", "Морозову-Лебедеву Игорю Юрьевичу"),
    ("Воробьёва Дарья Львовна", "Воробьёвой Дарье Львовне"),
    ("Кузнецов Андрей Петрович", "Кузнецову Андрею Петровичу"),
    ("Соколова Ольга Никитична", "Соколовой Ольге Никитичне"),
    ("Садыков Ринат Ильдарович", "Садыкову Ринату Ильдаровичу"),
    ("Ли Ян Борисович", "Ли Яну Борисовичу"),
    ("Зайцева Мария Евгеньевна", "Зайцевой Марии Евгеньевне"),
]


def original(template, n, negative, names=NAMES):
    _, title, first, second, third, line1, line2 = template
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(W,H), invariant=1)
    tokens = []

    def row(y, text, key="", parts=(), font="Serif" if n % 2 else "Sans", size=12, color="#182736"):
        def width(s):
            return pdfmetrics.stringWidth(s, font, size)
        if width(text) > W-64:
            raise ValueError((text, width(text)))
        c.setFont(font, size)
        c.setFillColor(color)
        c.drawString(32, H-y, text)
        spans = [(text.index(p), text.index(p)+len(p)) for p in parts]
        for m in re.finditer(r"\S+", text):
            tag = key if any(a <= m.start() and m.end() <= b for a,b in spans) else ""
            tokens.append([m[0], tag, round(32+width(text[:m.start()]),3), y-size,
                           round(32+width(text[:m.end()]),3), y+size*.30])

    for y in (47, 253, 361, 486):
        c.setStrokeColor("#A4BCBF")
        c.line(32,H-y,W-32,H-y)
    row(34, f"УЧЕБНЫЙ ОБРАЗЕЦ     /     {n:03}", font="Bold", size=9, color="#136862")
    row(87, title, font="Bold", size=21)
    row(118, "Дата составления: 14.02.2025      Дело № 3-472/25", size=11)
    if negative:
        row(155, "Материалы поступили в электронном виде.")
        row(180, "Участники извещены в установленный срок.")
        row(205, "Регистрационный номер заявки: 004725.")
    else:
        name, dative = names[(n+n//12) % len(names)]
        if n % 4 == 3:
            s, rest = name.split(" ", 1)
            row(155, f"{first}: {s}", "full_split", [s])
            row(174, rest, "full_split", [rest])
        else:
            key, label, value = [("regular", first, name), ("dative", "Копия выдана", dative),
                                 ("upper", first, name.upper())][n%4]
            row(155, label+": "+value, "full_"+key, [value])
        number, series = f"{n:06}", f"99 {10+n}"
        kind = (n//4+n)%4
        prefix, series, join = [
            ("Паспорт РФ: ", series, " "), ("Паспорт: ", series.replace(" ",""), " "),
            ("Паспорт: серия ", series, " номер "), ("Паспорт РФ: ", series, " № "),
        ][kind]
        row(205, prefix+series+join+number, f"passport{kind}", [series, number])
    row(234, "Дата выдачи: 20.08.2019      Код подразделения: 000-123", size=11)
    row(289, line1)
    row(313, line2)
    row(337, "Дополнительной проверки материалов не требуется.")
    for i, label in enumerate((second,third)):
        s, a, b = names[(n+n//12+3+4*i)%len(names)][0].split()
        a, b = a[0]+".", b[0]+"."
        style = (n//2+2*i)%4
        value = [f"{s} {a}{b}", f"{s} {a} {b}", f"{a}{b} {s}", f"{a}{b}{s}"][style]
        if negative:
            row(399+29*i, label+": подпись отсутствует")
        else:
            row(399+29*i, label+": "+value, f"initials{style}", [value])
    row(465, "Приложение: 2 листа. Срок хранения: 5 лет.", size=11)
    row(509, "Синтетические данные для проверки обезличивания", font="Sans", size=10, color="#136862")
    c.save()
    return buf.getvalue(), tokens


def scan(plain, mode, angle, skew):
    weak = mode == "poor"
    raw = subprocess.check_output(["pdftoppm", "-r", "105" if weak else "220",
                                   "-singlefile", "-gray", "-"], input=plain)
    with Image.open(io.BytesIO(raw)) as im:
        img = im.convert("L")
    if weak:
        img = img.rotate(skew, Image.Resampling.BICUBIC, fillcolor=255)
        img = img.filter(ImageFilter.GaussianBlur(.55))
    img = img.rotate(-angle, expand=True)
    jpg = io.BytesIO()
    img.save(jpg, "JPEG", quality=42 if weak else 90)
    size = (H,W) if angle%180 else (W,H)
    raster = io.BytesIO()
    c = Canvas(raster, pagesize=size, invariant=1)
    c.drawImage(ImageReader(jpg), 0, 0, *size)
    if mode == "hidden":
        line = c.beginText(30,60)
        line.setTextRenderMode(3)
        line.textLine("wrong invisible OCR layer")
        c.drawText(line)
    c.save()
    return raster.getvalue()


def generate():
    if OUT.exists() and any(OUT.iterdir()):
        raise FileExistsError("Reuse the existing cases.json and input PDFs or move work/quality first.")
    OUT.mkdir(parents=True, exist_ok=True)
    cases = []
    for j, template in enumerate(TEMPLATES):
        for i in range(17):
            ident = f"{template[0]}-{i+1:02}"
            pages, writer = [], PdfWriter()
            if i < 6 or i == 15:
                modes = [("text",0)]
            elif i < 14:
                modes = [("clean" if i < 10 else "poor",90*((i-6)%4))]
            elif i == 14:
                modes = [("text",0), ("hidden",90*((j+1)%4))]
            else:
                modes = [("clean",90*j)]
            for k, (mode, angle) in enumerate(modes):
                plain, tokens = original(template, 18*j+(18 if k else i+1), i>=15)
                skew = (-2.0,1.5,-1.25,2.25)[(j+i)%4] if mode=="poor" else 0
                data = plain if mode=="text" else scan(plain, mode, angle, skew)
                pg = PdfReader(io.BytesIO(data)).pages[0]
                if mode=="text" and template[1] not in pg.extract_text():
                    raise ValueError("Font extraction failed "+ident)
                writer.add_page(pg)
                pages.append(dict(mode=mode, angle=angle, skew=skew, tokens=tokens))
            packet = io.BytesIO()
            writer.write(packet)
            content = packet.getvalue()
            (OUT/(ident+".pdf")).write_bytes(content)
            cases.append(dict(id=ident, sha=hashlib.sha256(content).hexdigest(), pages=pages))
    (BASE/"cases.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    print(len(cases), "documents generated")


if __name__ == "__main__":
    generate()
