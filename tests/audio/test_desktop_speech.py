"""Synthetic coverage for flags and timing in the desktop speech worker."""
from pathlib import Path
import sys
from types import SimpleNamespace as Item
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Anonymizer" / "audio"))
import desktop_speech
import speech
from desktop_speech import clock, repeats, review_spans

# The desktop runs both files as one program. Provide the same names here.
for name in ("load_model", "transcribe", "join_words", "load_gigaam", "transcribe_gigaam"):
    setattr(desktop_speech, name, getattr(speech, name))


class ModelSelectionTests(unittest.TestCase):
    def setUp(self):
        self.audio = np.full(3*16000, .08, np.float32)
        self.turn = Item(start=.1, end=2.9, text="Суд объявил перерыв.", words=[])
        for name in ("emit", "load_model", "load_gigaam", "transcribe", "transcribe_gigaam"):
            handle = patch.object(desktop_speech, name)
            setattr(self, name, handle.start())
            self.addCleanup(handle.stop)
        self.transcribe.return_value = iter([self.turn])
        self.transcribe_gigaam.return_value = iter([self.turn])

    def test_default_whisper_only_needs_primary_for_clear_speech(self):
        segments, alerts = desktop_speech.recognize_desktop(self.audio)
        self.assertEqual(segments, [self.turn])
        self.assertEqual(alerts, [])
        self.load_model.assert_called_once_with("large-v3-turbo")
        self.transcribe.assert_called_once_with(self.load_model.return_value, self.audio)
        self.load_gigaam.assert_not_called()
        self.transcribe_gigaam.assert_not_called()

    def test_fast_mode_keeps_expensive_confirmation_opt_in(self):
        self.turn.text = "Пример."
        item = Item(turn=self.turn, a=0, b=len(self.audio), quiet=True,
                    proposal=Item(text="Пример ответа."))
        with patch.object(desktop_speech, "retry_turns", return_value=[item]):
            segments, alerts = desktop_speech.recognize_desktop(self.audio, "gigaam-v4")
        self.assertEqual(segments[0].text, "Пример.")
        self.assertIn("Пример ответа.", alerts[0]["suggestion"])
        self.load_gigaam.assert_called_once_with()
        self.transcribe_gigaam.assert_called_once_with(self.load_gigaam.return_value, self.audio)
        self.load_model.assert_not_called()
        self.transcribe.assert_not_called()

    def test_fast_mode_rechecks_gaps_with_the_same_model(self):
        extra = Item(start=3.3, end=4., text="Дополнение.", words=[])
        self.transcribe_gigaam.side_effect = [[self.turn], [extra]]
        with patch("faster_whisper.vad.get_speech_timestamps", return_value=[{"start": 0, "end": 1}]):
            result, alerts = desktop_speech.recognize_desktop(np.tile(self.audio, 4), "gigaam-v4")
        self.assertEqual(result, [self.turn])
        self.assertEqual(alerts[0]["suggestion"], "Дополнение.")
        self.load_model.assert_not_called()
        self.load_gigaam.assert_called_once()
        self.assertEqual(self.transcribe_gigaam.call_count, 2)
        self.assertIs(self.transcribe_gigaam.call_args.args[0], self.load_gigaam.return_value)

    def test_optional_whisper_confirmation(self):
        self.turn.text = "Пример."
        item = Item(turn=self.turn, a=0, b=len(self.audio), quiet=True,
                    proposal=Item(text="Пример ответа.", tokens=[], timestamps=[]))
        with patch.object(desktop_speech, "retry_turns", return_value=[item]), \
                patch.object(desktop_speech, "turbo_confirms", return_value=True):
            result, alerts = desktop_speech.recognize_desktop(self.audio, "gigaam-v4", True)
        self.load_model.assert_called_once_with("large-v3-turbo")
        self.assertEqual(result[0].text, "Пример ответа.")
        self.assertIn("Первый вариант", alerts[0]["suggestion"])

    def test_gigaam_proposals_do_not_replace_whisper(self):
        self.turn.text = "Пример."
        item = Item(turn=self.turn, a=0, b=len(self.audio), quiet=True,
                    proposal=Item(text="Пример же."))
        with patch.object(desktop_speech, "weak_turns", return_value=[(self.turn, 0, 0, True)]), \
                patch.object(desktop_speech, "retry_turns", return_value=[item]):
            result, alerts = desktop_speech.recognize_desktop(self.audio)
        self.assertEqual(result[0].text, "Пример.")
        self.assertIn("Пример же.", alerts[0]["suggestion"])
        self.load_model.assert_called_once()

    def test_missing_optional_gigaam_preserves_whisper_and_flags(self):
        self.load_gigaam.side_effect = FileNotFoundError()
        with patch.object(desktop_speech, "weak_turns", return_value=[(self.turn, 0, 0, True)]):
            result, alerts = desktop_speech.recognize_desktop(self.audio)
        self.assertEqual(result[0].text, "Суд объявил перерыв.")
        self.assertEqual(alerts[0]["label"], "Тихая речь")

    def test_missing_primary_never_silently_switches(self):
        self.load_model.side_effect = FileNotFoundError()
        with self.assertRaises(FileNotFoundError):
            desktop_speech.recognize_desktop(self.audio)
        self.load_gigaam.assert_not_called()
        self.load_gigaam.side_effect = FileNotFoundError()
        with self.assertRaises(FileNotFoundError):
            desktop_speech.recognize_desktop(self.audio, "gigaam-v4")
        self.load_model.assert_called_once()

    def test_no_download_or_unexpected_model(self):
        for invalid in ("small", "unknown", "../large-v3-turbo", "", None):
            with self.assertRaises(ValueError):
                desktop_speech.recognize_desktop(self.audio, invalid)
        self.load_model.assert_not_called()
        self.load_gigaam.assert_not_called()

    def test_no_speech_does_not_load_second_model(self):
        self.transcribe.return_value = iter([Item(text=" ", end=2.)])
        self.assertEqual(desktop_speech.recognize_desktop(self.audio), ([], []))
        self.load_gigaam.assert_not_called()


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

    def test_join_subword_tokens(self):
        words = speech.join_words([" Су", "д", " ид", "ёт", "."], [0.5, 0.7, 1.0, 1.2, 1.4], 10, 14)
        self.assertEqual([w.word for w in words], [" Суд", " идёт."])
        self.assertEqual([(w.start, w.end) for w in words], [(10.5, 11.0), (11.0, 12.0)])
        self.assertEqual(speech.join_words([], [], 0, 1), [])

    def test_gigaam_segments_keep_recording_time(self):
        result = Item(text=" Не признаю. ", tokens=[" Не", " признаю", "."], timestamps=[0.2, 0.5, 0.9])
        model = Item(recognize=lambda audio, sample_rate: result)
        parts = [dict(start=16000, end=48000), dict(start=320000, end=336000)]
        with patch("faster_whisper.vad.get_speech_timestamps", return_value=parts):
            segments = list(speech.transcribe_gigaam(model, [0] * 400000))
        self.assertEqual([(s.start, s.end, s.text) for s in segments],
                         [(1, 3, "Не признаю."), (20, 21, "Не признаю.")])
        self.assertAlmostEqual(segments[1].words[0].start, 20.2)
        # The silence between the two stretches still reaches the reviewer.
        self.assertEqual([label for *_, label in review_spans(segments, 22)], ["Пауза или пропуск"])

    def test_missing_primary_model(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", LOCALAPPDATA=folder):
            with self.assertRaises(FileNotFoundError):
                speech.load_gigaam()

    def second_pass(self, speech_found, load):
        spans = [(2, 12, "Пауза или пропуск"), (30, 45, "Повтор")]
        words = [Item(start=8, end=9, word=" слово")]
        with patch.object(desktop_speech, "review_spans", return_value=spans), \
                patch.object(desktop_speech, "emit"), \
                patch.object(desktop_speech, "load_model", side_effect=load) as loader, \
                patch.object(desktop_speech, "transcribe", return_value=[Item(words=words)]), \
                patch("faster_whisper.vad.get_speech_timestamps", return_value=speech_found):
            return desktop_speech.second_pass([0] * 960000, []), loader

    def test_turbo_loads_once_and_only_suggests(self):
        alerts, loader = self.second_pass([1], lambda name: object())
        loader.assert_called_once_with("large-v3-turbo")
        self.assertEqual([a["label"] for a in alerts], ["Возможный пропуск", "Повтор"])
        self.assertEqual(alerts[0]["suggestion"], "слово")

    def test_transcript_survives_without_turbo(self):
        alerts, loader = self.second_pass([1], FileNotFoundError)
        self.assertEqual(loader.call_count, 1)
        self.assertEqual([a["suggestion"] for a in alerts], ["", ""])
        self.assertTrue(all("без сверки Turbo" in a["label"] for a in alerts))

    def test_silence_does_not_load_turbo(self):
        with patch.object(desktop_speech, "review_spans", return_value=[(0, 9, "Пауза или пропуск")]), \
                patch.object(desktop_speech, "emit"), \
                patch.object(desktop_speech, "load_model") as loader, \
                patch("faster_whisper.vad.get_speech_timestamps", return_value=[]):
            alerts = desktop_speech.second_pass([0] * 160000, [])
        loader.assert_not_called()
        self.assertEqual(alerts[0]["label"], "Длинная пауза")


class WeakSpeechTests(unittest.TestCase):
    rate = 16000

    def tone(self, amplitude, frequency=400):
        t = np.arange(self.rate)/self.rate
        return (amplitude*np.sin(2*np.pi*t*frequency)).astype('float32')

    def test_gain_and_input_unchanged(self):
        faint = self.tone(.002)
        faint[200] = 1.
        original = faint.copy()
        for fn in (desktop_speech.lift_quiet_recording, desktop_speech.enhance):
            result = fn(faint)
            self.assertEqual(result.dtype, np.float32)
            self.assertEqual(len(result), len(faint))
            self.assertTrue(np.isfinite(result).all())
            self.assertLessEqual(np.abs(result).max(), 1.)
            self.assertGreater(desktop_speech.voice_level(result), desktop_speech.voice_level(faint)+12)
            np.testing.assert_array_equal(original, faint)

    def test_quiet_lift_skips_normal_tracks_and_silence(self):
        for signal in [self.tone(.4), self.tone(.00001), np.zeros(20), np.zeros(16000)]:
            self.assertIs(desktop_speech.lift_quiet_recording(signal), signal)
        self.assertEqual(desktop_speech.voice_level(np.array([])), -120.)
        np.testing.assert_array_equal(desktop_speech.enhance(np.zeros(16000)), np.zeros(16000))
        self.assertLess(np.abs(desktop_speech.enhance(self.tone(.1, 8))[100:-100]).max(), .02)

    def test_isolated_short_turn_and_quiet_voice(self):
        audio = np.tile(self.tone(.2), 13)
        audio[16000:32000] = self.tone(.02)
        segments = [Item(start=i, end=i+1, text="Пример.") for i in (0, 1, 2, 5, 11, 12)]
        found = list(desktop_speech.weak_turns(audio, segments))
        self.assertEqual([(s.start, quiet) for s, l, r, quiet in found], [(1, True), (5, False)])
        self.assertEqual(found[0][1:3], (0, 0))
        self.assertEqual(list(desktop_speech.weak_turns(audio, [])), [])
        self.assertEqual(list(desktop_speech.weak_turns(audio*0, segments)), [])

    def retry(self, source, outputs):
        audio = np.tile(self.tone(.002), 6)
        turn = Item(start=2., end=3., text=source, words=[])
        model = Mock()
        model.recognize.side_effect = [Item(text=t, tokens=[" Пример", " ответа"],
                                            timestamps=[.4, 1.1]) for t in outputs]
        with patch.object(desktop_speech, "emit"):
            checks = desktop_speech.retry_turns(model, audio, [turn])
        return audio, turn, checks

    def test_stable_original_preserved(self):
        for variants in (["Суд идёт!"], ["Кто идёт", "Суд идет."], ["Кто?", "Тут.", "Суд идет."]):
            _, turn, checks = self.retry("Суд идёт.", variants)
            self.assertFalse(checks)
            self.assertEqual(turn.text, "Суд идёт.")

    def test_three_disagree_or_guess_is_too_short(self):
        for variants in (["Урок.", "Вопрос.", "Ответ."], ["Я.", "Я."], ["", ""]):
            _, turn, checks = self.retry("Срок.", variants)
            self.assertIsNone(checks[0].proposal)
            alert = desktop_speech.resolve_turn(checks[0], False)
            self.assertEqual(turn.text, "Срок.")
            self.assertIn("Проверьте", alert["suggestion"])

    def test_text_changes_only_after_confirmation(self):
        _, turn, checks = self.retry("Пример.", ["Пример ответа.", "Другое.", "пример ответа"])
        check = checks[0]
        self.assertEqual(turn.text, "Пример.")
        first = desktop_speech.resolve_turn(check, False)
        self.assertIn("Пример ответа.", first["suggestion"])
        self.assertEqual(turn.text, "Пример.")
        final = desktop_speech.resolve_turn(check, True)
        self.assertEqual(turn.text, "Пример ответа.")
        self.assertIn("Пример.", final["suggestion"])
        self.assertAlmostEqual(turn.words[0].start, 1.2)
        self.assertAlmostEqual(turn.start, 1.1)
        self.assertEqual(final["start"], turn.start)
        self.assertLessEqual(turn.end, check.b/self.rate)

    def test_unconfirmed_change_remains_a_suggestion(self):
        audio, turn, checks = self.retry("Пример.", ["Пример ответа."]*2)
        with patch.object(desktop_speech, "emit"), \
                patch.object(desktop_speech, "load_model", side_effect=FileNotFoundError):
            alerts = desktop_speech.second_pass(audio, [turn], checks)
        self.assertEqual(turn.text, "Пример.")
        self.assertEqual(len(alerts), 1)
        self.assertIn("Пример ответа.", alerts[0]["suggestion"])

    def test_higher_risk_edits(self):
        for before, after in (("Петров.", "Иванов."), ("Дело.", "Дело 18."),
                              ("Согласен.", "Не согласен."), ("Нет.", "Ответ нет."),
                              ("Присутствует.", "Присутствует Иванов."),
                              ("Решили.", "Решили двадцать вопросов."),
                              ("Понятно.", "Понятие."), ("Дата.", "Дата РФ."),
                              ("Он пришёл.", "Свидетель пришёл.")):
            self.assertIsNone(desktop_speech.expansion_kind(before, after))
        self.assertEqual(desktop_speech.expansion_kind("Пример.", "Пример ответа."), "confirm")
        self.assertEqual(desktop_speech.expansion_kind("Трудно.", "Очень трудно."), "extend")
        self.assertEqual(desktop_speech.expansion_kind("Okay.", "Документы."), "confirm")

    def test_turbo_verifies_words_and_confidence(self):
        model = Mock()
        for probability, noise, logprob, text, accepted in (
                (.8, .01, -.25, "Пример.", True), (.4, .01, -.25, "Пример.", False),
                (.8, .6, -.25, "Пример.", False), (.8, .01, -1., "Пример.", False),
                (.8, .01, -.25, "Другой.", False)):
            seg = Item(words=[Item(word=text, probability=probability)],
                       no_speech_prob=noise, avg_logprob=logprob)
            model.transcribe.return_value = ([seg], None)
            self.assertEqual(desktop_speech.turbo_confirms(model, self.tone(.1), "Пример."), accepted)
            self.assertFalse(model.transcribe.call_args.kwargs["vad_filter"])


if __name__ == "__main__":
    unittest.main()
