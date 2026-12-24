"""Appended to speech.py in the single-use desktop speech process."""
import json
import re
from types import SimpleNamespace


RATE = 16000
DEFAULT_MODEL = "large-v3-turbo"
FAST_MODEL = "gigaam-v4"


def voice_level(clip, percentile=80):
    """dBFS of typical active frames. A single click should not set the level."""
    import numpy as np
    count = len(clip) // 320
    if not count:
        return -120.
    frames = clip[:count*320].reshape(-1, 320)
    power = np.mean(frames * frames, axis=1)
    return float(np.percentile(10*np.log10(power + 1e-12), percentile))


def enhance(clip):
    """Remove slow rumble, then apply bounded gain and a soft peak limiter."""
    import numpy as np
    if len(clip) < 320:
        return clip.copy()
    # Subtract a centred 8 ms moving average without shifting timestamps.
    acc = np.cumsum(np.pad(clip, (63, 64), mode="reflect"), dtype=np.float64)
    acc = np.concatenate(([0.], acc))
    high = clip - (acc[128:] - acc[:-128]) / 128
    gain = np.clip(.088 / 10**(voice_level(high, 75) / 20), 1., 12.)
    return (.92 * np.tanh(high * gain)).astype(np.float32)


def lift_quiet_recording(audio):
    """Raise very low input before voice detection. Skip silence and normal levels."""
    import numpy as np
    if len(audio) < 320:
        return audio
    # Inspect at most 10,000 evenly spaced frames, including long recordings.
    frames = audio[:len(audio)//320*320].reshape(-1, 320)
    level = voice_level(frames[::max(1, (len(frames)+9999)//10000)].reshape(-1), 95)
    if not -75 < level < -36:
        return audio
    gain = min(16., 10 ** ((-24-level)/20))
    return np.tanh(audio * np.float32(gain))


def weak_turns(audio, segments):
    """Select quiet speech relative to this recording and isolated VAD fragments."""
    import numpy as np
    if not segments:
        return
    levels = [voice_level(audio[round(s.start*RATE):round(s.end*RATE)]) for s in segments]
    cutoff = np.clip(np.median(levels) - 9, -38., -30.)
    for i, (s, level) in enumerate(zip(segments, levels)):
        left = s.start - (segments[i-1].end if i else 0)
        right = (segments[i+1].start if i+1 < len(segments) else len(audio)/RATE) - s.end
        isolated = (s.end-s.start < 1.9 and len(s.text.split()) <= 2
                    and min(left, right) >= 1.4 and max(left, right) >= 4)
        if level > -75 and (level < cutoff or isolated):
            yield s, max(0., left*.75), max(0., right*.75), level < cutoff


def spoken(text):
    return re.findall("[а-яa-z0-9]+", text.lower().replace("ё", "е"))


def retry_turns(model, audio, segments, queue=None):
    """Compare context and enhanced audio on selected passages using GigaAM."""
    if queue is None:
        queue = list(weak_turns(audio, segments))
    checks = []
    for i, (turn, left, right, quiet) in enumerate(queue):
        emit("progress", message=f"Сверка тихих и обрывочных реплик • {i+1} из {len(queue)}",
             done=i, total=len(queue))

        def retry(padding, filtered):
            a = max(0, round((turn.start-min(padding, left))*RATE))
            b = min(len(audio), round((turn.end+min(padding, right))*RATE))
            clip = audio[a:b]
            result = model.recognize(enhance(clip) if filtered else clip, sample_rate=RATE)
            return result, a, b

        original = spoken(turn.text)
        raw, a, b = retry(1.2, False)
        guess = spoken(raw.text)
        if guess == original:
            continue
        other = spoken(retry(.95, True)[0].text)
        if other == original:
            continue
        if other != guess and turn.end-turn.start < 3 and max(left, right) > .95:
            other = spoken(retry(1.5, True)[0].text)
            if other == original:
                continue
        # Require agreement between the raw and enhanced clips. Ignore
        # tiny guesses such as one letter in response to rustling.
        agreed = guess == other and sum(map(len, guess)) >= 3 and not repeats(raw.text)
        if not agreed and len(original) > 2:
            continue
        checks.append(SimpleNamespace(turn=turn, quiet=quiet, a=a, b=b,
                                      proposal=raw if agreed else None))
    return checks


def expansion_kind(source, candidate):
    """Only consider short expansions. A change of speaker/meaning requires review."""
    old, new = spoken(source), spoken(candidate)
    if not old or not new or len(old) > 2 or len(new) > 6:
        return None
    if re.search(r"\d", source+candidate) or any(
            re.fullmatch(r"не|ни|нет|да|никогда|нельзя|без|никто|ничего|никак|нуль|ноль|один|одна|"
                         r"дв[ае]|три|четыре|пять|шесть|семь|восемь|девять|десять|сорок|сто|"
                         r".*(?:надцать|дцать|десят|сот|ста|сти)|(?:тысяч|миллион|миллиард).*", w)
            for w in old+new):
        return None
    if any(re.search(r"\s+[А-ЯЁA-Z]|[А-ЯЁA-Z]{2,}", s) for s in (source, candidate)):
        return None
    if len(old) == 1 and old[0] in {"mm", "okay", "oh", "uh", "hmm"}:
        return "confirm"
    if len(new) <= len(old):
        return None
    for j in range(len(new)-len(old)+1):
        if new[j:j+len(old)] == old:
            additions = new[:j] + new[j+len(old):]
            # Only insert conversational particles/modifiers without Turbo.
            if all(w in {"же", "ну", "бы", "как", "вот", "ведь", "очень", "тоже", "и", "то"} for w in additions):
                return "extend"
            return "confirm"
    if len(old) == 1 and len(old[0]) >= 5 and any(
            w.startswith(old[0][:5]) or w.endswith(old[0][-5:]) for w in new):
        return "confirm"
    return None


def turbo_confirms(model, clip, candidate):
    """Independent check without VAD cutting off the same quiet syllables again."""
    chunks, _ = model.transcribe(clip, language="ru", temperature=0., beam_size=3,
                                 condition_on_previous_text=False, vad_filter=False,
                                 word_timestamps=True, hallucination_silence_threshold=1.5)
    words = []
    for s in chunks:
        if s.no_speech_prob > .35 or s.avg_logprob < -.65 or not s.words:
            return False
        words.extend(s.words)
    return (bool(words) and min(w.probability for w in words) >= .45
            and spoken("".join(w.word for w in words)) == spoken(candidate))


def resolve_turn(item, accept):
    turn = item.turn
    label = "Тихая речь" if item.quiet else "Обрывок речи"
    suggestion = ""
    if accept:
        raw = item.proposal
        suggestion = "Первый вариант — " + turn.text
        label = "Уточнено • сверить"
        turn.text = raw.text.strip()
        turn.words = join_words(raw.tokens or [], raw.timestamps or [], item.a/RATE, item.b/RATE)
        if turn.words:
            turn.start = min(turn.start, max(item.a/RATE, turn.words[0].start-.1))
            turn.end = max(turn.end, min(item.b/RATE, turn.words[-1].end))
    elif item.proposal is not None:
        suggestion = "Вариант — " + item.proposal.text.strip()
    else:
        suggestion = "Варианты расходятся. Проверьте по звуку."
    return dict(start=turn.start, end=turn.end, label=label, suggestion=suggestion)


def emit(kind, **fields):
    print("APP " + json.dumps(dict(kind=kind, **fields)), flush=True)


def clock(seconds):
    n = int(seconds)
    return f"{n // 3600:02}:{n // 60 % 60:02}:{n % 60:02}"


def repeats(text):
    words = spoken(text)
    for size in range(1, min(20, len(words) // 3) + 1):
        run = 0
        for i in range(size, len(words)):
            run = run + 1 if words[i-size] == words[i] else 0
            if run >= 2 * size and run + size >= 12:
                return True
    return False


def review_spans(segments, duration):
    # Check word timestamps too: a long pause can be inside one segment.
    cursor = 0
    warnings = []
    recent = []
    for seg in segments:
        for item in (seg.words or [seg]):
            if item.start - cursor >= 8:
                warnings.append((cursor, item.start, "Пауза или пропуск"))
            cursor = max(cursor, item.end)
        recent.append(seg)
        while recent and seg.end - recent[0].end > 20:
            recent.pop(0)
        if repeats(" ".join(s.text for s in recent)):
            warnings.append((recent[0].start, seg.end, "Повтор"))
            recent.clear()
    if duration - cursor >= 8:
        warnings.append((cursor, duration, "Пауза или пропуск"))
    return sorted(warnings)


def second_pass(audio, segments, checks=(), *, use_turbo=True, giga=None, suggest_only=False):
    """Optional Turbo corroboration for GigaAM. Keep the main Whisper draft intact."""
    from faster_whisper.vad import get_speech_timestamps
    rate = 16000
    alerts = []
    model = None
    installed = True

    def turbo():
        nonlocal model, installed
        if model is None and installed:
            emit("progress", message="Загрузка Whisper Turbo для сверки…")
            try:
                model = load_model("large-v3-turbo")
            except FileNotFoundError:
                installed = False
        return model

    for item in checks:
        candidate = item.proposal.text if item.proposal is not None else ""
        kind = None if suggest_only else expansion_kind(item.turn.text, candidate)
        accept = kind == "extend"
        if kind == "confirm" and use_turbo and turbo() is not None:
            emit("progress", message="Сверка фрагмента с Whisper Turbo…")
            accept = turbo_confirms(model, audio[item.a:item.b], candidate)
        alerts.append(resolve_turn(item, accept))

    spans = review_spans(segments, len(audio) / rate)
    for i, (start, end, label) in enumerate(spans):
        emit("progress", message=f"Сверка пауз и повторов • {i+1} из {len(spans)}",
             done=i, total=len(spans))
        if label != "Повтор":
            speech = get_speech_timestamps(audio[int(start*rate):int(end*rate)])
            if not speech:
                alerts.append(dict(start=start, end=end, label="Длинная пауза", suggestion=""))
                continue
            label = "Возможный пропуск"
        if use_turbo and turbo() is None:
            alerts.append(dict(start=start, end=end, label=label + " (без сверки Turbo)", suggestion=""))
            continue
        if not use_turbo and giga is None:
            alerts.append(dict(start=start, end=end, label=label, suggestion=""))
            continue
        # Re-run with different boundaries. Never insert the model's guess automatically.
        before = max(0, start - 9)
        clip = audio[int(before*rate):int((end+9)*rate)]
        words = []
        for segment in (transcribe(model, clip) if use_turbo else transcribe_gigaam(giga, clip)):
            for word in segment.words or [segment]:
                if start <= before + (word.start+word.end)/2 < end:
                    words.append(word.text if word is segment else word.word)
        alerts.append(dict(start=start, end=end, label=label, suggestion="".join(words).strip()))
    return sorted(alerts, key=lambda alert: alert["start"])


def whisper_review(audio, segments):
    """Use the lighter recognizer for suggestions only, never to replace Whisper text."""
    queue = [item for item in weak_turns(audio, segments)
             if .05 <= item[0].end-item[0].start <= 25]
    if not queue and not review_spans(segments, len(audio)/RATE):
        return []
    try:
        emit("progress", message="Сверка отдельных фрагментов с GigaAM-v4…")
        giga = load_gigaam()
        checks = retry_turns(giga, audio, segments, queue)
        return second_pass(audio, segments, checks, use_turbo=False, giga=giga, suggest_only=True)
    except (ImportError, FileNotFoundError):
        # The primary model is usable on its own.
        alerts = second_pass(audio, segments, use_turbo=False)
        alerts.extend(dict(start=s.start, end=s.end, label="Тихая речь" if quiet else "Обрывок речи",
                           suggestion="") for s, _, _, quiet in queue)
        return sorted(alerts, key=lambda alert: alert["start"])


def recognize_desktop(audio, name=DEFAULT_MODEL, verify_fast=False):
    if name not in (DEFAULT_MODEL, FAST_MODEL):
        raise ValueError("Unknown speech model")
    fast = name == FAST_MODEL
    title = "GigaAM-v4" if fast else "Whisper Large-v3 Turbo"
    emit("progress", message=f"Загрузка {title}…")
    model = load_gigaam() if fast else load_model(DEFAULT_MODEL)
    segments = []
    duration = len(audio)/RATE
    emit("progress", message=f"Распознавание русской речи • {title}…")
    for segment in (transcribe_gigaam(model, audio) if fast else transcribe(model, audio)):
        if segment.text.strip():
            segments.append(segment)
        emit("progress", message=f"Распознано до {clock(segment.end)} из {clock(duration)}",
             done=int(segment.end), total=max(1, int(duration)))
    if not segments:
        return [], []
    if fast:
        checks = retry_turns(model, audio, segments)
        if verify_fast:
            del model
            return segments, second_pass(audio, segments, checks)
        return segments, second_pass(audio, segments, checks, use_turbo=False, giga=model)
    del model
    return segments, whisper_review(audio, segments)


def run_desktop():
    offline_worker()
    name = DEFAULT_MODEL
    try:
        job = json.loads(sys.stdin.buffer.readline())
        name = job.get("model", DEFAULT_MODEL)
        if name not in (DEFAULT_MODEL, FAST_MODEL):
            emit("error", message="Выберите доступную модель распознавания.")
            return
        path = require_local(job["path"])
        if path.suffix.lower() not in (".mp3", ".wav"):
            raise ValueError()
        emit("progress", message="Чтение аудиозаписи…")
        audio = lift_quiet_recording(decode(path, desktop=True))
        duration = len(audio) / 16000
        segments, alerts = recognize_desktop(audio, name, job.get("verifyFast", False))
        text, warning = None, ""
        if segments and job.get("diarize", False):
            def progress(message, done, total):
                emit("progress", message=message, done=done, total=total)
            progress("Определение участников по голосам…", 0, 0)
            text, warning = assign_speakers(audio, segments, job.get("speakerCount", 0), clock, progress)
        if text is None:
            text = "\n".join(f"[{clock(s.start)}] {s.text.strip()}" for s in segments)
        emit("ok", text=text, alerts=alerts, duration=duration, speakerWarning=warning, model=name)
    except FileNotFoundError:
        title = "GigaAM-v4" if name == FAST_MODEL else "Whisper Large-v3 Turbo"
        emit("error", message=f"Не найден аудиофайл или модель {title}. Выберите другую модель или выполните Anonymizer\\audio\\Install.ps1 -AppOnly.")
    except ModuleNotFoundError:
        emit("error", message="Аудиомодуль устарел. Выполните Anonymizer\\audio\\Install.ps1 -AppOnly.")
    except MemoryError:
        emit("error", message="Недостаточно памяти. Закройте другие программы или разделите запись.")
    except Exception as exc:
        emit("error", message=f"Не удалось распознать запись ({type(exc).__name__}). Проверьте MP3 или WAV и установку аудиомодуля.")


if __name__ == "__main__":
    run_desktop()
