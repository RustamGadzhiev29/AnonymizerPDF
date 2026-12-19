"""Run the same isolated Python worker and protocol as LocalEngine.cs."""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "work/quality"
HOME = Path(os.environ["LOCALAPPDATA"]) / "pii-local"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def ask(p, op, **params):
    p.stdin.write((json.dumps(dict(op=op, **params))+"\n").encode())
    p.stdin.flush()
    for line in p.stdout:
        if not line.startswith(b"APP "):
            continue
        msg = json.loads(line[4:])
        if msg["kind"] != "progress":
            if msg["kind"] != "ok" and op != "save":
                raise RuntimeError(msg)
            return msg
    raise RuntimeError("Worker stopped")


def main(retry=None):
    dest = BASE / (retry or time.strftime("run-%Y%m%d-%H%M%S"))
    if not retry:
        dest.mkdir()
    print(dest)
    cases = json.loads((BASE/"cases.json").read_text("utf-8"))
    code = b"".join((ROOT/"Anonymizer"/name).read_bytes()+b"\n" for name in ("core.py","worker.py"))
    meta = dict(engine=hashlib.sha256(code).hexdigest(), python=sys.version,
                model=digest(HOME/"models/rubert/model.safetensors"), cases=digest(BASE/"cases.json"))
    if retry:
        if meta != json.loads((dest/"versions.json").read_text("utf-8")):
            raise ValueError("Different engine, model, Python or fixtures")
        (dest/"uncapped").mkdir(exist_ok=True)
    else:
        (dest/"versions.json").write_text(json.dumps(meta,indent=2), encoding="utf-8")
    cmd = [sys.executable,"-I","-B","-u","-X","utf8","-c",
           f"import sys;engine_source=sys.stdin.buffer.read({len(code)});exec(compile(engine_source,'engine','exec'))",str(HOME)]
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    with subprocess.Popen(cmd, cwd=HOME, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        try:
            p.stdin.write(code)
            for case in cases:
                start = time.perf_counter()
                name = case["id"]
                if retry:
                    data = json.loads((dest/(name+".json")).read_text("utf-8"))
                    if (data["save"] or {}).get("kind") != "error":
                        continue
                    output = dest/"uncapped"/(name+".pdf")
                    if output.exists():
                        continue
                path = BASE/"input"/(name+".pdf")
                if digest(path) != case["sha"]:
                    raise ValueError(name)
                n = ask(p, "open", path=str(path))["count"]
                if retry:
                    saved = ask(p, "save", path=str(output), cap=False, pages=data["pages"])
                    if saved["kind"] != "ok" or digest(path) != case["sha"]:
                        raise ValueError((name, saved))
                    print(name, saved, flush=True)
                    continue
                pages = ask(p, "scan", types=["PERSON","PASSPORT"], angles=[None]*n)["pages"]
                count = sum(len(pg["boxes"]) for pg in pages)
                save = None
                if count:
                    save = ask(p, "save", path=str(dest/(name+".pdf")), cap=True, pages=pages)
                result = dict(id=name, pages=pages, save=save, unchanged=digest(path)==case["sha"],
                              seconds=round(time.perf_counter()-start,2))
                (dest/(name+".json")).write_text(json.dumps(result,ensure_ascii=False), encoding="utf-8")
                print(name, count, (save or {}).get("kind","empty"), result["seconds"], flush=True)
        finally:
            p.stdin.close()
            p.wait(timeout=60)
    return dest


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    corpus = parser.add_mutually_exclusive_group()
    corpus.add_argument("--additional", action="store_true", help="Select the separate four-document set.")
    corpus.add_argument("--validation", action="store_true", help="Select the multi-page export checks.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--retry", help="Existing run name. Export failed saves separately without size cap.")
    group.add_argument("--complete", action="store_true", help="Run, retry and score this exact folder.")
    args = parser.parse_args()
    if args.additional:
        BASE = BASE/"additional"
    if args.validation:
        BASE = BASE/"validation"
    folder = main(args.retry)
    if args.complete:
        import score
        main(folder.name)
        score.main(folder)
