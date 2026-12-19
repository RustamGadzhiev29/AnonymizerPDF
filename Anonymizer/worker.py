"""Private line protocol over inherited pipes. The launcher prepends core.py."""
import sys
import os
import json
import msvcrt
import base64
import math
import tempfile
import ctypes
from pathlib import Path


def offline(event, args):
    if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo", "socket.bind",
                 "socket.gethostbyname", "socket.gethostbyaddr", "urllib.Request"}:
        raise PermissionError("Сетевые обращения отключены.")


sys.addaudithook(offline)
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                  HF_HUB_DISABLE_PROGRESS_BARS="1", DO_NOT_TRACK="1", TOKENIZERS_PARALLELISM="false")
import pymupdf as fitz

fitz.TOOLS.set_small_glyph_heights(True)
home = Path(sys.argv[1])
tess = home / "tessdata"
model = home / "models" / "rubert"
pipe = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
doc = source = stamp = detector = morphology = None


class Error(Exception):
    pass


def emit(kind, **fields):
    print("APP " + json.dumps(dict(kind=kind, **fields), ensure_ascii=True, separators=(",", ":")), flush=True)


def check():
    # During a job the only permitted input is a cancellation line.
    pending = ctypes.c_ulong()
    ok = ctypes.windll.kernel32.PeekNamedPipe(pipe, None, 0, None, ctypes.byref(pending), None)
    if not ok or pending.value:
        raise Error("Операция остановлена. Изменения не применены.")


def progress(message, done=0, total=0):
    check()
    emit("progress", message=message, done=done, total=total)


def local(value):
    p = Path(value)
    for resolved in (False, True):
        if resolved:
            p = p.resolve()
        if not p.is_absolute() or len(p.drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(p.anchor) not in (2,3,6):
            raise Error("Выберите PDF на локальном диске или флешке.")
        if p.suffix.lower() != ".pdf" or ":" in str(p)[2:]:
            raise Error("Укажите файл с расширением .pdf.")
    return p


def fingerprint(path):
    st = path.stat()
    return st.st_ino, st.st_size, st.st_mtime_ns


def load(value):
    global doc, source, stamp
    path = local(value)
    before = fingerprint(path)
    new = fitz.open(path)
    try:
        if not new.is_pdf or new.needs_pass or not len(new):
            raise Error("Нужен читаемый PDF без пароля с хотя бы одной страницей.")
        if new.get_sigflags() > 0:
            raise Error("В PDF есть поля электронной подписи. Откройте неподписанную копию.")
        for page in new:
            size = page.rect
            if min(size.width, size.height) < 1 or size.get_area() * (DPI / 72)**2 > 55_000_000 or max(size.width, size.height) > 12000:
                raise Error(f"Страница {page.number+1} слишком велика или имеет неверный формат.")
            if page.first_widget:
                raise Error("PDF содержит поля формы. Сначала создайте печатную копию с заполненными полями.")
    except Exception:
        new.close()
        raise
    if doc:
        doc.close()
    doc, source, stamp = new, path, before
    return dict(count=len(doc), size=stamp[1])


def unchanged():
    if doc is None or fingerprint(source) != stamp:
        raise Error("Оригинал изменён. Откройте его заново перед обработкой.")


def prepare():
    global detector, morphology
    if detector is not None:
        return
    if not (model / "model.safetensors").is_file():
        raise Error("Локальная модель RuBERT не найдена.")
    if not all((tess / name).is_file() for name in ("rus.traineddata","eng.traineddata")):
        raise Error("Отсутствуют локальные языковые файлы для OCR.")
    progress("Загрузка RuBERT в память…")
    from pii_guard import Anonymizer
    from pii_guard.config import Config
    from pymorphy3 import MorphAnalyzer
    morphology = MorphAnalyzer()
    detector = Anonymizer(config=Config(ner_model=str(model), device="cpu"), ner=True)


def analyze(page, types, angle):
    words = page.get_text("words")
    images = [fitz.Rect(x["bbox"]) for x in page.get_image_info()]
    scanned = is_scan(page, words, images)
    notes = []
    if angle is None:
        angle = 0
        if scanned:
            angle, certain = scan_rotation(page, tess, morphology)
            if not certain:
                notes.append("Проверьте поворот")
    check()
    pix, matrix = render(page, DPI, angle)
    regions = {}  # rectangle -> source and category, never matching text
    missed = 0
    if not scanned:
        kinds = {}
        found, missed = find_regions(words, detector, types, kinds=kinds)
        for area in found:
            regions[tuple(fitz.Rect(area) * matrix)] = (False, kinds.get(area, "OTHER"))
    if scanned or images:
        ocr, to_px = ocr_words(pix, tess)
        if not ocr:
            notes.append("OCR не распознал текст")
        kinds = {}
        extra, lost = find_regions(ocr, detector, types, ocr=True, kinds=kinds)
        joined_numbers = {tuple(w[:4]) for w in ocr if re.fullmatch(r"№\d{6}", w[4])}
        missed += lost
        parts = [image * matrix for image in images]
        for area in extra:
            box = fitz.Rect(area) * to_px
            if scanned or any(box.intersects(part) for part in parts):
                if area in joined_numbers and "PASSPORT" in types:
                    box.x0 = number_left(pix, box)
                regions[tuple(box)] = (True, kinds.get(area, "OTHER"))
    if missed:
        notes.append("Есть фрагменты без координат")
    boxes = []
    categories = []
    for rect, (from_ocr, kind) in sorted(regions.items(), key=lambda item:(item[0][1],item[0][0])):
        x,y,r,b = rect
        dx,dy = mask_padding(b-y, from_ocr)
        clip = fitz.Rect(x-dx,y-dy,r+dx,b+dy).irect & pix.irect
        if not clip.is_empty:
            boxes.append([clip.x0/pix.width, clip.y0/pix.height, clip.x1/pix.width, clip.y1/pix.height])
            categories.append(kind)
    if not boxes:
        notes.append("Совпадений нет")
    if any((b-y)*(r-x) > .035 for x,y,r,b in boxes):
        notes.append("Крупная маска")
    return dict(angle=angle, boxes=boxes, kinds=categories, note=" · ".join(notes))


def scan(task):
    types = task["types"]
    if not types or set(types) - set(DEFAULT_TYPES):
        raise Error("Выберите категории поиска.")
    prepare()
    pages = []
    for i, page in enumerate(doc):
        progress(f"Поиск данных · страница {i+1} из {len(doc)}", i, len(doc))
        pages.append(analyze(page, types, task["angles"][i]))
        check()
    unchanged()
    return dict(pages=pages)


def preview(task):
    page = doc[task["index"]]
    side = max(page.rect.width, page.rect.height)
    dpi = min(180, max(10, round(2050 * 72 / side)))
    if task.get("thumbnail"):
        dpi = min(180, max(1, round(224 * 72 / side)))
    bitmap,_ = render(page, dpi, task["angle"])
    return dict(image=base64.b64encode(bitmap.tobytes("png")).decode("ascii"))


def masked_page(page, data):
    angle = data["angle"]
    if angle not in RIGHT_ANGLES:
        raise Error("Ошибка поворота страницы.")
    pix,_ = render(page, DPI, angle)
    for left,top,right,bottom in data["boxes"]:
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise Error("Маска за пределами страницы. Проверьте выделение.")
        pix.set_rect(fitz.IRect(math.floor(left*pix.width), math.floor(top*pix.height),
                                math.ceil(right*pix.width), math.ceil(bottom*pix.height)), (0,0,0))
    return compact_colors(pix)


def write_image(out, page, angle, image, gray):
    w,h = page.rect.width, page.rect.height
    if angle % 180:
        w,h = h,w
    dest = out.new_page(width=w, height=h)
    xref = dest.insert_image(dest.rect, stream=image, keep_proportion=False)
    if gray:
        # Our own one-channel JPEG needs no embedded ICC profile.
        out.xref_set_key(xref, "ColorSpace", "/DeviceGray")


def encoded_pages(pages, dpi, quality, cache):
    # Only redacted pixels enter the cache. Bound extra RAM for large documents.
    available = 48 * 1024 * 1024 - sum(p.stride*p.height for p in cache.values())
    for i, page in enumerate(doc):
        progress(f"Сохранение · {dpi} dpi · JPEG {quality} · {i+1} из {len(doc)}", i, len(doc))
        pix = cache.get(i)
        if pix is None:
            pix = masked_page(page, pages[i])
        if dpi < DPI and (i not in cache or pix.xres != dpi):
            pix = fitz.Pixmap(pix, max(1,round(pix.width*dpi/DPI)), max(1,round(pix.height*dpi/DPI)))
        pix.set_dpi(dpi, dpi)
        if dpi in (DPI, MIN_OUTPUT_DPI):
            if i in cache:
                available += cache[i].stride*cache[i].height
                del cache[i]
            if pix.stride*pix.height <= available:
                cache[i] = pix
                available -= pix.stride*pix.height
        if dpi == MIN_OUTPUT_DPI and quality <= 45 and pix.n == 1:
            pix = sharpen_gray(pix)
            pix.set_dpi(dpi,dpi)
        yield page, pages[i]["angle"], pix.tobytes("jpg", jpg_quality=quality), pix.n == 1


def save(task):
    target = local(task["path"])
    if target == source or target.exists():
        raise Error("Выберите новое имя. Перезапись файлов отключена.")
    pages = task["pages"]
    if len(pages) != len(doc) or not any(p["boxes"] for p in pages):
        raise Error("Для сохранения нужна хотя бы одна маска.")
    options = COMPRESSION_SETTINGS if task["cap"] else COMPRESSION_SETTINGS[:1]
    cache = {}
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix="anon_",suffix=".tmp",delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        for dpi,quality in options:
            with fitz.open() as out:
                for page, angle, image, gray in encoded_pages(pages, dpi, quality, cache):
                    write_image(out, page, angle, image, gray)
                check()
                out.save(staged,garbage=3,deflate=True)
            size = staged.stat().st_size
            if not task["cap"] or size<=stamp[1]:
                break
        else:
            raise Error("Даже при 150 dpi копия больше оригинала. Снимите ограничение размера и повторите сохранение. Маски сохранены в окне.")
        with fitz.open(staged) as test:
            if len(test)!=len(doc) or test.embfile_count() or any(p.get_text().strip() or len(p.get_images())!=1 or p.first_annot for p in test):
                raise Error("Проверка копии не пройдена. Файл не сохранён.")
        unchanged()
        check()
        staged.rename(target)  # Windows fails atomically if another file appeared.
        return dict(size=size,dpi=dpi,quality=quality)
    finally:
        staged.unlink(missing_ok=True)


def run():
    for line in sys.stdin.buffer:
        job = json.loads(line)
        if job["op"] == "cancel":
            continue
        try:
            op = job["op"]
            if op=="open":
                result = load(job["path"])
            else:
                unchanged()
                result = {"view":preview,"scan":scan,"save":save}[op](job)
            emit("ok",**result)
        except Exception as exc:
            if isinstance(exc, Error):
                message = str(exc)
            elif isinstance(exc, OSError):
                message = "Нет доступа к файлу или недостаточно места на диске."
            elif isinstance(exc, fitz.FileDataError):
                message = "Не удалось прочитать PDF. Проверьте целостность файла."
            else:
                message = "Не удалось обработать документ ("+type(exc).__name__+"). Проверьте файл и установку компонентов."
            emit("error",message=message)


try:
    run()
finally:
    if doc:
        doc.close()
