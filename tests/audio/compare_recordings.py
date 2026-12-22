"""Local comparison on a directory of MP3s. Never print paths or transcripts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Anonymizer" / "audio"))
from speech import MODELS, load_model, offline_worker, recognize, require_local

ORDER = ("large-v3-turbo", "small", "medium")


def clock(sec):
    t = max(0, int(sec))
    return f"{t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d}"


def fingerprint(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def store(path, text):
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def recordings(folder):
    paths = [require_local(p) for p in sorted(require_local(folder).glob("*.mp3"))]
    if not 1 <= len(paths) <= 99 or not all(p.is_file() for p in paths):
        raise ValueError("Expected 1–99 local MP3s")
    return paths


def check_results(out, paths):
    # Allow partial runs, but never mix results from different recordings.
    known = {f"{i:02d}-{name}.json": (i, name)
             for i in range(1, len(paths)+1) for name in ORDER}
    hashes = {}
    for file in out.glob("[0-9][0-9]-*.json"):
        if file.name not in known:
            raise ValueError("Unexpected results. Choose a new run name")
        i, name = known[file.name]
        if i not in hashes:
            hashes[i] = fingerprint(paths[i-1])
        old = json.loads(file.read_text("utf8"))
        if old["sha256"] != hashes[i] or old["index"] != i or old["model"] != name:
            raise ValueError("Stale results. Choose a new run name")


def worker(paths, out, name):
    offline_worker()
    import av
    av.logging.set_level(av.logging.PANIC)
    model = None
    for num, path in sorted(enumerate(paths, 1), key=lambda pair: pair[1].stat().st_size):
        result = out / f"{num:02d}-{name}.json"
        sha = fingerprint(path)
        if result.exists():
            old = json.loads(result.read_text(encoding="utf8"))
            if old["sha256"] != sha or old["model"] != name:
                raise ValueError("Audio changed, choose a new output directory")
            continue
        if model is None:
            t = time.perf_counter()
            model = load_model(name, 6)
            load = round(time.perf_counter() - t, 3)
            print("loaded", name, load, flush=True)
        print("start", name, num, time.strftime("%H:%M:%S"), flush=True)
        t = time.perf_counter()
        duration, segments = recognize(model, path)
        elapsed = round(time.perf_counter() - t, 3)
        if fingerprint(path) != sha:
            raise RuntimeError("Input changed during recognition")
        data = []
        for s in segments:
            data.append(dict(start=s.start, end=s.end, text=s.text.strip(),
                             logprob=round(float(s.avg_logprob), 4),
                             words=[[w.start, w.end, w.word, round(float(w.probability), 4)]
                                    for w in s.words or []]))
        ntokens = sum(len(re.findall(r"[а-яёa-z0-9]+", s["text"].lower())) for s in data)
        record = dict(index=num, sha256=sha, model=name, duration=round(duration, 3),
                      elapsed=elapsed, load=load, tokens=ntokens, segments=data)
        store(result, json.dumps(record, ensure_ascii=False))
        print("done", name, num, round(duration, 2), elapsed, len(data), ntokens, flush=True)


def export_text(out):
    for path in out.glob("[0-9][0-9]-*.json"):
        obj = json.loads(path.read_text(encoding="utf8"))
        lines = ["ЧЕРНОВИК • Содержит исходные данные • Требует сверки с аудио",
                 f"Запись {obj['index']}  —  {obj['model']}", ""]
        lines.extend(f"[{clock(s['start'])}] {s['text']}" for s in obj["segments"])
        store(path.with_suffix(".txt"), "\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("run", help="New subdirectory name under work/audio")
    ap.add_argument("--worker", choices=MODELS, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if not re.fullmatch("[a-z0-9_-]+", args.run):
        ap.error("Invalid run name")
    paths = recordings(args.folder)
    out = ROOT / "work" / "audio" / args.run
    out.mkdir(exist_ok=True, parents=True)
    if args.worker:
        worker(paths, out, args.worker)
    else:
        check_results(out, paths)
        for name in ORDER:
            cmd = [sys.executable, "-I", "-B", "-X", "utf8", "-u", __file__,
                   str(args.folder), args.run, "--worker", name]
            if subprocess.call(cmd):
                raise SystemExit("Worker failed. Correct the issue and rerun to resume.")
            export_text(out)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Local comparison failed:", type(error).__name__, file=sys.stderr)
        sys.exit(1)
