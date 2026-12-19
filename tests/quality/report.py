"""Offline HTML index for synthetic PDFs, built from score.py results."""
from html import escape
from collections import Counter


def report(folder, files, pages, fields):
    positives = [f for f in files if f["entities"]]
    complete = sum(f["complete"]==f["entities"] for f in positives)
    scans = [p for p in pages if p["mode"]!="text"]
    boxes = sum(p["boxes"] for p in pages)
    extra = sum(p["false"] for p in pages)
    lost = {f["document"] for f in fields if f["weakest"]==0}
    capped = sum(f["status"]=="error" for f in files)
    modes = dict(text="Текст", clean="Скан", poor="Наклон и размытие", hidden="Скрытый слой")
    kinds = dict(full="Полное ФИО", initials="Фамилия с инициалами", passport="Паспорт")
    def rate(a,b):
        return f"{a} / {b} · {100*a/b:.1f}%".replace(".",",") if b else "—"
    def summary(label, rows):
        counts = Counter(f["state"] for f in rows)
        return (f"<tr><td>{label}</td><td>{rate(counts['full'],len(rows))}</td>"
                f"<td>{counts['partial']}</td><td>{counts['miss']}</td></tr>")
    categories = "".join(summary(title, [f for f in fields if f["category"]==key])
                         for key,title in kinds.items())
    by_mode = "".join(summary(title, [f for f in fields if f["mode"]==key])
                      for key,title in modes.items())
    head = "<th>Полностью</th><th>Частично</th><th>Пропущено</th>"
    rows = []
    for file in sorted(files, key=lambda f:(f["document"] not in lost, f["complete"]==f["entities"],f["document"])):
        name = file["document"]
        group = [p for p in pages if p["document"]==name]
        failed = [f for f in fields if f["document"]==name and f["state"]!="full"]
        label = "Пропуск" if name in lost else "Край маски" if failed else "Закрыто" if file["entities"] else "Контроль"
        if any(p["extras"] or p["false"] for p in group):
            label += " · лишняя маска"
        color = "danger" if name in lost else "warn" if failed else "ok"
        detail = "<br>".join(f'Стр. {f["page"]} · {escape(f["value"])}<br><small>{escape(f["details"])}</small>'
                             for f in failed)
        path = "uncapped/" if file["status"]=="error" else ""
        result = "Без ограничения" if path else "Копия"
        link = f'<a href="{path}{name}.pdf">{result}</a>' if file["bytes_out"] else "Нет масок"
        mode = " + ".join(modes[p["mode"]]+(f' {p["rotation"]}°' if p["rotation"] else "") for p in group)
        rows.append(f'<tr><td><a href="../input/{name}.pdf">{name}</a><br><small>{mode}</small></td>'
                    f'<td class="{color}">{label}</td><td>{detail or "—"}</td><td>{link}</td></tr>')
    html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<title>Анонимайзер PDF · Проверка масок</title>
<style>
body{{margin:36px auto;padding:0 4%;max-width:1080px;font:16px/1.5 'Segoe UI',sans-serif;color:#162e40;background:#f4f7f8}}
h1{{font-size:34px;margin:0}}h2{{margin:30px 0 8px}}a,.ok{{color:#006c65}} .warn{{color:#875400}}
.danger{{color:#a52d28;font-weight:600}} small,footer{{color:#52687a}} table{{width:100%;border-collapse:collapse;background:white}}
th,td{{padding:11px;text-align:left;border-bottom:1px solid #dbe4e9}}th{{background:#163346;color:white}}
section{{display:flex;gap:24px;flex-wrap:wrap}}section div{{flex:1;background:white;padding:16px;border-top:4px solid #007a72}}
b{{display:block;font-size:25px}}tr{{break-inside:avoid}}footer{{padding:20px 0}}tr:hover{{background:#edf6f4}}
</style>
<small>АНОНИМАЙЗЕР PDF &nbsp; / &nbsp; СИНТЕТИЧЕСКИЙ НАБОР &nbsp; / &nbsp; {escape(folder.name)}</small>
<h1>Проверка обезличивания</h1>
<p>{len(files)} документов · {len(pages)} страницы · автоматический поиск ФИО и паспортов без ручных правок</p>
<section><div><b>{rate(sum(f['state']=='full' for f in fields),len(fields))}</b>полностью закрытых полей</div>
<div><b>{complete} из {len(positives)}</b>документов со всеми полями под масками</div>
<div><b>{len(lost)}</b>документов с открытым словом, инициалами или номером</div></section>
<h2>По типу данных</h2><table><tr><th>Поле</th>{head}</tr>{categories}</table>
<h2>По типу страницы</h2><table><tr><th>Источник</th>{head}</tr>{by_mode}</table>
<p>Правильная ориентация сканов — {sum(p["upright"] for p in scans)} из {len(scans)}.
Маски вне целевых данных — {extra} из {boxes}.
Для {capped} файлов пришлось повторить экспорт без ограничения размера.</p>
<p>Поле засчитывается, если маски покрывают все тёмные пиксели слов в эталонной разметке.
Даже небольшая открытая часть буквы даёт частичный результат. В списке показана доля закрытых пикселей
каждого проблемного слова. Полнота на этих шаблонах не гарантирует качество на реальных документах.</p>
<h2>Сравнение оригиналов и копий</h2>
<p>Слева открывается исходный PDF, справа — автоматический результат. Первыми идут документы с пропусками.</p>
<table><tr><th>Оригинал</th><th>Проверка</th><th>Неполное покрытие</th><th>Результат</th></tr>
{''.join(rows)}</table><footer>Таблицы для анализа &nbsp;
<a href="fields.csv">Поля</a> · <a href="pages.csv">Страницы</a> · <a href="files.csv">Файлы</a></footer></html>"""
    (folder/"report.html").write_text(html, encoding="utf-8")
