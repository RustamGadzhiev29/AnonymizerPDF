"""Pair the same labelled fields in two completed runs. All links stay local."""
import csv
import json
import sys
from html import escape

from run import BASE

STATE = {"miss": "Пропуск", "partial": "Частично", "full": "Полностью"}
RANK = {"miss": 0, "partial": 1, "full": 2}
LABEL = {"full": "Полные ФИО", "initials": "Фамилии с инициалами", "passport": "Паспорта",
         "text": "Текстовые страницы", "clean": "Чёткие сканы",
         "poor": "Наклон и размытие", "hidden": "Ошибочный скрытый слой"}


def table(folder, name, *keys):
    with (folder/(name+".csv")).open(encoding="utf-8-sig", newline="") as stream:
        result = {}
        for row in csv.DictReader(stream, delimiter=";"):
            key = tuple(row[k] for k in keys)
            if key in result:
                raise ValueError(("Duplicate", key))
            result[key] = row
        return result


class Run:
    def __init__(self, folder):
        self.folder = folder
        self.versions = json.loads((folder/"versions.json").read_text("utf-8"))
        self.fields = table(folder, "fields", "document", "page", "variant", "value")
        self.pages = table(folder, "pages", "document", "page")
        self.files = table(folder, "files", "document")

    def link(self, document, page, text):
        status = self.files[document,]["status"]
        if status == "empty":
            return "Нет масок"
        path = self.folder.name + ("/uncapped/" if status == "error" else "/")
        return f'<a href="../{escape(path+document)}.pdf#page={int(page)}">{text}</a>'

    def metrics(self):
        rows = list(self.fields.values())
        result = {"Все поля": (sum(r["state"]=="full" for r in rows),len(rows))}
        for key, label in LABEL.items():
            group = [r for r in rows if key in (r["category"],r["mode"])]
            result[label] = (sum(r["state"]=="full" for r in group),len(group))
        files = [f for f in self.files.values() if int(f["entities"])]
        result["Файлы со всеми полями под масками"] = (
            sum(f["complete"]==f["entities"] for f in files),len(files))
        result["Файлы с целым открытым словом или номером"] = (
            len({r["document"] for r in rows if float(r["weakest"])==0}),len(files))
        result["Копии в пределах размера оригинала"] = (sum(f["status"]=="ok" for f in files),len(files))
        scans = [p for p in self.pages.values() if p["mode"]!="text"]
        result["Верная ориентация сканов"] = (sum(p["upright"]=="True" for p in scans),len(scans))
        result["Маски без целевых символов"] = (sum(int(p["false"]) for p in self.pages.values()),
                                               sum(int(p["boxes"]) for p in self.pages.values()))
        result["Страницы с задетыми обычными словами"] = (
            sum(bool(p["extras"]) for p in self.pages.values()),len(self.pages))
        return result


def fraction(pair):
    a,b = pair
    return f"{a} / {b} &nbsp; {100*a/b:.1f} %".replace(".",",") if b else "—"


def compare(before, after):
    if before.folder.parent != after.folder.parent or before.versions["cases"] != after.versions["cases"]:
        raise ValueError("Different ground truth")
    for name in ("fields","pages","files"):
        if getattr(before,name).keys() != getattr(after,name).keys():
            raise ValueError("Mismatched "+name)
    old, new = before.metrics(), after.metrics()
    summary = []
    for label in old:
        print(label,old[label],new[label])
        summary.append(f"<tr><td>{label}</td><td>{fraction(old[label])}</td><td>{fraction(new[label])}</td></tr>")
    changes = []
    improved = worse = 0
    for key, previous in before.fields.items():
        doc,page,variant,value = key
        current = after.fields[key]
        a,b = previous["state"], current["state"]
        improved += RANK[b] > RANK[a]
        worse += RANK[b] < RANK[a]
        if a == b == "full":
            continue
        cells = []
        for run, row in ((before,previous),(after,current)):
            label = STATE[row["state"]]
            link = run.link(doc,page,label)
            cells.append(f'<td>{link}<br><small>{escape(row["details"])}</small></td>')
        changes.append(f'<tr><td><a href="../input/{escape(doc)}.pdf#page={page}">{escape(doc)} · {page}</a>'
                       f'<br>{escape(value)}</td>{"".join(cells)}</tr>')
    print("Improved",improved,"worse",worse)
    html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<title>Анонимайзер PDF · Сравнение прогонов</title>
<style>
body{{background:#f4f7f8;color:#172f43;font:16px/1.5 'Segoe UI',sans-serif;max-width:1060px;padding:28px 4%;margin:auto}}
a{{color:#00645e;text-underline-offset:3px}}h1{{margin:6px 0 16px;font-size:32px}}
small{{color:#50697a}}h2{{font-size:22px;margin:32px 0 8px}}
table{{width:100%;border-collapse:collapse;background:white}}th,td{{text-align:left;padding:10px 14px;
border-bottom:1px solid #dde7eb;width:30%}}th:first-child,td:first-child{{width:40%}}
th{{background:#163346;color:white}}tr:hover{{background:#e7f5f2}}tr{{break-inside:avoid}}
strong{{color:#00645e}}.score{{background:#dff4ed;padding:16px;border-left:4px solid #00897b}}
</style><small>АНОНИМАЙЗЕР PDF &nbsp; / &nbsp; КОНТРОЛЬ КАЧЕСТВА</small>
<h1>Сравнение на одинаковых документах</h1>
<p class="score">Полностью закрыто &nbsp; <strong>{fraction(old['Все поля'])} → {fraction(new['Все поля'])}</strong>
<br>Полей с улучшением — {improved}. С ухудшением — {worse}.</p>
<p>Синтетические PDF · {len(before.files)} документов · {len(before.pages)} страницы.
Для зачёта поля маски должны закрыть все тёмные пиксели в размеченных словах.
В сравнении участвуют и копии, для которых пришлось снять ограничение размера.</p>
<table><tr><th>Показатель</th><th>До</th><th>После</th></tr>{''.join(summary)}</table>
<p><a href="../{escape(before.folder.name)}/report.html">Первый отчёт</a> &nbsp; · &nbsp;
<a href="report.html">Повторный отчёт</a></p>
<h2>Все поля с ошибкой хотя бы в одном прогоне</h2>
<p>Выберите ссылку для открытия соответствующей страницы PDF. Процент под ссылкой показывает,
какая часть проблемного слова закрыта масками. Полный результат на шаблонах не гарантирует
отсутствия пропусков в других документах.</p>
<table><tr><th>Оригинал и поле</th><th>До</th><th>После</th></tr>{''.join(changes)}</table></html>"""
    (after.folder/"comparison.html").write_text(html,encoding="utf-8")


if __name__ == "__main__":
    compare(Run(BASE/sys.argv[1]),Run(BASE/sys.argv[2]))
