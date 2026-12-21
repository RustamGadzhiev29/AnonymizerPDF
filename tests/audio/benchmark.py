"""Compare Russian ASR locally. Aggregates only, no transcripts in logs or reports."""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Anonymizer" / "audio"))
from speech import MODELS, load_model, offline_worker, recognize, require_local


def tokens(s):
    return re.findall(r"[а-яa-z0-9]+", s.lower().replace("ё", "е"))


def distance(ref, hyp):
    prev = list(range(len(hyp) + 1))
    for i, a in enumerate(ref, 1):
        row = [i]
        for j, b in enumerate(hyp, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j-1] + (a != b)))
        prev = row
    return prev[-1]


def score(ref, predicted):
    truth, actual = tokens(ref), tokens(predicted)
    if not truth:
        raise ValueError("Reference has no words")
    return dict(words=len(truth), errors=distance(truth, actual))


def run(args):
    offline_worker()
    source = require_local(args.audio)
    ref = require_local(args.reference).read_text("utf-8-sig") if args.reference else None
    start = time.perf_counter()
    model = load_model(args.worker, args.threads)
    loaded = round(time.perf_counter() - start, 3)
    for attempt in range(1, args.runs + 1):
        start = time.perf_counter()
        duration, segments = recognize(model, source)
        elapsed = time.perf_counter() - start
        stats = dict(model=args.worker, attempt=attempt, threads=args.threads,
                     load_s=loaded, audio_s=round(duration, 3), processing_s=round(elapsed, 3),
                     speed=round(duration / elapsed, 3), segments=len(segments),
                     timestamped_words=sum(len(s.words or []) for s in segments))
        if ref is not None:
            stats.update(score(ref, " ".join(s.text for s in segments)))
            stats["wer_pct"] = round(100 * stats["errors"] / stats["words"], 2)
        print(json.dumps(stats), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("audio", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--models", nargs="+", choices=MODELS, default=MODELS)
    parser.add_argument("--worker", choices=MODELS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.runs < 1 or args.threads < 1:
        parser.error("Use positive run and thread counts")
    if args.worker:
        run(args)
        return
    # One process per model so memory is reclaimed between runs.
    out = ROOT / "work" / "audio"
    out.mkdir(exist_ok=True, parents=True)
    report = out / time.strftime("bench-%Y%m%d-%H%M%S.jsonl")
    with report.open("x", encoding="utf8") as log:
        print("Report", report.name, flush=True)
        for name in args.models:
            cmd = [sys.executable, "-I", "-B", "-X", "utf8", __file__, *sys.argv[1:],
                   "--worker", name]
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, encoding="utf8") as p:
                for line in p.stdout:
                    data = json.loads(line)
                    log.write(json.dumps(data) + "\n")
                    log.flush()
                    print(data, flush=True)
                if p.wait():
                    raise SystemExit(f"{name} failed. Completed measurements kept in {report.name}.")


if __name__ == "__main__":
    main()
