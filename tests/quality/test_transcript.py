"""Synthetic Russian transcripts. Run in the pii-local environment."""
from pathlib import Path
import sys
import unittest

from pymorphy3 import MorphAnalyzer

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Anonymizer" / "audio"))
from redaction import transcript_tokens, extra_masks, masked_transcript


MORPH = MorphAnalyzer()
HIDE = "[СКРЫТО]"


def mask(text, category="BIRTH_DATE", seeds=(), places=()):
    tokens = transcript_tokens(text)
    additions = extra_masks(tokens, [category], set(seeds), set(places), MORPH)
    return masked_transcript(text, tokens, additions | set(seeds))


class SpeakerLabels(unittest.TestCase):
    def test_protect_only_format_labels_after_timestamp(self):
        source = ("[00:00:01] [Участник 2 · Истец] Слова.\r\n"
                  "[00:00:02] [Участник ?] Ответ.\n"
                  "[00:00:03] [Говорят одновременно] Вопрос.")
        self.assertEqual([w[0] for w in transcript_tokens(source)], ["Слова.", "Ответ.", "Вопрос."])
        forged = "[00:00:01] [Участник 2 · Иванов] Текст."
        self.assertIn("Иванов]", [w[0] for w in transcript_tokens(forged)])

    def test_category_crosses_speaker_and_mask_preserves_prefix(self):
        prefix = "[00:00:01] [Участник 1 · Судья] Дата рождения?\r\n[00:00:03] [Участник 2] "
        self.assertEqual(mask(prefix+"10 мая 1987."), prefix+"[СКРЫТО].")
        src = "[00:00:11] [Участник 1] Длинная 12,\n[00:00:13] [Участник 2] квартира 5."
        self.assertEqual(mask(src, "LOCATION"), src.replace(" 12,", " [СКРЫТО],").replace(" 5.", " [СКРЫТО]."))


class BirthDates(unittest.TestCase):
    def test_question_then_answer(self):
        for date in ("15 мая 1987", "15 05, 1987", "15-го, 5-го, 1987-го",
                     "15.05.1987", "15/05/87", "15-05-1987", "1987-05-15",
                     "пятнадцатого мая тысяча девятьсот восемьдесят седьмого",
                     "двадцать третье марта две тысячи первого", "1987"):
            with self.subTest(date=date):
                question = "[00:00:17] Дата и место рождения?\r\n[00:00:20] "
                self.assertEqual(mask(question + date + " года, город N."),
                                 question + HIDE + " года, город N.")

    def test_preceding_date_and_acronym(self):
        for tail in ("года рождения", "г.р.", "г. р."):
            self.assertEqual(mask("Истец 03.06.1990 " + tail), "Истец " + HIDE + " " + tail)
        self.assertEqual(mask("Родилась в 1990 году."), "Родилась в " + HIDE + " году.")
        self.assertEqual(mask("Истец 03.06.1990г.р."), "Истец " + HIDE + ".")
        self.assertEqual(mask("Д.р. 15.03.1991г."), "Д.р. " + HIDE + ".")

    def test_numbers_across_lines_keep_timestamps(self):
        src = "[00:00:01] Когда вы родились?\n[00:00:04] Пятого мая\n[00:00:06] 1987."
        self.assertEqual(mask(src), "[00:00:01] Когда вы родились?\n[00:00:04] [СКРЫТО]\n[00:00:06] [СКРЫТО].")

    def test_other_dates(self):
        for s in ("Заседание назначено на 30.06.2026.",
                  "Дату рождения не помню. 30 мая 2022 года вынесено решение.",
                  "Свидетельство о рождении от 30.05.2022.",
                  "В 2021 году суд запросил дату рождения.",
                  "Дата рождения? Следующее заседание 15.01.2027.",
                  "Срок до 10 сентября 2026 года. Адрес регистрации тот же."):
            self.assertEqual(mask(s), s)
        self.assertEqual(mask("Дата рождения: 12.12.1980. Заседание 12.12.2020."),
                         "Дата рождения: [СКРЫТО]. Заседание 12.12.2020.")

    def test_category_off(self):
        self.assertEqual(mask("Родился 01.02.1999.", "LOCATION"), "Родился 01.02.1999.")


class Addresses(unittest.TestCase):
    def test_building_parts_and_punctuation(self):
        for label in ("дом 27А", "д. 15/2", "дом № 10-б", "корпус второй",
                      "строение 3", "кв. 102", "квартира сто двадцать пять",
                      "дом двадцать три дробь двадцать два", "д.12к2", "кв.31",
                      "дом 72 Б", "литера А"):
            with self.subTest(label=label):
                output = mask("Адрес: " + label + ". Дело 42.", "LOCATION")
                self.assertIn(HIDE, output)
                self.assertTrue(output.endswith(HIDE + ". Дело 42."))
                for part in label.replace("№", "").split()[1:]:
                    self.assertNotIn(part, output.split())

    def test_number_chain(self):
        for address in ("Лесная 15, город 21, квартира 37",
                        "Лесная, 15/21, квартира 37",
                        "ул. Лесная 15, к. 21, кв. 37",
                        "улица Лесная, д.15, корп.21, кв.37",
                        "дом 15 корпус 21 строение 37"):
            with self.subTest(address=address):
                self.assertNotRegex(mask(address, "LOCATION"), r"\d")
        text = "дом 15,\r\n[00:00:12] корпус 21, квартира\r\n[00:00:13] 37."
        result = mask(text, "LOCATION")
        self.assertIn("\r\n[00:00:12] ", result)
        self.assertIn("\r\n[00:00:13] ", result)
        self.assertNotRegex(result, r"15|21|37")

    def test_unrelated_numbers_and_categories(self):
        for s in ("Я был дома 3 дня. Дело № 57.", "Статья 21, стр. 17.",
                  "Оплатил 3000 рублей за квартиру.", "Дело 5. Квартира продана.",
                  "Адрес неизвестен. Заседание 12.03.2026.", "Срок 3 месяца."):
            self.assertEqual(mask(s, "LOCATION"), s)
        self.assertEqual(mask("дом 41 корпус 3", "PERSON"), "дом 41 корпус 3")


class DirectAddress(unittest.TestCase):
    def test_name_without_prior_detection(self):
        for name, phrase in (("Петров", "вы здесь?"), ("Иваныч", "ты всё понял?"),
                             ("Вукович", "скажите, пожалуйста."), ("Андреевна", "поясните."),
                             ("Мария", "ответьте на вопрос.")):
            with self.subTest(name=name):
                src = "[00:01:08] " + name + ", " + phrase
                self.assertEqual(mask(src, "PERSON"), "[00:01:08] [СКРЫТО], " + phrase)

    def test_require_personal_morphology_and_same_utterance(self):
        for src in ("Свидетель, вы видели?", "Москвич, вы откуда?",
                    "Сэндвич, ты сказал?", "Подождите, вы уже отвечали.",
                    "Вукович, заявление получено.", "Вукович, \r\n[00:03:04] Вы здесь?",
                    "Вукович,\nты здесь?", "Вукович. Вы здесь?"):
            with self.subTest(src=src):
                self.assertEqual(mask(src, "PERSON"), src)

    def test_places_categories_and_no_weak_propagation(self):
        street = "Улица Пушкина, вы уверены?"
        self.assertEqual(mask(street, "PERSON", places=[1]), street)
        src = "Вукович, вы здесь? Вукович."
        self.assertEqual(mask(src, "LOCATION"), src)
        self.assertEqual(mask(src, "PERSON"), "[СКРЫТО], вы здесь? Вукович.")


class RepeatedNames(unittest.TestCase):
    def test_both_directions_across_chunks(self):
        s = "У Соколова " + "слово " * 170 + "Соколов Иван. У Соколова и Ивана."
        result = mask(s, "PERSON", seeds=[172, 173])
        self.assertNotRegex(result, "Соколов|Иван")
        self.assertEqual(result.count("слово"), 170)

    def test_inflected_names_and_speech_error(self):
        result = mask("Сидоров Алексей Петрович. К Сидорову, Алексею Петровичу. Свидетель Сидарова.",
                      "PERSON", seeds=[0, 1, 2])
        self.assertEqual(result, "[СКРЫТО]. К [СКРЫТО]. Свидетель [СКРЫТО].")

    def test_no_expansion_of_places_or_ordinary_words(self):
        s = "Пушкин. Улица Пушкина, школа имени Пушкина. У Пушкина."
        self.assertEqual(mask(s, "PERSON", seeds=[0], places=[2, 5]),
                         "[СКРЫТО]. Улица Пушкина, школа имени Пушкина. У [СКРЫТО].")
        s = "Роман. Прочитал роман. Романова позвали."
        self.assertEqual(mask(s, "PERSON", seeds=[0]), "[СКРЫТО]. Прочитал роман. Романова позвали.")
        self.assertEqual(mask("Сидоров Сидорову", "LOCATION"), "Сидоров Сидорову")
        self.assertEqual(mask("Петров. Петрова.", "PERSON"), "Петров. Петрова.")

    def test_no_cross_record_state(self):
        self.assertEqual(mask("Иванов Иванову", "PERSON", seeds=[0]), HIDE)
        self.assertEqual(mask("Иванову", "PERSON"), "Иванову")


if __name__ == "__main__":
    unittest.main()
