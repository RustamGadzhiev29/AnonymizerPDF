"""Score the worker's boxes against original ink, independent of its OCR output."""
import csv
import json
import math
import sys
from collections import defaultdict
from contextlib import ExitStack

import numpy as np
import pymupdf as fitz

from run import BASE, digest
from report import report


def gray(page):
    pix = page.get_pixmap(dpi=300, colorspace=fitz.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def ink_pixels(image, token, skew):
    # The generator uses top-down points and a counterclockwise PIL rotation.
    h,w = image.shape
    k = 300/72
    x0,y0,x1,y1 = np.array(token[2:])*k
    a = math.radians(skew)
    c,s = math.cos(a), math.sin(a)
    xs = np.array([x0,x1,x1,x0])-w/2
    ys = np.array([y0,y0,y1,y1])-h/2
    xp,yp = c*xs+s*ys+w/2, -s*xs+c*ys+h/2
    left,top = math.floor(min(xp)), math.floor(min(yp))
    patch = image[top:math.ceil(max(yp)),left:math.ceil(max(xp))]
    y,x = np.where(patch < 145)
    x += left
    y += top
    dx,dy = x+.5-w/2, y+.5-h/2
    u,v = c*dx-s*dy+w/2, s*dx+c*dy+h/2
    keep = (u>=x0)&(u<x1)&(v>=y0)&(v<y1)
    if not keep.any():
        raise ValueError(("Empty word", token))
    return y[keep], x[keep]


def measure(original, output, truth, found, ident):
    angle = truth["angle"]
    image = np.rot90(gray(original), angle//90)
    if image.shape != (2250,1800):
        raise ValueError("Wrong page dimensions")
    turn = ((found["angle"]+angle)%360)//90
    h,w = image.shape[::-1] if turn%2 else image.shape
    masks = np.zeros((h,w), bool)
    saved = gray(output) if output is not None else None
    if saved is not None and (saved.shape != masks.shape or output.get_text().strip()
                              or output.first_annot or len(output.get_images()) != 1):
        raise ValueError(("Damaged output", ident))
    rects = []
    for l,t,r,b in found["boxes"]:
        x,y,xx,yy = math.floor(l*w),math.floor(t*h),math.ceil(r*w),math.ceil(b*h)
        masks[y:yy,x:xx] = True
        rects.append((x,y,xx,yy))
        # Ignore a 3-pixel border affected by resampling and JPEG.
        inner = saved[y+3:yy-3,x+3:xx-3]
        if not inner.size or (inner < 60).mean() < .98:
            raise ValueError(("Missing black area in PDF", ident, (x,y,xx,yy)))
    aligned = np.rot90(masks, turn)
    sensitive = np.zeros_like(image, bool)
    fields, extras = defaultdict(list), []
    for token in truth["tokens"]:
        word, key = token[:2]
        coords = ink_pixels(image, token, truth["skew"])
        fraction = float(aligned[coords].mean())
        if key:
            sensitive[coords] = True
            fields[key].append((word,fraction))
        elif fraction >= .20:
            extras.append(word)
    expected = np.rot90(sensitive, -turn)
    false = sum(not expected[y:b,x:r].any() for x,y,r,b in rects)
    page = dict(**ident, mode=truth["mode"], rotation=angle, correction=found["angle"],
                upright=turn==0, boxes=len(rects), false=false, extras=" | ".join(extras),
                note=found["note"])
    items = []
    for key, words in fields.items():
        cover = min(f for _,f in words)
        state = "full" if cover==1 else "partial" if any(f for _,f in words) else "miss"
        items.append(dict(**ident, mode=truth["mode"], category=key[:4] if key.startswith("full") else key[:-1],
                          variant=key, value=" ".join(word for word,_ in words), state=state,
                          weakest=round(cover,6), details=" | ".join(f"{word} {f:.2%}" for word,f in words if f<1)))
    if fields and len(items)!=4:
        raise ValueError(("Bad labels",ident))
    return page, items


def write(folder, name, rows):
    with (folder/name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, delimiter=";", fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def main(folder):
    base = folder.parent
    versions = json.loads((folder/"versions.json").read_text("utf-8"))
    if digest(base/"cases.json") != versions["cases"]:
        raise ValueError("Dataset changed")
    cases = json.loads((base/"cases.json").read_text("utf-8"))
    pages, fields, files = [], [], []
    for case in cases:
        name = case["id"]
        data = json.loads((folder/(name+".json")).read_text("utf-8"))
        src = base/"input"/(name+".pdf")
        if not data["unchanged"] or digest(src)!=case["sha"] or name != data["id"]:
            raise ValueError(("Input changed",name))
        save = data["save"] or {}
        status = save.get("kind","empty")
        target = (folder/"uncapped" if status=="error" else folder)/(name+".pdf")
        if status=="ok" and target.stat().st_size>src.stat().st_size:
            raise ValueError(("Size limit exceeded",name))
        with ExitStack() as stack:
            doc = stack.enter_context(fitz.open(src))
            out = stack.enter_context(fitz.open(target)) if status!="empty" else None
            if out and (len(out)!=len(doc) or out.embfile_count()):
                raise ValueError(("Bad PDF",name))
            records = []
            for i, (original,truth,found) in enumerate(zip(doc,case["pages"],data["pages"],strict=True)):
                ident = dict(document=name, page=i+1)
                p, items = measure(original, out[i] if out else None, truth, found, ident)
                pages.append(p)
                fields.extend(items)
                records.extend(items)
            files.append(dict(document=name, status=status, bytes_in=src.stat().st_size,
                              bytes_out=target.stat().st_size if out else 0, entities=len(records),
                              complete=sum(r["state"]=="full" for r in records), error=save.get("message","")))
    write(folder,"pages.csv",pages)
    write(folder,"fields.csv",fields)
    write(folder,"files.csv",files)
    report(folder, files, pages, fields)
    print(len(files),"files",len(pages),"pages",len(fields),"entities")
    for mode in ("all","text","clean","hidden","poor"):
        pp = [p for p in pages if p["mode"]==mode or mode=="all"]
        print(mode, "rotation",sum(p["upright"] for p in pp),"/",len(pp),
              "extra boxes",sum(p["false"] for p in pp),"/",sum(p["boxes"] for p in pp))
        for key in ("full","initials","passport","any"):
            rows = [f for f in fields if (mode=="all" or f["mode"]==mode) and (key=="any" or f["category"]==key)]
            print(key, "full/partial/miss",*[sum(f["state"]==s for f in rows) for s in ("full","partial","miss")])
    print("All covered",sum(f["entities"]>0 and f["complete"]==f["entities"] for f in files))
    print("Extras",[(p["document"],p["page"],p["extras"]) for p in pages if p["extras"]])


if __name__=="__main__":
    main(BASE/sys.argv[1])
