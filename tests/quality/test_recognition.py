"""Small controls for the extra recognition rules, independent of model weights."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import pymupdf as fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Anonymizer"))
import core


class Detector:
    def __init__(self, name):
        self.name = name

    def anonymize(self, texts, entities):
        replies = []
        for text in texts:
            matches = []
            if self.name and self.name in text and "PERSON" in entities:
                start = text.index(self.name)
                matches.append(dict(start=start, end=start+len(self.name), entity_type="PERSON"))
            replies.append(matches)
        return SimpleNamespace(normalized_texts=texts, entities=replies)


def hits(text, types=("PERSON", "PASSPORT"), name=None, ocr=True):
    words = []
    for line, row in enumerate(text.splitlines()):
        for col, word in enumerate(row.split()):
            words.append((col*10, line*10, col*10+8, line*10+8, word, 0, line, col))
    areas, lost = core.find_regions(words, Detector(name), list(types), ocr=ocr)
    if lost:
        raise ValueError("Unmapped match")
    return [word[4] for word in words if word[:4] in areas]


class RecognitionTest(unittest.TestCase):
    def test_passport_markers(self):
        self.assertEqual(hits("Паспорт РФ: 45 12 №345678 выдан вчера"), ["45","12","№345678"])
        self.assertEqual(hits("Паспорт: серия 4401 номер 100004"), ["4401","100004"])
        self.assertEqual(hits("Паспорта 40 05 № 321678", ocr=False), ["40","05","321678"])
        self.assertEqual(hits("Паспорт РФ: 52 19 No. 654301"), ["52","19","654301"])

    def test_no_passport_context_or_incomplete(self):
        for text in ("Дело 12 34 №123456", "Заявка №555555", "Паспорт объекта №782341",
                     "Паспорт РФ: 01 02 №1234567", "Паспорт 45 09\n№834621"):
            with self.subTest(text=text):
                self.assertEqual(hits(text), [])

    def test_types_are_independent(self):
        text = "Секретарь: Н.С.Ву\nПаспорт: 53 10 №456789"
        self.assertEqual(hits(text, ["PERSON"]), ["Н.С.Ву"])
        self.assertEqual(hits(text, ["PASSPORT"]), ["53", "10", "№456789"])
        self.assertEqual(hits(text, ["LOCATION"]), [])

    def test_compact_name(self):
        for token in ("Я.Б.Ли","И.О.Чен","П.П.Ван-Дейк"):
            self.assertEqual(hits("Судья: "+token, ocr=False), [token])
        self.assertEqual(hits("г. о. Сочи и т.д. в 2025 г."), [])

    def test_damaged_initials_require_ocr_and_a_confirmed_name(self):
        for text, name in (("Яковлев НС.", "Яковлев"), ("Ву О, С.", "Ву"),
                           ("Jiu Я. Б.", "Jiu"), ("Л, В. Григорьев", "Григорьев"),
                           ("Н.А, Лебедев", "Лебедев")):
            with self.subTest(text=text):
                self.assertEqual(hits(text, name=name), text.split())
                self.assertEqual(hits(text), [])
        self.assertEqual(hits("Яковлев НС.", name="Яковлев", ocr=False), ["Яковлев"])
        self.assertEqual(hits("Текст РФ. По закону"), [])
        self.assertEqual(hits("Яковлев\nНС.", name="Яковлев"), ["Яковлев"])

    def test_short_surname_requires_a_label_and_tagged_name_and_patronymic(self):
        tagged = "ДЕНИС ПЕТРОВИЧ"
        for ocr in (False, True):
            self.assertEqual(hits("Пациент: ВУ "+tagged, name=tagged, ocr=ocr),
                             ["ВУ","ДЕНИС","ПЕТРОВИЧ"])
        self.assertEqual(hits("Пациент: ВУ "+tagged, name="ДЕНИС"), ["ДЕНИС"])
        self.assertEqual(hits("Заявитель: ИП "+tagged, name=tagged), tagged.split())
        self.assertEqual(hits("Примечание: ВУ "+tagged, name=tagged), tagged.split())
        self.assertEqual(hits("Врач: ВУ ДЕНИС ЛЕБЕДЕВ", name="ДЕНИС ЛЕБЕДЕВ"),
                         ["ДЕНИС","ЛЕБЕДЕВ"])

    def test_ocr_digit_in_a_pair_of_initials(self):
        for value in ("Мартынов 3. Д.", "Н. 3. Жуков"):
            name = "Жуков" if "Жуков" in value else "Мартынов"
            self.assertEqual(hits(value, name=name), value.split())
            self.assertEqual(hits(value, name=name, ocr=False), [name])
            self.assertEqual(hits(value), [])
        for value in ("Жуков 3. 4.", "Жуков 3.", "Жуков 3 Д.", "Жуков 3.\nД."):
            self.assertEqual(hits(value, name="Жуков"), ["Жуков"])

    def test_padding_is_bounded(self):
        self.assertGreater(core.mask_padding(60, True)[1], core.mask_padding(60, False)[1])
        self.assertEqual(core.mask_padding(400, True), (6,14))
        self.assertEqual(core.mask_padding(8, True), (3,4))

    def test_number_marker_without_clear_gap_is_masked(self):
        bounds = fitz.IRect(0,0,200,60)
        pix = fitz.Pixmap(fitz.csRGB, bounds, False)
        pix.clear_with(0)
        self.assertEqual(core.number_left(pix, fitz.Rect(bounds)), 0)
        pix.set_rect(fitz.IRect(34,0,49,60), (255,255,255))
        self.assertLessEqual(core.number_left(pix, fitz.Rect(bounds)), 49)
        self.assertGreater(core.number_left(pix, fitz.Rect(bounds)), 34)


if __name__ == "__main__":
    unittest.main()
