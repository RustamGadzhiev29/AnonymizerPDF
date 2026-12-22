"""Build an offline HTML review from local compare_recordings.py output."""
import argparse
from itertools import combinations
import json
import os
from pathlib import Path
import re
from urllib.parse import quote
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_recordings import ROOT, ORDER, clock, fingerprint, recordings, store, require_local


def tokens(text):
    return re.findall("[а-яa-z0-9]+", text.lower().replace("ё", "е"))


def edits(a, b):
    """Exact Levenshtein distance between word sequences, using bit vectors."""
    if len(a) > len(b):
        a, b = b, a
    size = len(a)
    if not size:
        return len(b)
    masks = {}
    for i, word in enumerate(a):
        masks[word] = masks.get(word, 0) | (1 << i)
    last = 1 << (size - 1)
    positive, negative = -1, 0
    distance = size
    for word in b:
        equal = masks.get(word, 0)
        vertical = equal | negative
        diagonal = (((equal & positive) + positive) ^ positive) | equal
        plus = negative | ~(diagonal | positive)
        minus = positive & diagonal
        if plus & last:
            distance += 1
        if minus & last:
            distance -= 1
        positive = (minus << 1) | ~(vertical | ((plus << 1) | 1))
        negative = vertical & ((plus << 1) | 1)
    return distance


def difference(a, b):
    if not a and not b:
        return None
    return round(100 * edits(a, b) / max(len(a), len(b)), 1)


def repeated_words(seq):
    """Flag 12+ consecutive words made of at least three identical units."""
    longest = 0
    # Compare each word with one a fixed number of positions behind it.
    for width in range(1, min(20, len(seq) // 3) + 1):
        run = 0
        for j in range(width, len(seq)):
            run = run + 1 if seq[j] == seq[j-width] else 0
            if run >= 2 * width:
                longest = max(longest, width * (1 + run // width))
    return longest if longest >= 12 else 0


def blocks(records, duration):
    # Split near 20 s, preferring boundaries where no model has speech.
    words = []
    for record in records:
        timed = []
        for seg in record["segments"]:
            parts = seg["words"]
            if not parts or tokens("".join(w[2] for w in parts)) != tokens(seg["text"]):
                parts = [[seg["start"], seg["end"], " " + seg["text"], None]]
            timed.extend(parts)
        words.append(timed)
    edges = [0]
    while duration - edges[-1] > 28:
        target = edges[-1] + 20
        nearby = [(s, e) for row in words for s, e, *_ in row if s < target + 6 and e > target - 6]

        def cost(t):
            penalty = sum(max(0, min(t - s, e - t) + .3) for s, e in nearby)
            return penalty + .04 * abs(t - target)
        edges.append(round(min((target + i / 10 for i in range(-40, 41)), key=cost), 2))
    edges.append(duration)
    rows = []
    for i, (left, right) in enumerate(zip(edges, edges[1:])):
        versions = []
        for row in words:
            parts = [w[2] for w in row if (not i or sum(w[:2])/2 >= left)
                     and (i == len(edges)-2 or sum(w[:2])/2 < right)]
            versions.append("".join(parts).strip())
        seq = [tokens(s) for s in versions]
        gaps = [difference(x, y) for x, y in combinations(seq, 2)]
        rows.append(dict(start=left, end=right, texts=versions,
                         repeats=[repeated_words(s) for s in seq],
                         gap=max((g for g in gaps if g is not None), default=0),
                         missing=any(not v for v in seq) and any(seq)))
    return rows


def timed_reference(path, duration):
    text = require_local(path).read_text("utf-8-sig")
    def stamp(value):
        h, m, s = map(int, value.split(":"))
        return 3600*h + 60*m + s
    result = []
    for line in text.splitlines():
        match = re.fullmatch(r"\s*\[(\d{2}:\d{2}:\d{2})\s*[-–]\s*(\d{2}:\d{2}:\d{2})\]\s*(.*)", line)
        if not match:
            if result and line.strip():
                raise ValueError("Unexpected reference continuation")
            continue
        a, b = stamp(match[1]), stamp(match[2])
        if a > b or b > duration + 2 or (result and a < result[-1][0]):
            raise ValueError("Invalid reference time range")
        result.append([a, b, match[3]])
    if not result:
        raise ValueError("No timed lines")
    return result


def compare_reference(path, rows, seq, duration):
    ref = timed_reference(path, duration)
    words = tokens(" ".join(line[2] for line in ref))
    if not words:
        raise ValueError("No reference words")
    for row in rows:
        row["reference"] = [[clock(a), clock(b), text] for a,b,text in ref
                            if a < row["end"] and max(b, a+.01) > row["start"]]
    return dict(refcount=len(words), lines=len(ref), changes=[edits(words, s) for s in seq])


def audio_source(path, out):
    try:
        return quote(Path(os.path.relpath(path, out)).as_posix())
    except ValueError:  # A different local Windows drive.
        return path.as_uri()


def prepare(folder, out, reference=None):
    paths = recordings(folder)
    out = require_local(out)
    if reference is not None:
        reference = require_local(reference)
    items = []
    for i, path in enumerate(paths, 1):
        records = []
        sha = fingerprint(path)
        for name in ORDER:
            r = json.loads((out/f"{i:02d}-{name}.json").read_text("utf8"))
            if r["sha256"] != sha or r["model"] != name or r["index"] != i:
                raise ValueError("Input or model mismatch")
            records.append(r)
        duration = records[0]["duration"]
        if not duration or not all(r["duration"] == duration for r in records):
            raise ValueError("Duration mismatch")
        seq = [tokens(" ".join(s["text"] for s in r["segments"])) for r in records]
        rows = blocks(records, duration)
        for j, full in enumerate(seq):
            if full != tokens(" ".join(row["texts"][j] for row in rows)):
                raise ValueError("Inconsistent review text")
        metrics = {}
        if reference is not None:
            metrics = compare_reference(reference / (path.stem + ".txt"), rows, seq, duration)
        items.append(dict(index=i, name=path.name, **metrics,
                          source=audio_source(path, out),
                          duration=duration, rows=rows,
                          sizes=[len(w) for w in seq],
                          times=[r["elapsed"] for r in records],
                          pairs=[difference(a,b) for a,b in combinations(seq,2)]))
    return items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("run")
    parser.add_argument("--reference", type=Path, help="Matching UTF-8 timestamped TXT files")
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9_-]+", args.run):
        parser.error("Invalid run name")
    out = ROOT / "work" / "audio" / args.run
    data = prepare(args.folder, out, args.reference)
    template = Path(__file__).with_name("review.html").read_text("utf8")
    body = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    store(out / "review.html", template.replace("/*DATA*/[]", body))
    stats = [{k:v for k,v in item.items() if k not in ("name", "source", "rows")}
             | dict(rows=len(item["rows"]),
                    repeats=[sum(r["repeats"][j] > 0 for r in item["rows"]) for j in range(len(ORDER))],
                    gaps=sum(r["gap"] >= 35 for r in item["rows"]),
                    missing=sum(r["missing"] for r in item["rows"])) for item in data]
    store(out/"summary.json", json.dumps({"order": ORDER, "files":stats}, indent=2))
    print(stats)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Local report failed:", type(error).__name__, file=sys.stderr)
        sys.exit(1)
