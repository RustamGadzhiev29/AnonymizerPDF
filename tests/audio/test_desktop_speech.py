"""Synthetic coverage for flags and timing in the desktop speech worker."""
from pathlib import Path
import sys
from types import SimpleNamespace as Item
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Anonymizer" / "audio"))
from desktop_speech import clock, repeats, review_spans


class SpeechReviewTests(unittest.TestCase):
    def test_gap_inside_segment_and_trailing_silence(self):
        words = [Item(start=1, end=2), Item(start=10, end=11)]
        seg = Item(start=1, end=11, words=words, text="Два слова")
        spans = review_spans([seg], 20)
        self.assertEqual([(x,y) for x,y,_ in spans], [(2,10),(11,20)])
        self.assertEqual(review_spans([], 7), [])
        self.assertEqual(clock(3661.98), "01:01:01")

    def test_repetition_across_segments(self):
        segments = [Item(start=i, end=i+1, words=[], text="Вопрос был задан ранее.")
                    for i in range(3)]
        self.assertFalse(repeats("да " * 11))
        self.assertTrue(repeats("да " * 12))
        self.assertEqual(review_spans(segments, 5), [(0,3,"Повтор")])
        self.assertEqual(review_spans(segments[:2], 5), [])


if __name__ == "__main__":
    unittest.main()
