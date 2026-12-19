"""Compare Tesseract recognition of ordinary words in a pair of exports."""
from collections import Counter
import csv
import json
import re
import sys

import pymupdf as fitz
from run import BASE, HOME, ROOT

sys.path.insert(0, str(ROOT/"Anonymizer"))
from core import ocr_words, render


def lexemes(text):
    return Counter(re.findall("[а-яё]{3,}", text.lower()))


def matches(path, gold):
    with fitz.open(path) as doc:
        if len(doc) != 1:
            raise ValueError("Expected a single-page fixture")
        pix, _ = render(doc[0], 300, 0)
        words, _ = ocr_words(pix, HOME/"tessdata")
        return (lexemes(" ".join(w[4] for w in words)) & gold).total()


def check(old, new):
    cases = json.loads((old.parent/"cases.json").read_text("utf8"))
    rows = []
    for case in cases:
        if len(case["pages"]) != 1 or case["pages"][0]["mode"] != "poor":
            continue
        gold = lexemes(" ".join(t[0] for t in case["pages"][0]["tokens"] if not t[1]))
        name = case["id"]+".pdf"
        before = matches(old/"uncapped"/name, gold)
        after = matches(new/name, gold)
        rows.append((name, gold.total(), before, after))
        print(*rows[-1], flush=True)
    with (new/"readability.csv").open("w",newline="",encoding="utf-8-sig") as out:
        writer = csv.writer(out, delimiter=";")
        writer.writerow(["document","words","previous","current"])
        writer.writerows(rows)
    print("Counts", [sum(r[k] for r in rows) for k in (1,2,3)])


if __name__ == "__main__":
    check(BASE/sys.argv[1],BASE/sys.argv[2])
