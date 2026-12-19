"""Four additional one-page examples. Kept separate from the original corpus."""
import hashlib
import json

from generate import BASE, original, scan

NAMES = [
 ("Березин Максим Олегович","Березину Максиму Олеговичу"),
 ("Фомин Тимур Павлович","Фомину Тимуру Павловичу"),
 ("Шу Алина Игоревна","Шу Алине Игоревне"),
 ("Громова Вера Андреевна","Громовой Вере Андреевне"),
 ("Логинов Денис Борисович","Логинову Денису Борисовичу"),
 ("Карпова Алла Леонидовна","Карповой Алле Леонидовне"),
 ("Ву Андрей Витальевич","Ву Андрею Витальевичу"),
 ("Павлов Степан Антонович","Павлову Степану Антоновичу"),
 ("Шмелёв Яков Семёнович","Шмелёву Якову Семёновичу"),
 ("Зимина Олеся Юрьевна","Зиминой Олесе Юрьевне"),
 ("Су Эмма Ильинична","Су Эмме Ильиничне"),
 ("Романова Таисия Игоревна","Романовой Таисии Игоревне")]
TEMPLATE = ("new","Акт осмотра","Заявитель","Инспектор","Специалист",
          "Оборудование осмотрено в присутствии комиссии.",
          "Результаты проверки внесены в журнал учёта.")

SAMPLES = [("text",0,0,3), ("clean",180,0,6), ("poor",270,-2.5,9), ("poor",90,2.75,12)]


def generate(folder):
    output = folder/"input"
    output.mkdir(parents=True)
    cases = []
    for i, (mode, angle, skew, n) in enumerate(SAMPLES,1):
        data,tokens = original(TEMPLATE,n,False,names=NAMES)
        if mode != "text":
            data = scan(data,mode,angle,skew)
        name = f"inspection-{i}"
        (output/(name+".pdf")).write_bytes(data)
        page = dict(mode=mode, angle=angle, skew=skew, tokens=tokens)
        cases.append(dict(id=name, sha=hashlib.sha256(data).hexdigest(), pages=[page]))
    (folder/"cases.json").write_text(json.dumps(cases,ensure_ascii=False),encoding="utf8")


if __name__ == "__main__":
    generate(BASE/"additional")
