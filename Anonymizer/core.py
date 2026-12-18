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
COMPRESSION_SETTINGS = ((300, 84), (300, 75), (240, 82), (200, 80), (150, 76), (120, 74), (96, 72), (72, 70))
RIGHT_ANGLES = (0, 90, 180, 270)
OCR_WORD = re.compile(r"[а-яё]{3,}|[a-z]{3,}", re.IGNORECASE)
SURNAME = r"(?P<surname>[А-ЯЁ][А-ЯЁа-яё]+(?:-[А-ЯЁ][А-ЯЁа-яё]+)*)"
INITIALS = r"[А-ЯЁA-Z]\s*\.\s*[А-ЯЁA-Z](?:\s*\.)?"
SURNAME_INITIALS_PATTERNS = (
    re.compile(rf"(?<![\w-]){SURNAME}\s+{INITIALS}(?![\w-])"),
    re.compile(rf"(?<![\w-]){INITIALS}\s+{SURNAME}(?![\w-])"),
)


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
    compact = re.compile(r"(?<![\w-])[А-ЯЁA-Z]\s*\.\s*[А-ЯЁA-Z]\s*\.[А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ][а-яё]+)*(?![\w-])")
    for hit in compact.finditer(text):
        selected.append({"start": hit.start(), "end": hit.end()})
    return selected


def find_regions(words, anonymizer, entities, surname_initials_only=False):
    blocks = word_blocks(words)
    if not blocks:
        return set(), 0
    texts = [" ".join(word for word, _ in block) for block in blocks]
    result = anonymizer.anonymize(texts, entities=entities)
    regions = set()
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
                regions.update(rect for _, rect in block[first:last])
    return regions, unmapped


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


def scan_rotation(page, tessdata, morphology):
    candidates = []
    for angle in RIGHT_ANGLES:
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


