"""Regression checks for orientation confidence and run comparisons."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

from compare_speed import compare_masks

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"Anonymizer"))
from core import clearly_upright


class SpeedTest(unittest.TestCase):
    @staticmethod
    def words(tokens):
        return [(0, 0, 0, 0, text) for text in tokens]

    def test_orientation_requires_varied_dictionary_words(self):
        tokens = ["текст" + chr(1072 + i//20) + chr(1072 + i%20) for i in range(100)]
        morphology = Mock()
        morphology.word_is_known.side_effect = set(tokens).__contains__
        self.assertTrue(clearly_upright(self.words(tokens), morphology))
        for weak in ([], tokens[:40], tokens[:2] * 75, tokens[:60] + ["unknown"] * 50,
                     tokens + ["123"] * 250, ["abc"] * 500):
            self.assertFalse(clearly_upright(self.words(weak), morphology))

    def test_equal_mask_count_is_not_equivalence(self):
        page = dict(angle=0, kinds=["PERSON"], boxes=[[0, 0, .1, .1]], note="")
        copy = dict(page, boxes=[[0, 0, .15, .1]])
        changes = compare_masks([page, page], [dict(page, angle=90), copy])
        self.assertEqual(changes, dict(angle=[1], boxes=[2], kinds=[], note=[]))
        self.assertFalse(any(compare_masks([page], [page]).values()))
        with self.assertRaises(ValueError):
            compare_masks([page], [])
