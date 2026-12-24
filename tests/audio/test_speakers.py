"""Check diarization alignment without model files, networks or real recordings."""
from pathlib import Path
import re
import sys
from types import SimpleNamespace as Item
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"Anonymizer"/"audio"))
import speakers
from desktop_speech import clock


def segment(start, text):
    parts = text.split()
    return Item(start=start, end=start+len(parts)*.5, text=text,
                words=[Item(word=' '+w, start=start+i*.5+.13, end=start+(i+1)*.5)
                       for i, w in enumerate(parts)])


class SpeakerTests(unittest.TestCase):
    def test_whisper_punctuation_and_hyphen_pieces_keep_voice_change(self):
        turn = segment(0, "Кто-нибудь? Да.")
        turn.words = [Item(start=a,end=b,word=t) for a,b,t in [
            (0,.1," Кто"),(.1,.2,"-"),(.2,.48,"нибудь"),(.48,.48,"?"),(.61,1.," Да.")]]
        result = speakers.speaker_lines([turn], [(0, .5, 3), (.5, 1, 5)], clock)
        self.assertEqual(result, "[00:00:00] [Участник 1] Кто-нибудь?\n[00:00:00] [Участник 2] Да.")

    def test_changes_within_one_segment_and_stable_numbering(self):
        ss = [segment(4, "Вы согласны? Да, согласен."), segment(12, "Спасибо.")]
        result = speakers.speaker_lines(ss, [(4, 5, 7), (5, 6, 2), (12, 13, 7)], clock)
        self.assertEqual(result, "[00:00:04] [Участник 1] Вы согласны?\n"
                                 "[00:00:05] [Участник 2] Да, согласен.\n"
                                 "[00:00:12] [Участник 1] Спасибо.")
        self.assertIn("[Участник 1]", speakers.speaker_lines(ss[:1], [(4, 6, 2)], clock))

    def test_overlap_and_no_sound_are_not_attributed(self):
        s = segment(9, "Ответ? Ответ. Тишина.")
        out = speakers.speaker_lines([s], [(9, 10, 1), (9.5, 10, 5)], clock)
        self.assertIn("[Участник 1] Ответ?", out)
        self.assertIn("[Говорят одновременно] Ответ.", out)
        self.assertIn("[Участник ?] Тишина.", out)
        self.assertNotIn("[Участник 2]", out)

    def test_token_mismatch_never_rewrites_speech(self):
        s = segment(1, "Это   одна строка.")
        s.words[1].word = " другой"
        self.assertEqual(speakers.speaker_lines([s], [(1, 2.5, 2)], clock),
                         "[00:00:01] [Участник 1] Это   одна строка.")
        s.words = []
        self.assertIn("Это   одна строка.", speakers.speaker_lines([s], [], clock))

    def test_no_duplicate_or_lost_words_at_rapid_switches(self):
        s = segment(0, "Здравствуйте! Слышно? Да. 📄 Принято.")
        turns = [(0, 1, 7), (1, 1.5, 12), (1.5, 2.5, 7)]
        text = speakers.speaker_lines([s], turns, clock)
        body = re.sub(r"(?m)^\[.*?\] \[.*?\] ", "", text)
        self.assertEqual(body.split(), s.text.split())
        self.assertEqual(text.count("[Участник 1]"), 2)

    def test_empty_result_and_missing_models(self):
        sections = [segment(0, "Слушаем.")]
        for failure in (FileNotFoundError(), ImportError(), RuntimeError("do not display")):
            with patch.object(speakers, "speaker_turns", side_effect=failure):
                text, warning = speakers.assign_speakers([], sections, 0, clock, None)
                self.assertIsNone(text)
                self.assertNotIn("do not display", warning)
                self.assertIn("без меток", warning)
        with patch.object(speakers, "speaker_turns", return_value=[]):
            self.assertIsNone(speakers.assign_speakers([], sections, 0, clock, None)[0])

    def test_count_and_labels(self):
        with patch.object(speakers, "speaker_turns", return_value=[(1, 2, 0)]) as diarize:
            text, warning = speakers.assign_speakers([], [segment(1, "Понятно.")], 3, clock, None)
            diarize.assert_called_once_with([], 3, None)
            self.assertEqual(warning, "")
            self.assertIn("[Участник 1]", text)


if __name__ == "__main__":
    unittest.main()
