"""Check the spaCy-to-WPF text mapping without model weights or recordings."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from pymorphy3 import MorphAnalyzer

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Anonymizer" / "audio"))
from redaction import review_candidates

MORPH = MorphAnalyzer()


def fake_ner(*annotations):
    def recognize(text):
        entities = []
        pos = 0
        for term, tag in annotations:
            start = text.index(term, pos)
            pos = start + len(term)
            entities.append(SimpleNamespace(start_char=start, end_char=pos, label_=tag))
        return SimpleNamespace(ents=entities)
    return recognize


def selected(text, matches):
    raw = text.encode("utf-16-le")
    return [(m["tag"], raw[2*m["offset"]:2*(m["offset"]+m["length"])].decode("utf-16-le")) for m in matches]


class CopyReviewTests(unittest.TestCase):
    def test_question_context_across_speaker_change(self):
        first = "[00:00:59] [Участник 1 · Судья] "
        second = "\r\n[00:01:00] [Участник ?] Да."
        for word, reply, keep in (("Уточни", second, False), ("Уточни", second.replace("Да", "Нет"), False),
                                  ("Надежда", second, True), ("Сказала", second, True),
                                  ("Уточни", second.replace("01:00", "01:30"), True),
                                  ("Уточни", second.replace("Да", "Да, Петров"), True),
                                  ("Уточни", "", True)):
            with self.subTest(word=word, reply=reply):
                text = first + word + "?" + reply
                hits = review_candidates(text, ["PERSON"], fake_ner((word, "PER")), morphology=MORPH)
                self.assertEqual(selected(text, hits), [("PER", word)] if keep else [])

    def test_speaker_labels_and_utf16_offsets(self):
        src = ("[00:00:02] [Участник 1 · Судья] 🎙️ Иванов.\r\n"
               "[00:00:03] [Говорят одновременно] В Казани.\r\n[00:00:05] [Участник ?] Пётр.")
        def check_input(text):
            self.assertEqual(text, "🎙️ Иванов.\nВ Казани.\nПётр.")
            return fake_ner(("Иванов", "PER"), ("Казани", "LOC"), ("Пётр", "PER"))(text)
        self.assertEqual(selected(src, review_candidates(src, ["PERSON", "LOCATION"], check_input)),
                         [("PER", "Иванов"), ("LOC", "Казани"), ("PER", "Пётр")])

    def test_previous_masks_and_wpf_offsets(self):
        text = "🎙️ [СКРЫТО] [СКРЫТО]\r\n  [00:00:12] Иванов был в Казани.\n[00:00:19] Иванов."
        entities = fake_ner(("Иванов", "PER"), ("Казани", "LOC"), ("Иванов", "PER"))
        result = review_candidates(text, ["PERSON", "LOCATION"], entities)
        self.assertEqual(selected(text, result), [("PER", "Иванов"), ("LOC", "Казани"), ("PER", "Иванов")])
        self.assertEqual(result[-1]["offset"], len(text[:text.rindex("Иванов")].encode("utf-16-le"))//2)
        self.assertTrue(all(set(m) == {"offset", "length", "tag"} for m in result))

    def test_split_across_hidden_ranges(self):
        text = "[00:00:01] Иванов [СКРЫТО] Пётр\r\n[00:00:02]Сергеевич"
        ner = fake_ner(("Иванов   Пётр\nСергеевич", "PER"))
        self.assertEqual(selected(text, review_candidates(text, ["PERSON"], ner)),
                         [("PER", "Иванов"), ("PER", "Пётр"), ("PER", "Сергеевич")])

    def test_respects_categories_and_eponyms(self):
        text = "Пушкин. Улица Пушкина. Тула. Завод."
        ner = fake_ner(("Пушкин", "PER"), ("Пушкина", "PER"), ("Тула", "LOC"), ("Завод", "ORG"))
        start = text.index("Пушкина")
        result = review_candidates(text, ["PERSON"], ner, protected=[(start,start+7)])
        self.assertEqual(selected(text, result), [("PER", "Пушкин")])
        self.assertEqual(selected(text, review_candidates(text, ["LOCATION"], ner)), [("LOC", "Тула")])
        self.assertEqual(review_candidates(text, ["BIRTH_DATE"], None), [])
        self.assertEqual(review_candidates("[00:00:01] [СКРЫТО]\r\n", ["PERSON"], None), [])

    def test_chunk_boundaries(self):
        # Model context is bounded, offsets stay relative to the whole copy.
        text = ("[00:00:01] Петров " + "текст " * 4100 + "\r\n[00:00:02] Петров")
        calls = []
        result = review_candidates(text, ["PERSON"], fake_ner(("Петров", "PER")),
                                   on_chunk=lambda: calls.append(1))
        self.assertEqual(len(calls), 2)
        self.assertEqual([m["offset"] for m in result], [text.index("Петров"), text.rindex("Петров")])

    def test_speech_and_insurer_noise_leaves_correct_offsets(self):
        text = ("[00:00:03] Выдано 15 мая. В Ингосстрахе отказали.\r\n"
                "[00:00:08] Получили реквизиты Ингостраха. Затем пришёл Петров.\r\n"
                "[00:00:10] Выписка из реестра. 🎙 В Казани.\r\n"
                "[00:00:12] Читала, читала документы.\r\n[00:00:14] Уточни? Да.")
        ner = fake_ner(("Выдано", "PER"), ("Ингосстрахе", "LOC"), ("Ингостраха", "PER"),
                       ("Петров", "PER"), ("Выписка", "LOC"), ("Казани", "LOC"),
                       ("Читала", "PER"), ("Уточни", "PER"))
        matches = review_candidates(text, ["PERSON", "LOCATION"], ner, morphology=MORPH)
        self.assertEqual(selected(text, matches), [("PER", "Петров"), ("LOC", "Казани")])

    def test_do_not_discard_ambiguous_turns_or_explicit_names(self):
        for s, term, label in (
                ("[00:00:12] Сказала.", "Сказала", "PER"),
                ("[00:00:12] Имя: Надежда.", "Надежда", "PER"),
                ("[00:00:13] Деревня Госстрах.", "Госстрах", "LOC"),
                ("[00:00:14] Жил в Кирове.", "Кирове", "LOC"),
                ("[00:00:15] Свидетель: Ингосстрах.", "Ингосстрах", "PER"),
                ("[00:00:16] Выписка.", "Выписка", "LOC"),
                ("[00:00:17] Пила воду.", "Пила", "PER"),
                ("[00:00:19] Выдано Петрову.", "Выдано Петрову", "PER"),
                ("[00:00:22] В Тестгострахе.", "Тестгострахе", "LOC")):
            with self.subTest(term=term):
                matches = review_candidates(s, ["PERSON", "LOCATION"], fake_ner((term, label)), morphology=MORPH)
                self.assertEqual(selected(s, matches), [(label, term)])


if __name__ == "__main__":
    unittest.main()
