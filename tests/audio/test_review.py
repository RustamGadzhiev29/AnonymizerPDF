"""No case files or models are needed to run these checks."""
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark import distance
from compare_recordings import ORDER, check_results, fingerprint
from review_recordings import blocks, difference, edits, prepare, repeated_words, timed_reference, tokens


class ReviewChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.txt = self.root / "пример.txt"

    def test_edits_match_dynamic_programming(self):
        rng = random.Random(53)
        for _ in range(100):
            a, b = (rng.choices(["да", "нет", "не", "было"], k=rng.randrange(100))
                    for i in range(2))
            self.assertEqual(edits(a, b), distance(a, b))
        self.assertIsNone(difference([], []))
        self.assertEqual(difference([], ["нет"]), 100)
        self.assertEqual(difference(["не", "было"], ["было"]), 50)

    def test_repeated_words(self):
        self.assertEqual(repeated_words(["да"] * 11), 0)
        self.assertEqual(repeated_words(["да"] * 12), 12)
        self.assertEqual(repeated_words(["так", "ли", "это"] * 5 + ["да"]), 15)
        self.assertEqual(repeated_words(["да", "нет"] * 4), 0)

    def test_timed_text(self):
        self.txt.write_text("Заголовок\n[00:00:01 – 00:00:05] Всё.\n"
                            "[00:00:06 - 00:00:08] Нет!\n", "utf-8-sig")
        self.assertEqual(timed_reference(self.txt, 10), [[1, 5, "Всё."], [6, 8, "Нет!"]])
        with self.assertRaises(ValueError):
            timed_reference(self.txt, 4)
        self.txt.write_text("[00:00:01 - 00:00:02] Тест\nпродолжение", "utf8")
        with self.assertRaises(ValueError):
            timed_reference(self.txt, 10)

    def test_fallback_and_gaps(self):
        record = {"segments": [{"start": 1, "end": 4, "text": "Суд идёт.", "words": []},
                               {"start": 39, "end": 41, "text": "Не было.",
                                "words": [[39, 40, " Не", 0.9], [40, 41, " было.", 0.85]]}]}
        rows = blocks([record, {"segments": []}, record], 64)
        self.assertTrue(rows[0]["missing"])
        self.assertEqual(rows[0]["gap"], 100)
        self.assertEqual(tokens(" ".join(r["texts"][0] for r in rows)),
                         ["суд", "идет", "не", "было"])
        self.assertEqual(rows[0]["start"], 0)
        self.assertEqual(rows[-1]["end"], 64)
        self.assertTrue(all(a["end"] == b["start"] for a,b in zip(rows, rows[1:])))
        self.assertFalse(blocks([{"segments": []}]*3, 3)[0]["missing"])

    def test_review_with_and_without_automatic_txt(self):
        audio = self.root / "пример.mp3"
        audio.write_bytes(b"fixture")
        for i, name in enumerate(ORDER):
            data = dict(index=1, model=name, sha256=fingerprint(audio), duration=41,
                        elapsed=i+1, segments=[dict(start=18, end=21, words=[],
                        text="Да." if i else "Нет.")])
            (self.root / f"01-{name}.json").write_text(json.dumps(data), "utf8")
        check_results(self.root, [audio])
        report, = prepare(self.root, self.root)
        self.assertNotIn("refcount", report)
        self.assertEqual(report["pairs"], [100, 100, 0])
        self.txt.write_text("Заголовок\n[00:00:15 - 00:00:25] НЕТ!", "utf8")
        report, = prepare(self.root, self.root, self.root)
        self.assertEqual(report["refcount"], 1)
        self.assertEqual(report["changes"], [0, 1, 1])
        self.assertNotIn("wer", report)
        self.assertEqual(sum(len(r["reference"]) for r in report["rows"]), 2)
        self.assertTrue(report["source"].startswith("%"))
        audio.write_bytes(b"new fixture")
        with self.assertRaises(ValueError):
            check_results(self.root, [audio])
        with self.assertRaises(ValueError):
            prepare(self.root, self.root)


if __name__ == "__main__":
    unittest.main()
