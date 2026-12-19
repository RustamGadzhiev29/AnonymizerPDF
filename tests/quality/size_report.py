"""Offline, paired PDF export comparison for test runs of a single dataset."""
import json
import sys
from html import escape

from compare import Run, compare
from run import BASE


def size(n):
    return f"{n:,}".replace(",","\u202f")


def report(old, new):
    compare(old, new)
    active = [key for key,f in new.files.items() if int(f["entities"])]
    previous = [key for key in active if old.files[key]["status"]=="error"]
    if any(old.files[k]["status"]=="empty" or new.files[k]["status"]=="empty" for k in active):
        raise ValueError("Export comparisons require both copies")
    def stats(keys):
        src = sum(int(new.files[k]["bytes_in"]) for k in keys)
        before = sum(int(old.files[k]["bytes_out"]) for k in keys)
        after = sum(int(new.files[k]["bytes_out"]) for k in keys)
        fit = [sum(r.files[k]["status"]=="ok" for k in keys) for r in (old,new)]
        print(len(keys),src,before,after,fit)
        return src,before,after,fit

    total,prev,curr,fit = stats(active)
    info = ""
    if previous:
        src,before,after,counts = stats(previous)
        info = (f"В прошлой версии {len(previous)} копий пришлось сохранить без ограничения. "
                f"Их общий объём изменился с {size(before)} до {size(after)} байт "
                f"при суммарном размере исходников {size(src)} байт.")
    rows = []
    for key in sorted(active,key=lambda k:(k not in previous,k)):
        name = key[0]
        meta = json.loads((new.folder/(name+".json")).read_text("utf8"))
        item = new.files[key]
        def copy(run):
            entry = run.files[key]
            mark = " *" if entry["status"]=="error" else ""
            return run.link(name,1,size(int(entry["bytes_out"]))) + mark
        ratio = int(item["bytes_out"])/int(item["bytes_in"])
        percent = f"{100*ratio:.1f}".replace(".",",")
        dpi = meta["save"].get("dpi",300)
        rows.append(f'<tr><td><a href="../input/{escape(name)}.pdf">{escape(name)}</a></td>'
                    f'<td>{size(int(item["bytes_in"]))}</td><td>{copy(old)}</td>'
                    f'<td>{copy(new)}</td><td>{percent} %</td><td>{dpi}</td></tr>')
    covered, num = new.metrics()["Все поля"]
    html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<title>Размер обезличенных PDF</title><style>
body{{max-width:1040px;margin:38px auto;padding:0 4%;font:16px/1.5 "Segoe UI",sans-serif;color:#183248;background:#f5f7f9}}
h1{{font-size:32px;margin:8px 0 18px}}section{{display:flex;gap:12px;flex-wrap:wrap}}
div{{padding:16px;flex:1;background:white;border-top:4px solid #098477}}b{{display:block;font-size:24px}}
a{{color:#00685f}}small{{color:#465c6d}}table{{width:100%;border-collapse:collapse;background:white}}
td,th{{text-align:right;padding:10px;border-bottom:1px solid #d5e2e6}}td:first-child,th:first-child{{text-align:left}}
th{{background:#17324a;color:white;position:sticky;top:0}}tr:hover{{background:#e2f4ef}}
</style><small>АНОНИМАЙЗЕР PDF &nbsp; / &nbsp; ПРОВЕРКА ЭКСПОРТА</small>
<h1>Размер копий до и после оптимизации</h1>
<section><div>Уложились в размер оригинала<b>{fit[0]} → {fit[1]} из {len(active)}</b></div>
<div>Объём всех копий, байт<b>{size(prev)} → {size(curr)}</b></div>
<div>Полностью закрытые поля<b>{covered} из {num}</b></div></section>
<p>{info}</p><p>Исходники с размеченными полями занимают {size(total)} байт.
Документы без персональных данных в таблицу не входят. Звёздочкой отмечены сохранения
без ограничения размера. В остальных случаях приложение проверяет размер каждого файла.</p>
<p><a href="comparison.html">Сравнение масок</a> &nbsp; · &nbsp; <a href="report.html">Отчёт по полям</a></p>
<p>Откройте исходник по названию или выберите размер, чтобы посмотреть соответствующую копию.
В таблице указаны байты и доля от размера исходника.</p>
<table><thead><tr><th>Документ</th><th>Оригинал</th><th>До</th><th>После</th><th>Доля</th><th>dpi</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></html>"""
    (new.folder/"sizes.html").write_text(html,encoding="utf8")


if __name__ == "__main__":
    report(Run(BASE/sys.argv[1]),Run(BASE/sys.argv[2]))
