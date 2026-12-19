"""Controls for the scoring logic. No model, files or network required."""
import unittest
from unittest.mock import patch

import numpy as np
import score


class ScoreTest(unittest.TestCase):
    def test_coverage_and_extra(self):
        truth = dict(mode="text", angle=0, skew=0, tokens=[
            ["a", "full_regular", 24, 24, 48, 48],
            ["b", "initials0", 72, 24, 96, 48],
            ["c", "initials1", 120, 24, 144, 48],
            ["d", "passport1", 168, 24, 192, 48],
            ["e", "", 216, 24, 240, 48],
        ])
        source = np.full((2250,1800), 255, np.uint8)
        for x in range(100,1000,200):
            source[120:180, x+20:x+80] = 45
        for angle in (0,90,180,270):
            with self.subTest(angle=angle):
                truth["angle"] = angle
                result = source.copy()
                boxes = []
                for x,x2 in ((100,200),(300,350),(700,800),(900,1000)):
                    boxes.append([x/1800,100/2250,x2/1800,200/2250])
                    result[100:200,x:x2] = 0
                found = dict(angle=(-angle)%360, boxes=boxes, note="")
                with patch.object(score, "gray", side_effect=[np.rot90(source,-angle//90),result]):
                    from unittest.mock import Mock
                    output = Mock(first_annot=None)
                    output.get_text.return_value = ""
                    output.get_images.return_value = [1]
                    page, items = score.measure(None,output,truth,found,{})
                self.assertEqual([r["state"] for r in items], ["full","partial","miss","full"])
                self.assertEqual(page["extras"],"e")
                self.assertEqual(page["false"],1)
                self.assertTrue(page["upright"])


if __name__ == "__main__":
    unittest.main()
