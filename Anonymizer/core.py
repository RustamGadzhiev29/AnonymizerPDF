"""Word mapping and orientation utilities adapted from pii_local.py."""

from collections import defaultdict
from difflib import SequenceMatcher
import re


DEFAULT_TYPES = (
    "PERSON", "LOCATION", "PHONE_NUMBER", "EMAIL_ADDRESS", "PASSPORT",
    "INN", "SNILS", "BANK_ACCOUNT", "CREDIT_CARD",
)
DPI = 300
ORIENTATION_DPI = 160
MIN_OUTPUT_DPI = 150
COMPRESSION_SETTINGS = (
    (300, 84), (300, 75), (240, 82), (200, 80),
    (150, 76), (150, 60), (150, 50), (150, 45), (150, 40),
    (150, 39), (150, 38), (150, 37), (150, 36), (150, 35),
)
RIGHT_ANGLES = (0, 90, 180, 270)
OCR_WORD = re.compile(r"[а-яё]{3,}|[a-z]{3,}", re.IGNORECASE)
SURNAME = r"(?P<surname>[А-ЯЁ][А-ЯЁа-яё]+(?:-[А-ЯЁ][А-ЯЁа-яё]+)*)"
INITIALS = r"[А-ЯЁA-Z]\s*\.\s*[А-ЯЁA-Z](?:\s*\.)?"
SURNAME_INITIALS_PATTERNS = (
    re.compile(rf"(?<![\w-]){SURNAME}\s+{INITIALS}(?![\w-])"),
    re.compile(rf"(?<![\w-]){INITIALS}\s+{SURNAME}(?![\w-])"),
)
COMPACT_NAME = re.compile(
    r"(?<![\w-])[А-ЯЁA-Z]\s*\.\s*[А-ЯЁA-Z]\s*\.[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)*(?![\w-])"
)
# Recover a dropped dot or comma in OCR only beside a confirmed name.
# OCR can mistake Cyrillic З for 3. Accept a digit only in a punctuated
# pair with a real initial, on the same line as a confirmed surname.
OCR_INITIALS = (
    r"(?:[А-ЯЁA-Z](?:\s*[.,]\s*)?[А-ЯЁA-Z]\s*[.,]"
    r"|(?:3\s*\.\s*[А-ЯЁ]|[А-ЯЁ]\s*\.\s*3)\s*\.)"
)
OCR_SURNAME = r"(?P<name>[А-ЯЁA-Z][а-яёa-z]+(?:-[А-ЯЁA-Z][а-яёa-z]+)*)"
OCR_NAME_PATTERNS = (
    re.compile(rf"(?<![\w-]){OCR_SURNAME}\s+{OCR_INITIALS}(?!\w)"),
    re.compile(rf"(?<![\w-]){OCR_INITIALS}\s+{OCR_SURNAME}(?![\w-])"),
)
PASSPORT_LINE = re.compile(
    r"\bпаспорт(?:а|ом|е|у)?\b(?:\s+РФ)?\s*[:,-]?\s*(?:серия\s*[:.-]?\s*)?"
    r"(?P<series>\d{2}\s?\d{2})\s*(?:[,;]\s*)?(?:№|N[oо]?\.?|номер)\s*[:.]?\s*"
    r"(?P<number>\d{6})(?!\w)", re.IGNORECASE
)
# A two-letter surname can look like an abbreviation. Require a field label
# and two words tagged as a person, including a patronymic, on this line.
SHORT_SURNAME = re.compile(
    r"\b(?i:фио|фамилия|истец|ответчик|заявитель|пациент|врач|эксперт|судья|"
    r"секретарь|свидетель|заказчик|исполнитель|представитель|получатель|сотрудник)"
    r"\s*:\s*(?P<short>[А-ЯЁ][А-ЯЁа-яё])\s+(?P<given>[А-ЯЁ][А-ЯЁа-яё]+)\s+"
    r"(?P<patronymic>[А-ЯЁ][А-ЯЁа-яё]+(?i:ич|овна|евна|ична|инична))\b"
)

# Keep the institution/street cue separate from the name. A standalone
# Russian pronoun "им" or a person's title is not a place indicator.
STREET = (r"(?i:ул[.,]|улиц[аеуы]|проспект[аеу]?|пр-т\.?|пер\.|переулок|"
          r"площад[ьи]|пл\.|бульвар|набережная|наб\.)")
INSTITUTION = (
    r"(?i:больниц[аеуы]|клиник[аеуы]|институт[аеу]?|университет[аеу]?|"
    r"школ[аеуы]|гимнази[яию]|музе[йяе]|театр[аеу]?|библиотек[аеуы]|"
    r"центр[аеу]?|гкб|гбуз|гауз|гбу|фгбу|ркб|црб|нии|сош)"
)
DEDICATION = r"(?i:имени\b|им[.,])(?:\s+[|\\/](?=\s))?"
PLACE_START = re.compile(
    rf"(?<!\w)(?:{STREET}\s*(?:{DEDICATION}\s*)?|"
    rf"{INSTITUTION}\b(?:\s+[а-яё](?=\s+«))?(?:\s+[«\"(]?[А-ЯЁA-Z]{{2,12}}){{0,4}}\s+{DEDICATION}\s*|"
    rf"(?i:центр[аеу]?)\b(?:\s+[а-яё-]{{1,30}}[,)]?){{1,10}}\s+имени\s+)"
)
PLACE_NAME = re.compile(
    r"(?:(?:[А-ЯЁA-Z][.,]\s*)[А-ЯЁA-Z][.,]?\s*)?"
    r"[А-ЯЁ][а-яё]+(?:[-‐‑]\s*[А-ЯЁа-яё][а-яё]+)?(?=$|[\s.,;:»\")])"
)
STRICT_PAIR = r"[А-ЯЁA-Z]\s*\.\s*[А-ЯЁA-Z]\s*\."
STRICT_FAMILY = r"(?P<family>[А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ][а-яё]+)?)"
STRICT_NAMES = (
    re.compile(rf"(?<!\w){STRICT_FAMILY}\s+{STRICT_PAIR}(?!\w)"),
    re.compile(rf"(?<!\w){STRICT_PAIR}\s*{STRICT_FAMILY}(?!\w)"),
)
# Signatures may touch an initial. Restrict recovery to short, adjacent
# tokens preceding an already confirmed surname on the same line.
SIGNATURE = re.compile(
    r"(?<!\S)(?P<initials>(?:[a-z]{1,2}|[-–])?[А-ЯЁA-Z][,.:·][А-ЯЁA-Z]\."
    r"|[a-z]{1,2}\s+[:;][А-ЯЁA-Z]\.)\s+(?P<family>[А-ЯЁ][а-яё]{2,})\b"
)
JOINED_PAIR = re.compile(r"(?<!\w)(?P<pair>[А-ЯЁ]{2})\.\s+" + STRICT_FAMILY + r"(?!\w)")
ABBREVIATIONS = {"РФ", "ИП", "АО", "СП", "ПО", "ОТ", "НА", "ЗА", "РБ", "РД", "МЗ",
                 "ГК", "УК", "ТК", "ФЗ", "ОБ", "ПР", "УЛ", "ИМ", "ГБ", "ЦБ", "РЖ"}


def place_regions(words):
    """Identify just the words of an eponym, including line-wrapped names."""
    blocks = defaultdict(list)
    for word in words:
        blocks[word[5]].append(word)
    for block in blocks.values():
        text = " ".join(w[4] for w in block)
        for prefix in PLACE_START.finditer(text):
            name = PLACE_NAME.match(text, prefix.end())
            if name is None:
                continue
            offset = 0
            for word in block:
                if offset >= name.end():
                    break
                end = offset + len(word[4])
                if (end > name.start() and
                        not re.search(r"\w", text[name.end():end])):
                    yield tuple(word[:4])
                offset = end + 1


def likely_family(value, morphology, *, joined=False):
    if morphology is None:
        return False
    variants = morphology.parse(value)
    if joined:
        # Weak punctuation needs stronger evidence than a dotted pair.
        # Include infrequent surnames supported by a productive suffix
        # and a non-negligible morphological prediction.
        suffix = re.search(r"(?:[оеё]в[ауы]?|ин[ауы]?|ский|ская|енко|ян|дзе|швили)$", value)
        return any("Surn" in v.tag and (v.is_known or (suffix and v.score >= .25))
                   for v in variants)
    return any("Surn" in v.tag or "Name" in v.tag for v in variants)


def word_blocks(words):
    from pii_guard.framework.normalize import normalize_safe

    blocks = defaultdict(list)
    for x0, y0, x1, y1, word, block_number, *_ in words:
        blocks[block_number].extend((part, (x0, y0, x1, y1)) for part in normalize_safe(word).split())
    return list(blocks.values())


def aligned_words(source, normalized):
    """Map each normalized word to the source words that contributed to it."""
    tokens = list(re.finditer(r"\S+", normalized))
    values = [token[0] for token in tokens]
    if source == values:
        return [(token, (offset, offset + 1)) for offset, token in enumerate(tokens)]
    matcher = SequenceMatcher(None, source, values, autojunk=False)
    original = [None] * len(tokens)
    for operation, first, last, start, end in matcher.get_opcodes():
        if operation == "equal":
            for offset in range(end - start):
                original[start + offset] = (first + offset, first + offset + 1)
        elif operation == "replace":
            original[start:end] = [(first, last)] * (end - start)
    return list(zip(tokens, original, strict=True))


def surname_initials_matches(text, people):
    selected = []
    for pattern in SURNAME_INITIALS_PATTERNS:
        for candidate in pattern.finditer(text):
            name_start, name_end = candidate.span("surname")
            if not any(person["start"] < name_end and name_start < person["end"] for person in people):
                continue
            start, end = candidate.span()
            if not any(match["start"] < end and start < match["end"] for match in selected):
                selected.append({"start": start, "end": end})
    # OCR and native text may join a surname to dotted initials.
    for hit in COMPACT_NAME.finditer(text):
        selected.append({"start": hit.start(), "end": hit.end()})
    return selected


def line_regions(words, passport, confirmed_names, ocr, kinds=None, morphology=None):
    """Match raw tokens before normalization, without crossing line boundaries."""
    def tagged(rectangles, kind):
        if kinds is not None:
            for rect in rectangles:
                kinds[rect] = kind
        return rectangles

    lines = defaultdict(list)
    for word in words:
        lines[tuple(word[5:7])].append(word)
    for line in lines.values():
        text = " ".join(w[4] for w in line)
        positions = []
        offset = 0
        for word in line:
            end = offset + len(word[4])
            positions.append((offset, end, tuple(word[:4])))
            offset = end + 1

        def rects(span):
            start, end = span
            return {r for left, right, r in positions if left < end and start < right}

        def adjacent(match):
            # A single OCR line can contain several distant table cells.
            boxes = sorted(rects(match.span()))
            return all(b[0]-a[2] <= 1.5 * max(a[3]-a[1], b[3]-b[1])
                       for a, b in zip(boxes, boxes[1:]))

        if passport:
            for match in PASSPORT_LINE.finditer(text):
                yield from tagged(rects(match.span("series")), "PASSPORT")
                yield from tagged(rects(match.span("number")), "PASSPORT")
        if morphology is not None and "." in text:
            for pattern in STRICT_NAMES:
                for match in pattern.finditer(text):
                    if adjacent(match) and likely_family(match["family"], morphology):
                        yield from tagged(rects(match.span()), "PERSON")
            if ocr:
                for match in JOINED_PAIR.finditer(text):
                    if (match["pair"] not in ABBREVIATIONS and adjacent(match)
                            and likely_family(match["family"], morphology, joined=True)):
                        yield from tagged(rects(match.span()), "PERSON")
        if confirmed_names:
            for match in SHORT_SURNAME.finditer(text):
                if match["short"].upper() in {"РФ", "ИП", "АО", "СП", "ОТ", "ЗА", "НА", "ПО"}:
                    continue
                if all(rects(match.span(key)) & confirmed_names for key in ("given", "patronymic")):
                    yield from tagged(rects(match.span("short")), "PERSON")
            if not ocr:
                continue
            for match in SIGNATURE.finditer(text):
                if adjacent(match) and rects(match.span("family")) & confirmed_names:
                    yield from tagged(rects(match.span("initials")), "PERSON")
            for pattern in OCR_NAME_PATTERNS:
                for match in pattern.finditer(text):
                    if rects(match.span("name")) & confirmed_names:
                        yield from tagged(rects(match.span()), "PERSON")


def find_regions(words, anonymizer, entities, surname_initials_only=False, *, ocr=False, kinds=None,
                 morphology=None):
    blocks = word_blocks(words)
    if not blocks:
        return set(), 0
    texts = [" ".join(word for word, _ in block) for block in blocks]
    result = anonymizer.anonymize(texts, entities=entities)
    regions = set()
    confirmed_names = set()
    other_regions = set()
    unmapped = 0
    for block, normalized, matches in zip(
        blocks, result.normalized_texts, result.entities, strict=True,
    ):
        if "PERSON" in entities:
            people = [match for match in matches if match.get("entity_type") == "PERSON"]
            with_initials = surname_initials_matches(normalized, people)
            matches = with_initials if surname_initials_only else [*matches, *with_initials]
        if not matches:
            continue
        positions = aligned_words([word for word, _ in block], normalized)
        for match in matches:
            sources = [
                original for token, original in positions
                if token.start() < match["end"] and match["start"] < token.end()
            ]
            indices = [source for source in sources if source is not None]
            if not indices or None in sources:
                unmapped += 1
            if indices:
                first = min(start for start, _ in indices)
                last = max(end for _, end in indices)
                matched = {rect for _, rect in block[first:last]}
                regions.update(matched)
                if match.get("entity_type", "PERSON") != "PERSON":
                    other_regions.update(matched)
                if kinds is not None:
                    for rect in matched:
                        kinds[rect] = match.get("entity_type", "PERSON")
                if "PERSON" in entities and match.get("entity_type") == "PERSON":
                    confirmed_names.update(matched)
    passport = "PASSPORT" in entities and not surname_initials_only
    people_enabled = "PERSON" in entities
    if passport or people_enabled:
        regions.update(line_regions(words, passport, confirmed_names, ocr, kinds,
                                    morphology if people_enabled else None))
    if (people_enabled or "LOCATION" in entities) and not surname_initials_only:
        places = set(place_regions(words)) - other_regions
        if "LOCATION" in entities:
            regions.update(places)
            if kinds is not None:
                for rect in places:
                    kinds[rect] = "LOCATION"
        else:
            regions.difference_update(places)
            if kinds is not None:
                for rect in places:
                    kinds.pop(rect, None)
    return regions, unmapped


def mask_padding(height, ocr):
    """Bound each margin separately so neighbouring words stay readable."""
    horizontal = min(6, max(3, round(height * .09))) if ocr else 3
    vertical = min(14, max(4, round(height * (.21 if ocr else .12))))
    return horizontal, vertical


def number_left(pix, box):
    """Keep № visible only when a wide blank gap separates it from the digits."""
    import numpy as np

    bounds = box.irect & pix.irect
    if bounds.width < 40 or bounds.height < 8:
        return box.x0
    rgb = np.frombuffer(pix.samples_mv, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    strip = rgb[max(0, bounds.y0-14):bounds.y1+14, bounds.x0:bounds.x1]
    blank = strip.min(axis=(0, 2)) > 180
    edges = np.flatnonzero(np.diff(np.pad(blank, 1))).reshape(-1, 2)
    for left, right in edges:
        if (.12*bounds.width <= left < right <= .30*bounds.width
                and right-left >= .05*bounds.width):
            return bounds.x0 + int(right) - 2
    return box.x0


def compact_colors(pix):
    """Use one channel only when all visible RGB components are identical."""
    import numpy as np
    import pymupdf

    if pix.n != 3 or pix.alpha:
        return pix
    rgb = np.frombuffer(pix.samples_mv, dtype=np.uint8).reshape(-1, 3)
    # Check every pixel, including small stamps and handwritten marks.
    for first in range(0, len(rgb), 262144):
        r, g, b = rgb[first:first+262144].T
        if not np.array_equal(r,g) or not np.array_equal(g,b):
            return pix
    return pymupdf.Pixmap(pymupdf.csGRAY, pix)


def sharpen_gray(pix):
    """Mild edge contrast for strongly compressed gray text, after redaction."""
    import numpy as np
    import pymupdf

    src = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width)
    dst = src.copy()
    # Keep the outer border unchanged. Work in strips to limit temporary arrays.
    for start in range(1, pix.height - 1, 128):
        end = min(start + 128, pix.height - 1)
        rows = src[start-1:end+1].astype(np.int16)
        center = rows[1:-1, 1:-1]
        mean = (rows[:-2, 1:-1] + rows[2:, 1:-1] +
                rows[1:-1, :-2] + rows[1:-1, 2:]) // 4
        dst[start:end, 1:-1] = np.clip(center + (center - mean) // 2, 0, 255)
    return pymupdf.Pixmap(pymupdf.csGRAY, pix.width, pix.height, dst.tobytes(), False)


def render(page, dpi, rotation):
    import pymupdf

    matrix = pymupdf.Matrix(dpi / 72, dpi / 72).prerotate(rotation)
    pixmap = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csRGB, alpha=False, annots=False)
    origin = pymupdf.Matrix(1, 0, 0, 1, -pixmap.x, -pixmap.y)
    pixmap.set_origin(0, 0)
    pixmap.set_dpi(dpi, dpi)
    return pixmap, page.rotation_matrix * matrix * origin


def ocr_words(pixmap, tessdata):
    import pymupdf

    data = pixmap.pdfocr_tobytes(language="rus+eng", tessdata=str(tessdata))
    with pymupdf.open(stream=data, filetype="pdf") as recognized:
        page = recognized[0]
        to_pixels = pymupdf.Matrix(pixmap.width / page.rect.width, pixmap.height / page.rect.height)
        return page.get_text("words"), to_pixels


def clearly_upright(words, morphology):
    """Accept only dense, varied Russian prose. Sparse scans use all four angles."""
    tokens = [t.lower() for word in words for t in OCR_WORD.findall(word[4])]
    if len(tokens) < 80:
        return False
    known = [t for t in tokens if ("а" <= t[0] <= "я" or t[0] == "ё")
             and morphology.word_is_known(t)]
    return (len(known) >= 60 and len(set(known)) >= 35
            and len(known) >= .65 * len(tokens) and len(known) >= .35 * len(words))


def scan_rotation(page, tessdata, morphology, check=None):
    candidates = []
    for angle in RIGHT_ANGLES:
        if check is not None:
            check()
        preview, _ = render(page, ORIENTATION_DPI, angle)
        words, _ = ocr_words(preview, tessdata)
        tokens = [token.lower() for word in words for token in OCR_WORD.findall(word[4])]
        known = sum(morphology.word_is_known(token) for token in tokens if "а" <= token[0] <= "я" or token[0] == "ё")
        candidates.append((len(tokens) + 5 * known, known, angle))

    candidates.sort(key=lambda candidate: candidate[:2], reverse=True)
    best, known, angle = candidates[0]
    runner_up = candidates[1][0]
    confident = best >= 5 and best - runner_up >= max(3, best * 0.18)
    # Short scans can still be oriented by two clearly recognized Russian words.
    confident |= known >= 2 and best - runner_up >= 5
    return (angle if confident else 0), confident


def is_scan(page, words, images):
    if not words:
        return True
    return any(
        (image * page.rotation_matrix & page.rect).get_area() >= page.rect.get_area() * 0.55
        for image in images
    )


