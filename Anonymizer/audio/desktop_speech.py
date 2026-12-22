"""Appended to speech.py in the single-use desktop speech process."""
import json
import re


def emit(kind, **fields):
    print("APP " + json.dumps(dict(kind=kind, **fields)), flush=True)


def clock(seconds):
    n = int(seconds)
    return f"{n // 3600:02}:{n // 60 % 60:02}:{n % 60:02}"


def repeats(text):
    words = re.findall("[а-яa-z0-9]+", text.lower().replace("ё", "е"))
    for size in range(1, min(20, len(words) // 3) + 1):
        run = 0
        for i in range(size, len(words)):
            run = run + 1 if words[i-size] == words[i] else 0
            if run >= 2 * size and run + size >= 12:
                return True
    return False


def review_spans(segments, duration):
    # Check word timestamps too: a long pause can be inside one Whisper segment.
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


def second_pass(model, audio, segments):
    from faster_whisper.vad import get_speech_timestamps
    rate = 16000
    spans = review_spans(segments, len(audio) / rate)
    alerts = []
    for i, (start, end, label) in enumerate(spans):
        emit("progress", message=f"Сверка пауз и повторов • {i+1} из {len(spans)}",
             done=i, total=len(spans))
        if label != "Повтор":
            speech = get_speech_timestamps(audio[int(start*rate):int(end*rate)])
            if not speech:
                alerts.append(dict(start=start, end=end, label="Длинная пауза", suggestion=""))
                continue
            label = "Возможный пропуск"
        # Re-run with different boundaries. Never insert the model's guess automatically.
        before = max(0, start - 9)
        clip = audio[int(before*rate):int((end+9)*rate)]
        words = []
        for segment in transcribe(model, clip):
            for word in segment.words or [segment]:
                if start <= before + (word.start+word.end)/2 < end:
                    words.append(word.text if word is segment else word.word)
        alerts.append(dict(start=start, end=end, label=label, suggestion="".join(words).strip()))
    return alerts


def run_desktop():
    offline_worker()
    try:
        job = json.loads(sys.stdin.buffer.readline())
        path = require_local(job["path"])
        if path.suffix.lower() not in (".mp3", ".wav"):
            raise ValueError()
        emit("progress", message="Чтение аудиозаписи…")
        audio = decode(path, desktop=True)
        duration = len(audio) / 16000
        emit("progress", message="Загрузка Whisper Large-v3 Turbo…")
        model = load_model("large-v3-turbo")
        segments = []
        emit("progress", message="Распознавание русской речи…")
        for segment in transcribe(model, audio):
            if segment.text.strip():
                segments.append(segment)
            emit("progress", message=f"Распознано до {clock(segment.end)} из {clock(duration)}",
                 done=int(segment.end), total=max(1, int(duration)))
        alerts = second_pass(model, audio, segments)
        text = "\n".join(f"[{clock(s.start)}] {s.text.strip()}" for s in segments)
        emit("ok", text=text, alerts=alerts, duration=duration)
    except FileNotFoundError:
        emit("error", message="Проверьте наличие аудиофайла и локальной модели Large-v3 Turbo.")
    except MemoryError:
        emit("error", message="Недостаточно памяти. Закройте другие программы или разделите запись.")
    except Exception as exc:
        emit("error", message=f"Не удалось распознать запись ({type(exc).__name__}). Проверьте MP3 или WAV и установку аудиомодуля.")


if __name__ == "__main__":
    run_desktop()
