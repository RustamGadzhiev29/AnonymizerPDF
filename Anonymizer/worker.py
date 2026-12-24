"""Private line protocol. The launcher prepends core.py and the transcript helpers."""
import sys
import os
import json
import msvcrt
import base64
import math
from io import BytesIO
import tempfile
import ctypes
import multiprocessing as mp
from multiprocessing.connection import wait
from contextlib import contextmanager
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
# Tesseract uses narrow paths on Windows. LocalEngine sets the current
# directory to the runtime, which may have a Cyrillic absolute path.
tess = Path("tessdata") if Path.cwd() == home else home / "tessdata"
model = home / "models" / "rubert"
page_pipe = globals().get("page_pipe")
if page_pipe is None:
    pipe = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
doc = source = stamp = detector = morphology = None


class Error(Exception):
    pass


def emit(kind, **fields):
    print("APP " + json.dumps(dict(kind=kind, **fields), ensure_ascii=True, separators=(",", ":")), flush=True)


def check():
    if page_pipe is not None:
        return  # The parent checks cancellation and stops the page processes.
    # During a job the only permitted input is a cancellation line.
    pending = ctypes.c_ulong()
    ok = ctypes.windll.kernel32.PeekNamedPipe(pipe, None, 0, None, ctypes.byref(pending), None)
    if not ok or pending.value:
        raise Error("Операция остановлена. Изменения не применены.")


def progress(message, done=0, total=0):
    check()
    emit("progress", message=message, done=done, total=total)


IMAGE_INPUT = {".jpg": "JPEG", ".jpeg": "JPEG", ".jfif": "JPEG", ".png": "PNG",
               ".bmp": "BMP", ".gif": "GIF", ".webp": "WEBP", ".tiff": "TIFF", ".tif": "TIFF"}
IMAGE_OUTPUT = {ext: fmt for ext, fmt in IMAGE_INPUT.items() if ext not in (".gif", ".jfif")}


def local(value, formats):
    p = Path(value)
    for resolved in (False, True):
        if resolved:
            p = p.resolve()
        if not p.is_absolute() or len(p.drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(p.anchor) not in (2,3,6):
            raise Error("Выберите файл на локальном диске или флешке.")
        if p.suffix.lower() not in formats or ":" in str(p)[2:]:
            raise Error("Выберите поддерживаемый формат файла.")
    return p


def fingerprint(path):
    st = path.stat()
    return st.st_ino, st.st_size, st.st_mtime_ns


def image_document(path):
    """Use the same geometry for preview, OCR and masks. Keep only visible RGB pixels."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise Error("Для изображений нужен Pillow. Обновите локальные компоненты программы.")
    result = fitz.open()
    try:
        with Image.open(path, formats=[IMAGE_INPUT[path.suffix.lower()]]) as src:
            if src.format != "TIFF" and getattr(src, "is_animated", False):
                raise Error("Анимация не поддерживается. Выберите отдельный кадр.")
            total = 0
            for number in range(501):
                check()
                try:
                    src.seek(number)
                except EOFError:
                    break
                pixels = src.width * src.height
                total += pixels
                if pixels > 55_000_000 or max(src.size) > 48000 or total > 200_000_000 or number >= 500:
                    raise Error("Слишком большое изображение. Уменьшите его или разделите TIFF на части.")
                with ImageOps.exif_transpose(src) as frame:
                    if frame.has_transparency_data:
                        rgba = frame.convert("RGBA")
                        rgb = Image.new("RGB", frame.size, "white")
                        rgb.paste(rgba, mask=rgba.getchannel("A"))
                        rgba.close()
                    else:
                        rgb = frame.convert("RGB")
                    with rgb, BytesIO() as buf:
                        rgb.info.clear()
                        rgb.save(buf, format="PNG", compress_level=1)
                        dpi = 150 if max(rgb.size) < 1600 else DPI
                        page = result.new_page(width=rgb.width*72/dpi, height=rgb.height*72/dpi)
                        page.insert_image(page.rect, stream=buf, keep_proportion=False)
        return result
    except Exception as exc:
        result.close()
        if isinstance(exc, Error):
            raise
        raise Error("Не удалось прочитать изображение. Проверьте формат, размер и целостность файла.") from exc


def load(value):
    global doc, source, stamp
    path = local(value, {".pdf", *IMAGE_INPUT})
    before = fingerprint(path)
    new = fitz.open(path) if path.suffix.lower() == ".pdf" else image_document(path)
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
        if fingerprint(path) != before:
            raise Error("Файл изменён во время чтения. Откройте его заново.")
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


def prepare(*, ocr=True):
    global detector, morphology
    if not (model / "model.safetensors").is_file():
        raise Error("Локальная модель RuBERT не найдена.")
    if ocr and not all((tess / name).is_file() for name in ("rus.traineddata","eng.traineddata")):
        raise Error("Отсутствуют локальные языковые файлы для OCR.")
    if detector is not None:
        return
    progress("Загрузка RuBERT в память…")
    from pii_guard import Anonymizer
    from pii_guard.config import Config
    from pymorphy3 import MorphAnalyzer
    morphology = MorphAnalyzer()
    detector = Anonymizer(config=Config(ner_model=str(model), device="cpu"), ner=True)


def extract(page, angle):
    """Render and OCR in isolation. Only the parent owns the RuBERT model."""
    words = page.get_text("words")
    images = [x["bbox"] for x in page.get_image_info()]
    scanned = is_scan(page, words, (fitz.Rect(b) for b in images))
    notes = []
    ocr, to_px = [], None
    if scanned and angle is None:
        # Try the usual paper orientation at the final resolution. Never use
        # the shape of the paper as sole evidence of the direction of text.
        guess = 90 if page.rect.width > page.rect.height else 0
        pix, matrix = render(page, DPI, guess)
        ocr, to_px = ocr_words(pix, tess)
        angle = guess
        if not clearly_upright(ocr, morphology):
            angle, certain = scan_rotation(page, tess, morphology, check)
            if not certain:
                notes.append("Проверьте поворот")
            if angle != guess:
                check()
                del pix
                pix, matrix = render(page, DPI, angle)
                ocr, to_px = ocr_words(pix, tess)
    else:
        angle = angle or 0
        pix, matrix = render(page, DPI, angle)
        if scanned or images:
            ocr, to_px = ocr_words(pix, tess)
    number_edges = {tuple(w[:4]): number_left(pix, fitz.Rect(w[:4]) * to_px)
                    for w in ocr if re.fullmatch(r"№\d{6}", w[4])}
    return dict(angle=angle, words=words, images=images, scanned=scanned, notes=notes,
                ocr=ocr, scale=tuple(to_px) if to_px is not None else None,
                transform=tuple(matrix), width=pix.width, height=pix.height,
                number_edges=number_edges)


def analyze(types, *, angle, words, images, scanned, notes, ocr, scale, transform,
            width, height, number_edges):
    check()
    matrix = fitz.Matrix(transform)
    bounds = fitz.IRect(0, 0, width, height)
    regions = {}  # rectangle -> source and category, never matching text
    missed = 0
    if not scanned:
        kinds = {}
        found, missed = find_regions(words, detector, types, kinds=kinds, morphology=morphology)
        for area in found:
            regions[tuple(fitz.Rect(area) * matrix)] = (False, kinds.get(area, "OTHER"))
    if scanned or images:
        to_px = fitz.Matrix(scale)
        if not ocr:
            notes.append("OCR не распознал текст")
        kinds = {}
        extra, lost = find_regions(ocr, detector, types, ocr=True, kinds=kinds, morphology=morphology)
        missed += lost
        parts = [fitz.Rect(image) * matrix for image in images]
        for area in extra:
            box = fitz.Rect(area) * to_px
            if scanned or any(box.intersects(part) for part in parts):
                if area in number_edges and "PASSPORT" in types:
                    box.x0 = number_edges[area]
                regions[tuple(box)] = (True, kinds.get(area, "OTHER"))
    if missed:
        notes.append("Есть фрагменты без координат")
    boxes = []
    categories = []
    for rect, (from_ocr, kind) in sorted(regions.items(), key=lambda item:(item[0][1],item[0][0])):
        x,y,r,b = rect
        dx,dy = mask_padding(b-y, from_ocr)
        clip = fitz.Rect(x-dx,y-dy,r+dx,b+dy).irect & bounds
        if not clip.is_empty:
            boxes.append([clip.x0/width, clip.y0/height, clip.x1/width, clip.y1/height])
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
    pages = [None] * len(doc)
    progress(f"Поиск данных · 0 из {len(doc)}", 0, len(doc))
    with page_workers() as workers:
        for done, (i, data) in enumerate(dispatch(workers, "ocr", task["angles"]), 1):
            pages[i] = analyze(types, **data)
            progress(f"Поиск данных · {done} из {len(doc)}", done, len(doc))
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


def mask_rectangles(data, width, height):
    for left,top,right,bottom in data["boxes"]:
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise Error("Маска за пределами страницы. Проверьте выделение.")
        yield (math.floor(left*width), math.floor(top*height), math.ceil(right*width), math.ceil(bottom*height))


def masked_page(page, data):
    angle = data["angle"]
    if angle not in RIGHT_ANGLES:
        raise Error("Ошибка поворота страницы.")
    pix,_ = render(page, DPI, angle)
    for rect in mask_rectangles(data, pix.width, pix.height):
        pix.set_rect(fitz.IRect(*rect), (0,0,0))
    return compact_colors(pix)


def save_picture(staged, fmt, data):
    from PIL import Image, ImageDraw
    angle = data["angle"]
    if angle not in RIGHT_ANGLES:
        raise Error("Ошибка поворота изображения.")
    # Recover the normalized pixels at their native resolution, before OCR resampling.
    xref = doc[0].get_images()[0][0]
    with Image.open(BytesIO(doc.extract_image(xref)["image"])) as original:
        with original.convert("RGB").rotate(-angle, expand=True) as picture:
            picture.info.clear()
            draw = ImageDraw.Draw(picture)
            for x0,y0,x1,y1 in mask_rectangles(data, *picture.size):
                draw.rectangle((x0,y0,x1-1,y1-1), fill="black")
            size = picture.size
            check()
            options = {"JPEG": dict(quality=95, subsampling=0), "WEBP": dict(lossless=True),
                       "TIFF": dict(compression="tiff_deflate")}
            picture.save(staged, format=fmt, **options.get(fmt, {}))
    with Image.open(staged, formats=[fmt]) as test:
        test.load()
        if test.size != size or getattr(test, "n_frames", 1) != 1 or test.info.get("exif"):
            raise Error("Не удалось проверить изображение. Копия не сохранена.")


def write_image(out, page, angle, image, gray):
    w,h = page.rect.width, page.rect.height
    if angle % 180:
        w,h = h,w
    dest = out.new_page(width=w, height=h)
    xref = dest.insert_image(dest.rect, stream=image, keep_proportion=False)
    if gray:
        # Our own one-channel JPEG needs no embedded ICC profile.
        out.xref_set_key(xref, "ColorSpace", "/DeviceGray")


def encode(pix, dpi, quality):
    pix.set_dpi(dpi, dpi)
    if dpi == MIN_OUTPUT_DPI and quality <= 45 and pix.n == 1:
        pix = sharpen_gray(pix)
        pix.set_dpi(dpi,dpi)
    return pix.tobytes("jpg", jpg_quality=quality), pix.n == 1


def page_loop():
    global morphology
    # A pool lives for one scan or one save. Cache only already masked JPEGs
    # for the next quality setting, never unredacted pages or OCR output.
    alternatives = {}
    remaining = jpeg_budget
    try:
        load(input_path)
        if stamp != input_stamp:
            raise Error("Изменён оригинал")
        while True:
            job = page_pipe.recv()
            if job is None:
                return
            op, i, data = job
            if op == "ocr":
                if morphology is None:
                    from pymorphy3 import MorphAnalyzer
                    morphology = MorphAnalyzer()
                result = extract(doc[i], data)
            else:
                mask, quality, next_quality = data
                result = alternatives.pop((i, quality), None)
                if result is None:
                    pix = masked_page(doc[i], mask)
                    result = encode(pix, DPI, quality)
                    if next_quality is not None and len(result[0]) <= remaining * 2:
                        alternate = encode(pix, DPI, next_quality)
                        if len(alternate[0]) <= remaining:
                            alternatives[i, next_quality] = alternate
                            remaining -= len(alternate[0])
                        del alternate
                    del pix
            page_pipe.send((i, result))
            del result
    except (EOFError, BrokenPipeError):
        pass
    finally:
        page_pipe.close()


def worker_limit(count, cpus, free_mb, pixels, exporting=False):
    # Leave RAM for the UI, the model and Windows. Large pages need extra
    # room for Tesseract's working images and intermediate RGB buffers.
    if count < 4:
        return 1
    # Export processes don't load morphology or allocate OCR working images.
    budget_mb = 192 + (pixels * 32 >> 20) if exporting else 320 + (pixels * 48 >> 20)
    return max(1, min(4, count, cpus // 2, (free_mb - 1536) // budget_mb))


@contextmanager
def page_workers(*, exporting=False):
    # The desktop ships Python sources as resources. Start independent
    # interpreters from the same bytes; no temporary scripts or OCR files.
    workers = {}
    memory = (ctypes.c_ulonglong * 8)(64)
    if source.suffix.lower() == ".pdf" and "engine_source" in globals() and ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        pixels = math.ceil(max(p.rect.get_area() for p in doc) * (DPI / 72)**2)
        count = worker_limit(len(doc), os.cpu_count() or 1, memory[2] >> 20, pixels, exporting)
    else:
        count = 1
    ctx = mp.get_context("spawn")
    try:
        if count > 1:
            for _ in range(count):
                check()
                try:
                    parent, child = ctx.Pipe()
                except PermissionError:
                    # Some managed desktops disallow local named pipes.
                    # Continue with the available processes or sequentially.
                    break
                scope = dict(page_pipe=child, input_path=source, input_stamp=stamp,
                             jpeg_budget=96 * 1024 * 1024 // count)
                proc = ctx.Process(target=exec, args=(engine_source, scope), daemon=True)
                try:
                    proc.start()
                except PermissionError:
                    parent.close()
                    break
                except BaseException:
                    parent.close()
                    raise
                finally:
                    child.close()
                workers[parent] = proc
        yield workers
        for channel in workers:
            channel.send(None)
        for proc in workers.values():
            proc.join(2)
    finally:
        for channel, proc in workers.items():
            channel.close()
            if proc.is_alive():
                proc.terminate()
            proc.join()
            proc.close()


def dispatch(workers, op, items, start=0):
    """Keep only one request per worker in flight, indexed by input page."""
    if not workers:
        for i, angle in enumerate(items, start):
            check()
            yield i, extract(doc[i], angle)
        return
    jobs = iter(enumerate(items, start))
    pending = {}
    def submit(channel):
        pair = next(jobs, None)
        if pair is not None:
            i, data = pair
            channel.send((op, i, data))
            pending[channel] = i
    for channel in workers:
        submit(channel)
    while pending:
        check()
        for channel in wait(list(pending), timeout=.1):
            try:
                i, value = channel.recv()
            except (EOFError, OSError) as exc:
                raise Error(f"Ошибка обработки страницы {pending[channel]+1}.") from exc
            if i != pending.pop(channel):
                raise Error("Неверный порядок страниц.")
            submit(channel)
            yield i, value


def encoded_pages(pages, dpi, quality, cache, workers, next_quality):
    if workers and dpi == DPI:
        # Bound out-of-order JPEG buffers even if one page takes much longer.
        for start in range(0, len(pages), len(workers)):
            batch = [(pages[i], quality, next_quality)
                     for i in range(start, min(start+len(workers), len(pages)))]
            images = dict(dispatch(workers, "encode", batch, start))
            for i in sorted(images):
                progress(f"Сохранение · {dpi} dpi · JPEG {quality} · {i+1} из {len(doc)}", i, len(doc))
                yield doc[i], pages[i]["angle"], *images.pop(i)
        return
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
        yield page, pages[i]["angle"], *encode(pix, dpi, quality)


def save(task):
    single_picture = source.suffix.lower() in IMAGE_INPUT and len(doc) == 1
    target = local(task["path"], {".pdf", *IMAGE_OUTPUT} if single_picture else {".pdf"})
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
        fmt = IMAGE_OUTPUT.get(target.suffix.lower())
        if fmt:
            save_picture(staged, fmt, pages[0])
            unchanged()
            check()
            size = staged.stat().st_size
            staged.rename(target)
            return dict(size=size)
        with page_workers(exporting=True) as workers:
            for attempt, (dpi,quality) in enumerate(options):
                next_quality = None
                if attempt + 1 < len(options) and options[attempt + 1][0] == dpi == DPI:
                    next_quality = options[attempt + 1][1]
                with fitz.open() as out:
                    for page, angle, image, gray in encoded_pages(pages, dpi, quality, cache, workers, next_quality):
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


def transcript_windows(tokens):
    # Overlap so an entity can cross either a timestamp or a chunk boundary.
    for start in range(0, len(tokens), 120):
        yield start, [(i, 0, i+1, 1, token[0], 0, 0)
                      for i, token in enumerate(tokens[start:start+144], start)]


def mask_text(job):
    types = job["types"]
    if not types or not set(types) <= set(DEFAULT_TYPES) | {"BIRTH_DATE"}:
        raise Error("Выберите категории данных для поиска.")
    model_types = [kind for kind in types if kind != "BIRTH_DATE"]
    if model_types:
        prepare(ocr=False)
    text = job["text"]
    tokens = transcript_tokens(text)
    masks = set()
    people = set()
    places = set()
    missed = 0
    for start, words in transcript_windows(tokens if model_types else []):
        progress("Поиск персональных данных в тексте…", start, len(tokens))
        kinds = {}
        found, count = find_regions(words, detector, model_types, kinds=kinds, morphology=morphology)
        missed += count
        masks.update(rect[0] for rect in found)
        if "PERSON" in types:
            people.update(rect[0] for rect, kind in kinds.items() if kind == "PERSON")
            places.update(rect[0] for rect in place_regions(words))
            places.update(rect[0] for rect, kind in kinds.items() if kind == "LOCATION")
    masks.update(extra_masks(tokens, types, people, places, morphology))
    return dict(text=masked_transcript(text, tokens, masks), count=len(masks), missed=missed)


def review_text(job):
    types = job["types"]
    if not {"PERSON", "LOCATION"}.intersection(types):
        return dict(candidates=[])
    progress("Повторная проверка имён и мест с помощью spaCy…")
    try:
        import ru_core_news_sm
        nlp = ru_core_news_sm.load(exclude=["parser", "lemmatizer", "morphologizer",
                                             "attribute_ruler", "senter"])
        if not nlp.has_pipe("ner"):
            raise ImportError()
    except (ImportError, OSError):
        raise Error("Для проверки нужна локальная модель spaCy ru_core_news_sm в среде поиска данных.")
    text = job["text"]
    protected = []
    if "LOCATION" not in types:
        # Keep the same street and institution exceptions as the first pass.
        tokens = transcript_tokens(text)
        indices = set()
        for _, words in transcript_windows(tokens):
            indices.update(rect[0] for rect in place_regions(words))
        protected = [tokens[i].span() for i in sorted(indices)]
    # Copy-only checks run in a fresh worker without loading the primary NER.
    from pymorphy3 import MorphAnalyzer
    return dict(candidates=review_candidates(text, types, nlp, protected=protected, on_chunk=check,
                                             morphology=morphology or MorphAnalyzer()))


def run():
    for line in sys.stdin.buffer:
        job = json.loads(line)
        if job["op"] == "cancel":
            continue
        try:
            op = job["op"]
            if op=="text":
                result = mask_text(job)
            elif op=="review_text":
                result = review_text(job)
            elif op=="open":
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
    if page_pipe is None:
        run()
    else:
        page_loop()
finally:
    if doc:
        doc.close()
