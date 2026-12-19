"""Exercise parallel scan/export with the generated labelled PDFs as one document."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf as fitz

from run import BASE, ROOT, HOME, ask, digest
from score import measure


def assemble(target):
    records = []
    count = 0
    with fitz.open() as book:
        for folder in (BASE, BASE/"additional", BASE/"validation"):
            cases = json.loads((folder/"cases.json").read_text(encoding="utf-8"))
            for case in cases:
                path = folder/"input"/(case["id"]+".pdf")
                if digest(path) != case["sha"]:
                    raise ValueError("Changed fixture: " + case["id"])
                with fitz.open(path) as src:
                    if len(src) != len(case["pages"]):
                        raise ValueError("Incorrect page count")
                    book.insert_pdf(src)
                count += 1
                records.extend((case["id"], i, truth)
                               for i, truth in enumerate(case["pages"], 1))
        book.save(target)
    print(count, "fixtures,", len(records), "pages", flush=True)
    return records


def check(folder):
    source, target = folder/"input.pdf", folder/"output.pdf"
    records = assemble(source)
    code = b"".join((ROOT/"Anonymizer"/n).read_bytes()+b"\n" for n in ("core.py", "worker.py"))
    cmd = [sys.executable, "-I", "-B", "-u", "-X", "utf8", "-c",
           f"import sys;engine_source=sys.stdin.buffer.read({len(code)});exec(compile(engine_source,'engine','exec'))",
           str(HOME)]
    with subprocess.Popen(cmd, cwd=HOME, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        try:
            p.stdin.write(code)
            count = ask(p, "open", path=str(source))["count"]
            pages = ask(p, "scan", types=["PERSON", "PASSPORT"], angles=[None]*count)["pages"]
            print("Scanned", len(pages), "pages", flush=True)
            result = ask(p, "save", path=str(target), cap=False, pages=pages)
            if result["kind"] != "ok":
                raise RuntimeError(result["message"])
        finally:
            p.stdin.close()
            p.wait(timeout=30)
    stats, fields = [], []
    with fitz.open(source) as src, fitz.open(target) as out:
        for original, saved, found, (name, number, truth) in zip(src, out, pages, records, strict=True):
            row, hits = measure(original, saved, truth, found, dict(document=name, page=number))
            stats.append(row)
            fields.extend(hits)
    full = sum(f["state"] == "full" for f in fields)
    upright = sum(row["upright"] for row in stats)
    print(full, "/", len(fields), "fields fully covered,", upright, "/", len(stats),
          "upright, extra boxes:", sum(row["false"] for row in stats))
    if not fields or full != len(fields) or upright != len(stats):
        raise SystemExit(1)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=BASE, prefix="test-batch-") as temp:
        check(Path(temp))
