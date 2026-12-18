"""Local text and PDF redaction using the installed pii-guard model."""

import argparse
from collections import defaultdict
from difflib import SequenceMatcher
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile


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


def read_args():
    parser = argparse.ArgumentParser(description="Локальное обезличивание TXT и PDF")
    parser.add_argument("file", type=Path, help="путь к исходному файлу")
    redaction = parser.add_mutually_exclusive_group()
    redaction.add_argument("--types", help="типы данных через запятую")
    redaction.add_argument(
        "--surname-initials-only", action="store_true",
        help="закрывать в PDF только записи вида Иванов И. О. или И. О. Иванов",
    )
    parser.add_argument("--tessdata", type=Path, help="папка rus.traineddata и eng.traineddata для OCR")
    parser.add_argument("--output", type=Path, help="путь для новой обезличенной копии")
    parser.add_argument("--no-size-growth", action="store_true", help="сохранять PDF размером не больше исходника")
    parser.add_argument("--min-output-dpi", type=int, metavar="DPI",
                        help=f"нижний предел разрешения копии при --no-size-growth, по умолчанию {MIN_OUTPUT_DPI}")
    parser.add_argument("--rotate-page", action="append", default=[], metavar="СТРАНИЦА:УГОЛ",
                        help="явный поворот страницы по часовой стрелке, например 5:90")
    return parser.parse_args()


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
    if not people:
        return selected
    for pattern in SURNAME_INITIALS_PATTERNS:
        for candidate in pattern.finditer(text):
            name_start, name_end = candidate.span("surname")
            if not any(person["start"] < name_end and name_start < person["end"] for person in people):
                continue
            start, end = candidate.span()
            if not any(match["start"] < end and start < match["end"] for match in selected):
                selected.append({"start": start, "end": end})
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


def parse_rotations(values):
    rotations = {}
    for value in values:
        match = re.fullmatch(r"([1-9][0-9]*):(0|90|180|270)", value)
        if match is None:
            raise ValueError("Укажите поворот в формате --rotate-page 5:90. Доступные углы: 0, 90, 180, 270.")
        number, angle = map(int, match.groups())
        if number in rotations:
            raise ValueError(f"Для страницы {number} задано больше одного поворота.")
        rotations[number] = angle
    return rotations


def save_pdf_under_limit(masked_document, saved, limit, min_dpi):
    import pymupdf

    settings = [(dpi, quality) for dpi, quality in COMPRESSION_SETTINGS if dpi >= min_dpi]
    if settings[-1][0] != min_dpi:
        settings.append((min_dpi, 76))
    pages = [
        (page.rect, pymupdf.Rect(page.get_image_info()[0]["bbox"]), page.get_images()[0][0])
        for page in masked_document
    ]
    smallest = None
    for dpi, quality in settings:
        with pymupdf.open() as compressed:
            for page_rect, image_rect, xref in pages:
                image = pymupdf.Pixmap(masked_document, xref)
                if dpi < DPI:
                    width = max(1, round(image.width * dpi / DPI))
                    height = max(1, round(image.height * dpi / DPI))
                    image = pymupdf.Pixmap(image, width, height)
                jpeg = image.tobytes("jpg", jpg_quality=quality)
                page = compressed.new_page(width=page_rect.width, height=page_rect.height)
                page.insert_image(image_rect, stream=jpeg, keep_proportion=False)
            compressed.save(saved, garbage=4, deflate=True)

        size = saved.stat().st_size
        print(f"Сжатие JPEG {quality}, {dpi} DPI. Размер {size / 1_000_000:.2f} МБ.", flush=True)
        if size <= limit:
            print(f"Лимит исходника {limit / 1_000_000:.2f} МБ соблюдён.")
            return
        smallest = size if smallest is None else min(smallest, size)

    message = f"Лимит исходника {limit} байт. Минимальный размер копии при текущих настройках {smallest} байт."
    if min_dpi > 72:
        message += f" Для более сильного сжатия задайте --min-output-dpi ниже {min_dpi}."
    raise ValueError(message)


def redact_pdf(
    source, saved, anonymizer, entities, tessdata, rotations, *,
    surname_initials_only=False, min_output_dpi=None,
):
    import pymupdf
    from pymorphy3 import MorphAnalyzer

    pymupdf.TOOLS.set_small_glyph_heights(True)
    morphology = MorphAnalyzer() if tessdata is not None else None
    pages_to_check = []
    size_limit = source.stat().st_size if min_output_dpi is not None else None
    with pymupdf.open(source) as document, pymupdf.open() as output:
        if document.needs_pass:
            raise ValueError("PDF защищён паролем. Нужна доступная для чтения копия.")
        if document.get_sigflags() > 0:
            raise ValueError("PDF содержит поля электронной подписи. Используйте отдельную неподписанную копию.")
        if set(rotations) - set(range(1, len(document) + 1)):
            raise ValueError(f"Номер страницы для поворота должен быть от 1 до {len(document)}.")

        for page in document:
            number = page.number + 1
            words = page.get_text("words")
            images = [pymupdf.Rect(image["bbox"]) for image in page.get_image_info()]
            if not words and tessdata is None:
                raise ValueError(f"На странице {number} нет извлекаемого текста. Для скана нужен параметр --tessdata.")
            if tessdata is None and images:
                print(f"Страница {number}. Проверьте изображения вручную или запустите обработку с OCR.")

            scanned = is_scan(page, words, images)
            use_ocr = tessdata is not None and (scanned or images or number in rotations)
            rotation = rotations.get(number, 0)
            warning = False
            if use_ocr and scanned and number not in rotations:
                rotation, confident = scan_rotation(page, tessdata, morphology)
                if not confident:
                    print(f"Страница {number}. Направление текста неясно. Проверьте страницу или задайте --rotate-page {number}:90.")
                    warning = True

            pixmap, to_pixels = render(page, DPI, rotation)
            rectangles = set()
            unmapped = 0
            if not use_ocr or not scanned:
                regions, unmapped = find_regions(words, anonymizer, entities, surname_initials_only)
                rectangles.update(tuple(pymupdf.Rect(region) * to_pixels) for region in regions)

            if use_ocr:
                recognized, ocr_to_pixels = ocr_words(pixmap, tessdata)
                if not recognized:
                    print(f"Страница {number}. OCR не распознал текст. Нужна ручная проверка.")
                    warning = True
                ocr_regions, ocr_unmapped = find_regions(recognized, anonymizer, entities, surname_initials_only)
                image_areas = [image * to_pixels for image in images]
                for region in ocr_regions:
                    rectangle = pymupdf.Rect(region) * ocr_to_pixels
                    if scanned or any(rectangle.intersects(image) for image in image_areas):
                        rectangles.add(tuple(rectangle))
                unmapped += ocr_unmapped

            if unmapped:
                print(f"Страница {number}. Фрагментов без точных координат: {unmapped}. Нужна ручная проверка.")
                warning = True

            for region in rectangles:
                rect = pymupdf.Rect(region)
                rect = pymupdf.Rect(rect.x0 - 3, rect.y0 - 3, rect.x1 + 3, rect.y1 + 3)
                pixmap.set_rect(rect.irect & pixmap.irect, (0, 0, 0))
            width, height = page.rect.width, page.rect.height
            if rotation in (90, 270):
                width, height = height, width
            new_page = output.new_page(width=width, height=height)
            new_page.insert_image(new_page.rect, pixmap=pixmap)
            print(f"Страница {number}. Поворот: {rotation}°. Закрытых областей: {len(rectangles)}.")
            if warning:
                pages_to_check.append(number)

        if size_limit is None:
            output.save(saved, deflate=True, garbage=4)
        else:
            save_pdf_under_limit(output, saved, size_limit, min_output_dpi)
        with pymupdf.open(saved) as check:
            if len(check) != len(document) or any(page.get_text().strip() for page in check):
                raise RuntimeError("Проверка сохранённого PDF не пройдена.")
        if pages_to_check:
            print("Страницы, требующие особой проверки: " + ", ".join(map(str, pages_to_check)) + ".")


def main():
    args = read_args()
    source = args.file.resolve(strict=True)
    extension = source.suffix.lower()
    if not source.is_file() or extension not in (".txt", ".pdf"):
        raise ValueError("Укажите файл .txt в UTF-8 или .pdf.")
    if args.surname_initials_only and extension != ".pdf":
        raise ValueError("Режим --surname-initials-only доступен для PDF.")
    if args.no_size_growth and extension != ".pdf":
        raise ValueError("Режим --no-size-growth доступен для PDF.")
    if args.min_output_dpi is not None and (not args.no_size_growth or not 72 <= args.min_output_dpi <= DPI):
        raise ValueError(f"--min-output-dpi задаётся вместе с --no-size-growth и принимает значение от 72 до {DPI}.")
    target = args.output.resolve() if args.output else source.with_name(f"{source.stem}_redacted{extension}")
    if target.suffix.lower() != extension:
        raise ValueError(f"У выходного файла должно быть расширение {extension}.")
    if target.exists():
        raise FileExistsError(f"Файл уже существует. Укажите новое имя через --output. {target}")
    rotations = parse_rotations(args.rotate_page)
    if rotations and extension != ".pdf":
        raise ValueError("Поворот страниц доступен для PDF.")

    tessdata = args.tessdata.resolve(strict=True) if args.tessdata else None
    if tessdata is not None and not all(
        (tessdata / f"{language}.traineddata").is_file() for language in ("rus", "eng")
    ):
        raise ValueError("В папке OCR нужны оба файла, rus.traineddata и eng.traineddata.")

    model_dir = Path(os.environ["LOCALAPPDATA"]) / "pii-local" / "models" / "rubert"
    if not (model_dir / "model.safetensors").is_file():
        raise FileNotFoundError(f"Веса модели не найдены. Проверьте папку {model_dir}")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

    from pii_guard import Anonymizer
    from pii_guard.config import Config

    config = Config(ner_model=str(model_dir), device="cpu")
    entities = (
        [value.strip().upper() for value in args.types.split(",") if value.strip()]
        if args.types else list(DEFAULT_TYPES)
    )
    if args.surname_initials_only:
        entities = ["PERSON"]
    if not entities or set(entities) - set(config.entities):
        raise ValueError("Допустимые типы данных: " + ", ".join(config.entities))
    anonymizer = Anonymizer(config=config, ner=True)

    with NamedTemporaryFile(dir=target.parent, prefix="pii_", suffix=".tmp", delete=False) as temporary:
        saved = Path(temporary.name)
    try:
        if extension == ".pdf":
            redact_pdf(
                source, saved, anonymizer, entities, tessdata, rotations,
                surname_initials_only=args.surname_initials_only,
                min_output_dpi=(args.min_output_dpi or MIN_OUTPUT_DPI) if args.no_size_growth else None,
            )
        else:
            result = anonymizer.anonymize(source.read_text(encoding="utf-8-sig"), mode="tag", entities=entities)
            saved.write_text(result.texts[0], encoding="utf-8-sig")
            print(f"Найдено фрагментов: {len(result.entities[0])}.")
        saved.rename(target)
    finally:
        saved.unlink(missing_ok=True)
    print(f"Копия сохранена. Проверьте её перед передачей.\n{target}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Ошибка. {error}", file=sys.stderr)
        raise SystemExit(1) from None
