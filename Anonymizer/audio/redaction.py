"""Extra Russian transcript rules. All indices refer to the original non-time tokens."""
from collections import defaultdict
import re


# Never exempt arbitrary bracketed user input from the PII detector.
_ROLE = (r"Судья|Секретарь|Истец|Ответчик|Представитель|Прокурор|Адвокат|Свидетель|"
         r"Эксперт|Потерпевший|Подсудимый|Заявитель|Третье лицо|Переводчик")
_STAMP = r"^[ \t]*\[\d{2,}:\d\d:\d\d\]"
_SPEAKER = rf"[ \t]+\[(?:Участник (?:\?|[1-9]\d*(?: · (?:{_ROLE}))?)|Говорят одновременно)\]"
_PREFIX = rf"{_STAMP}(?:{_SPEAKER})?"


def transcript_tokens(text):
    # Preserve offsets even when a user indents a line or removes the space after a timestamp.
    clean = re.sub("(?m)" + _PREFIX, lambda m: " " * len(m[0]), text)
    return list(re.finditer(r"\S+", clean))


def masked_transcript(text, tokens, masks):
    output = []
    cursor = 0
    for i in sorted(masks):
        token = tokens[i]
        gap = text[cursor:token.start()]
        if i-1 not in masks or gap.strip() or "\n" in gap:
            output.extend((gap, "[СКРЫТО]"))
        cursor = token.end()
        if i+1 not in masks or "\n" in text[cursor:tokens[i+1].start()]:
            punctuation = re.search(r"[.,!?;:…]+$", token[0])
            if punctuation:
                output.append(punctuation[0])
    output.append(text[cursor:])
    return "".join(output)


_REVIEW_BREAK = re.compile("(?m)" + _PREFIX + r"[ \t]?|\[СКРЫТО\]|\r\n?|\n")


def _review_chunks(text, limit=24000):
    """Give NER context across lines without timestamps or mask placeholders.

    Each run maps a visible range to the copy. A suggestion can never include
    a time label, existing mask or line break, even when an entity spans them.
    """
    parts, runs = [], []
    cursor = size = 0
    for match in _REVIEW_BREAK.finditer(text):
        if cursor < match.start():
            end = size + match.start() - cursor
            runs.append((size, end, cursor))
            parts.append(text[cursor:match.start()])
            size = end
        cursor = match.end()
        sep = "\n" if match[0][0] in "\r\n" else " " if match[0] == "[СКРЫТО]" else ""
        if sep == "\n" and size >= limit:
            yield "".join(parts), runs
            parts, runs = [], []
            size = 0
        else:
            parts.append(sep)
            size += len(sep)
    if cursor < len(text):
        runs.append((size, size + len(text)-cursor, cursor))
        parts.append(text[cursor:])
    if runs:
        yield "".join(parts), runs


_PERSON_TAGS = {"Name", "Surn", "Patr"}
_PROPER_TAGS = _PERSON_TAGS | {"Geox"}
_INSURER = re.compile(r"(?:[а-яё]{2,16})?госс?трах(?:ом|[аеу])?")
_NAME_OR_PLACE_CUE = re.compile(
    r"\b(?:имя|фамилия|отчество|фио|свидетель|истец|ответчик|судья|секретарь|"
    r"гражданин|гражданка|город|улица|деревня|село|посёлок|поселок|ул|г)\s*[:.,]?\s*$", re.I)


def _short_reply(left, tail):
    """Keep question/answer context when speaker labels split a short exchange."""
    if not re.fullmatch(_STAMP + _SPEAKER + r"[ \t]*", left):
        return False
    question, sep, reply = tail.partition("\n")
    if not sep or question.strip() != "?":
        return False
    if not re.fullmatch(_STAMP + _SPEAKER + r"[ \t]+(?:[Дд]а|[Нн]ет)[.!]?", reply.split("\n")[0].strip()):
        return False
    def seconds(line):
        h, m, s = map(int, line.split("]", 1)[0].strip()[1:].split(":"))
        return h*3600 + m*60 + s
    return 0 <= seconds(reply) - seconds(left) <= 3


def _review_noise(text, start, end, tag, morph):
    """Only prune unambiguous single-word readings. Never change the copy."""
    word = text[start:end].lower()
    if not re.fullmatch("[а-яё]+", word):
        return False
    # Preserve fragments of longer names, explicit person/place cues and
    # isolated answers: short ASR turns may be garbled names or addresses.
    if (start and text[start-1] in "-‑") or text[end:end+1] in ("-", "‑"):
        return False
    left = text[max(0, start-64):start].split("\n")[-1]
    prefix = re.sub(_PREFIX, "", left).strip()
    right = text[end:end+64].split("\n")[0]
    if _NAME_OR_PLACE_CUE.search(prefix):
        return False
    if not re.search("[а-яёa-z0-9]", prefix+right, re.I):
        # For an isolated word require an unambiguous imperative and a nearby yes/no.
        if tag != "PER" or not _short_reply(left, text[end:end+128]):
            return False
        parses = morph.parse(word)
        return bool(parses) and all(p.is_known and "impr" in p.tag and
                                    not p.tag.grammemes & _PROPER_TAGS for p in parses)
    parses = morph.parse(word)
    if any(p.tag.grammemes & _PROPER_TAGS for p in parses):
        return False
    if _INSURER.fullmatch(word):
        # ASR sometimes drops the doubled consonant. Verify the corrected
        # word in the dictionary rather than accepting any invented brand.
        restored = word.replace("гострах", "госстрах")
        return any(p.is_known and ("Orgn" in p.tag or p.normal_form == "госстрах")
                   for p in morph.parse(restored))
    if word == "выписка" and re.match(r"\s+из\s+(?:истории|реестра|книги|карты|егрн|егрюл)\b", right, re.I):
        return True
    if tag != "PER" or not all(p.is_known and p.tag.POS in ("VERB", "PRTS") for p in parses):
        return False
    # A verb starting a sentence, followed by ordinary speech or a number.
    return not prefix and bool(re.match(r"(?:,?\s+[а-яё0-9]|\?\s+(?:[Дд]а|[Нн]ет)\b)", right))


def review_candidates(text, types, nlp, *, protected=(), on_chunk=None, morphology=None):
    """Return offsets only. spaCy counts code points, WPF counts UTF-16 code units."""
    labels = {tag for tag, kind in (("PER", "PERSON"), ("LOC", "LOCATION")) if kind in types}
    if not labels:
        return []
    results = []
    previous = units = protected_index = 0
    for part, runs in _review_chunks(text):
        if on_chunk:
            on_chunk()
        if not part.strip():
            continue
        index = 0
        for ent in nlp(part).ents:
            if ent.label_ not in labels:
                continue
            # Both entities and runs are ordered and non-overlapping.
            while index < len(runs) and runs[index][1] <= ent.start_char:
                index += 1
            j = index
            while j < len(runs) and runs[j][0] < ent.end_char:
                left, right, source = runs[j]
                j += 1
                start = source + max(left, ent.start_char) - left
                end = source + min(right, ent.end_char) - left
                while start < end and text[start].isspace():
                    start += 1
                while end > start and text[end-1].isspace():
                    end -= 1
                if start == end or not any(c.isalnum() for c in text[start:end]):
                    continue
                while protected_index < len(protected) and protected[protected_index][1] <= start:
                    protected_index += 1
                if protected_index < len(protected) and protected[protected_index][0] < end:
                    continue
                if (morphology is not None and ent.start_char >= left and ent.end_char <= right
                        and _review_noise(text, start, end, ent.label_, morphology)):
                    continue
                units += len(text[previous:start].encode("utf-16-le")) // 2
                length = len(text[start:end].encode("utf-16-le")) // 2
                results.append(dict(offset=units, length=length, tag=ent.label_))
                previous, units = end, units + length
    return results


# Only consume numbers next to an explicit cue. Keep the date of a hearing,
# money amounts and other numbers outside that phrase readable.
_CARDINAL = re.compile(
    r"ноль|нуль|один|одна|одно|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|"
    r"одиннадцать|двенадцать|тринадцать|четырнадцать|пятнадцать|шестнадцать|семнадцать|"
    r"восемнадцать|девятнадцать|двадцать|тридцать|сорок|пятьдесят|шестьдесят|семьдесят|"
    r"восемьдесят|девяносто|сто|двести|триста|четыреста|пятьсот|шестьсот|семьсот|восемьсот|девятьсот"
)
_ORDINAL = re.compile(
    r"(?:перв|втор|четверт|пят|шест|седьм|восьм|девят|десят|одиннадцат|двенадцат|"
    r"тринадцат|четырнадцат|пятнадцат|шестнадцат|семнадцат|восемнадцат|девятнадцат|"
    r"двадцат|тридцат|сороков|пятидесят|шестидесят|семидесят|восьмидесят|девяност|"
    r"тысячн|двухтысячн)(?:ого|ый|ой|ое|ом|ая|ую)|трет(?:ьего|ий|ье|ьем|ья|ью)"
)
_MONTH = re.compile(r"январ[ьяе]|феврал[ьяе]|март[ае]?|апрел[ьяе]|ма[йяе]|июн[ьяе]|июл[ьяе]|"
                    r"август[ае]?|сентябр[ьяе]|октябр[ьяе]|ноябр[ьяе]|декабр[ьяе]")
_NUMERIC_DATE = re.compile(r"(?:\d{1,2}[./-]\d{1,2}[./-](?:\d{2}|\d{4})|\d{4}-\d\d-\d\d)(?:г|г\.р)?")
_DATE_NUMBER = re.compile(r"(?:\d{1,2}|(?:19|20)\d\d)(?:-?(?:го|е|й|ого|г))?")
_BIRTH = re.compile(r"родил(?:ся|ась|ись)|рожден(?:а|ы)?")


def _date_part(word):
    return (_DATE_NUMBER.fullmatch(word) or _NUMERIC_DATE.fullmatch(word) or
            _MONTH.fullmatch(word) or _CARDINAL.fullmatch(word) or
            _ORDINAL.fullmatch(word) or word in ("тысяча", "тысячи"))


def _birth_dates(words):
    for i, word in enumerate(words):
        previous = words[max(0, i-4):i]
        if word.endswith("г.р") and (_NUMERIC_DATE.fullmatch(word) or re.fullmatch(r"(?:19|20)\d\dг\.р", word)):
            yield i
            continue
        if word in ("рождения", "рожденья", "г.р", "д.р", "др") or (word == "р" and previous[-1:] == ["г"]):
            # "15 мая 1987 года рождения", "1987 г. р.", "15.05.87 г.р."
            end = i - int(previous[-1:] in (["года"], ["год"], ["г"]))
            start = end
            while start > max(0, end-12) and _date_part(words[start-1]):
                start -= 1
            if start < end:
                yield from range(start, end)
                continue
            if not (word in ("д.р", "др", "г.р") or
                    set(previous) & {"дата", "дату", "датой", "даты", "год", "года", "день", "число"}):
                continue
        elif not _BIRTH.fullmatch(word):
            continue
        # A short answer may start in the next timestamped line.
        start = i + 1
        while start < min(len(words), i+5) and words[start] in {
            "", "я", "он", "она", "в", "у", "меня", "ваша", "назовите", "скажите", "пожалуйста", "ну"
        }:
            start += 1
        for j in range(start, min(len(words), start+12)):
            value = words[j]
            if not _date_part(value):
                break
            yield j
            if _NUMERIC_DATE.fullmatch(value) or re.match(r"(?:19|20)\d\d", value):
                break


_HOUSE = re.compile(r"дом(?:а|е|у)?|д|корпус(?:а|е)?|корп|строени[ея]|квартир[аеыу]|кв|литера?")
_ATTACHED = re.compile(r"(?:д|дом|кв|корп|стр|к)\.?№?\d+[а-яa-z]?(?:[/к-]\d+[а-яa-z]?)?")
_HOUSE_NUMBER = re.compile(r"№?\d{1,4}(?:-?[а-яa-z])?(?:[/к-]\d{1,4}[а-яa-z]?)?")
_STREET_LABELS = {"улица", "улице", "улицы", "ул", "проспект", "пр-т", "переулок", "пер", "набережная"}


def _address_number_end(words, start):
    if start >= len(words):
        return start
    if _HOUSE_NUMBER.fullmatch(words[start]):
        return start+1
    end = start
    while end < min(len(words), start+4) and (
            _CARDINAL.fullmatch(words[end]) or _ORDINAL.fullmatch(words[end])):
        end += 1
    return end


def _addresses(raw, words):
    # A local context is needed for ambiguous abbreviations such as "к." and "стр.".
    last_address = -20
    for i, word in enumerate(words):
        if word in _STREET_LABELS or word in ("адрес", "адресу", "проживаю", "проживает", "проживаете"):
            last_address = i
            continue
        recent = i - last_address <= 6
        if _ATTACHED.fullmatch(word) and (recent or word.startswith(("д", "кв", "корп"))):
            yield i
            last_address = i
            continue
        if _HOUSE.fullmatch(word) or (recent and word in ("к", "стр")):
            start = i + 1
        elif (recent and words[last_address] in _STREET_LABELS and i-last_address <= 4
              and _HOUSE_NUMBER.fullmatch(word)
              and not set(words[last_address+1:i]) & {"статья", "дело", "от", "до", "с", "на", "по", "в"}):
            start = i
        else:
            continue
        if start < len(words) and words[start] in ("№", "номер", "номером", "под"):
            start += 1
            if start < len(words) and words[start] == "номером":
                start += 1
        end = _address_number_end(words, start)
        if end == start:
            if word in ("литер", "литера") and start < len(words) and re.fullmatch("[а-яa-z]", words[start]):
                yield start
            continue
        if end < len(words) and (words[end] in {
                "дней", "дня", "день", "раза", "рублей", "лет", "года", "год", "месяца", "часа"
        } or _MONTH.fullmatch(words[end])):
            continue
        if end+1 < len(words) and words[end] in ("дробь", "/", "литера", "литер"):
            part = _address_number_end(words, end+1)
            if part > end+1:
                end = part
            elif re.fullmatch("[а-яa-z]", words[end+1]):
                end += 2
        elif end < len(words) and re.fullmatch("[А-ЯЁA-Z]", raw[end]) and words[end] not in ("к", "и", "в", "с"):
            end += 1
        yield from range(start, end)
        last_address = end - 1
        if word in ("квартира", "кв", "квартиры", "квартире", "квартиру"):
            # ASR may omit "дом" or turn a slash into "город": "15, город 2, квартира 8".
            k = i - 1
            if k >= 0 and _HOUSE_NUMBER.fullmatch(words[k]):
                yield k
                if k >= 2 and words[k-1] in ("город", "дробь", "/", "к", "корпус") and _HOUSE_NUMBER.fullmatch(words[k-2]):
                    yield k-2


_RUSSIAN = re.compile(r"[а-я]+(?:-[а-я]+)*")
_DIRECT_ADDRESS = re.compile(
    r"[ \t]+(?:ты|вы|скажи(?:те)?|ответь(?:те)?|поясни(?:те)?|подскажите|уточните)\b", re.I)


def _addressed_people(tokens, raw, words, places, morph):
    """Recover a rare surname or patronymic in a direct form of address."""
    for i, token in enumerate(tokens[:-1]):
        if (i in places or not token[0].endswith(",") or not raw[i][:1].isupper()
                or not _RUSSIAN.fullmatch(words[i]) or not _DIRECT_ADDRESS.match(token.string, token.end())):
            continue
        parses = morph.parse(raw[i])
        # Require nominative personal morphology. For an out-of-dictionary
        # fragment require a productive ending as independent evidence.
        for p in parses:
            if "nomn" not in p.tag or not p.tag.grammemes & _PERSON_TAGS:
                continue
            if p.is_known:
                confident = p.score >= .2
            else:
                confident = p.score >= .05 and re.fullmatch(r"[а-я]{2,}(?:вич|вна|ыч|енко|швили|дзе)", words[i])
            if confident:
                yield i
                break


def _one_edit(a, b):
    """A single substitution, deletion or insertion, with no further propagation."""
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return a[i + int(len(a) == len(b)):] == b[i+1:]
    return True


def _repetitions(raw, words, people, places, morph):
    # Only seed from tags assigned to people, never from an address, phone or
    # the result of this expansion. Keep the dictionary local to one transcript.
    forms = set()
    variants = defaultdict(set)
    for i in people - places:
        word = words[i]
        if len(word) < 3 or not _RUSSIAN.fullmatch(word):
            continue
        parses = morph.parse(word)
        names = [p for p in parses if _PERSON_TAGS & p.tag.grammemes and p.score >= .05]
        if not names and (parses[0].is_known or not raw[i][:1].isupper()):
            continue
        forms.add(word)
        for name in names:
            forms.update(p.word.replace("ё", "е") for p in name.lexeme if "plur" not in p.tag)
    if not forms:
        return
    for form in forms:
        if len(form) >= 6:
            variants[form[:1]].add(form)
    for i, word in enumerate(words):
        if i in people or i in places or len(word) < 3 or not _RUSSIAN.fullmatch(word):
            continue
        upper = raw[i][:1].isupper()
        if word in forms:
            if upper or (_PERSON_TAGS & morph.parse(word)[0].tag.grammemes):
                yield i
        elif upper and len(word) >= 6 and any(_one_edit(word, f) for f in variants.get(word[0], ())):
            # Avoid expanding approximate matches to ordinary dictionary words.
            parse = morph.parse(word)[0]
            if not parse.is_known or _PERSON_TAGS & parse.tag.grammemes:
                yield i


def extra_masks(tokens, types, people, places, morphology):
    raw = [token[0].strip('«»"“”()[]:;,.!?…—–') for token in tokens]
    words = [word.lower().replace("ё", "е") for word in raw]
    masks = set()
    if "BIRTH_DATE" in types:
        masks.update(_birth_dates(words))
    if "LOCATION" in types:
        masks.update(_addresses(raw, words))
    if "PERSON" in types:
        masks.update(_addressed_people(tokens, raw, words, places, morphology))
        masks.update(_repetitions(raw, words, people, places, morphology))
    return masks
