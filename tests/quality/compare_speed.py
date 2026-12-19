"""Compare two local WPF test folders. Print counts and page numbers only."""
import argparse
import json
from pathlib import Path

import pymupdf as fitz


def compare_masks(old, new):
    if not old or len(old) != len(new):
        raise ValueError("Different page counts or empty document")
    changes = {}
    for field in ("angle", "kinds", "boxes", "note"):
        changes[field] = [i for i, (a, b) in enumerate(zip(old, new), 1)
                          if a[field] != b[field]]
    return changes


def image_data(doc, page):
    images = page.get_images()
    if (len(images) != 1 or page.get_text().strip() or page.first_annot
            or page.first_widget or page.get_links()):
        raise ValueError(f"Unexpected page structure on page {page.number+1}")
    image = images[0]
    # Compare the encoded image and its placement, ignoring PDF file IDs.
    return (tuple(page.rect), page.rotation, image[2:7], page.read_contents(),
            doc.xref_stream_raw(image[0]))


def compare_exports(before, after, count):
    with fitz.open(before) as a, fitz.open(after) as b:
        if len(a) != count or len(b) != count or a.embfile_count() or b.embfile_count():
            raise ValueError("Invalid page count or attachments")
        return [i + 1 for i in range(count)
                if image_data(a, a[i]) != image_data(b, b[i])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    folders = (args.baseline, args.trial)
    if args.baseline.samefile(args.trial):
        parser.error("Use two different runs")
    old, new = [json.loads((d/"results.json").read_text(encoding="utf-8-sig")) for d in folders]
    changes = compare_masks(old, new)
    print("Pages:", len(old), "masks before/after:", *(sum(len(p["boxes"]) for p in pages)
                                                      for pages in (old, new)))
    print("Changed pages:", changes, flush=True)
    before, after = [d/"review-draft.pdf" for d in folders]
    print("Bytes before/after:", before.stat().st_size, after.stat().st_size)
    images = compare_exports(before, after, len(old))
    print("Changed exported images or placement:", images)
    if images or any(changes.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
