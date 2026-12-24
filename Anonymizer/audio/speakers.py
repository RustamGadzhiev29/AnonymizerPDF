"""Local speaker turns. Appended to speech.py before the desktop entry point."""
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
import os
import re


def speaker_turns(audio, count, progress):
    """Only recording-local integer labels leave sherpa. Never persist embeddings."""
    import sherpa_onnx as sherpa

    root = Path(os.environ["LOCALAPPDATA"]) / "AnonymizerPDF-Audio" / "models"
    segmentation = require_local(root / "speaker-segmentation" / "model.onnx")
    embedding = require_local(root / "speaker-embedding" / "wespeaker_en_voxceleb_resnet34.onnx")
    if not segmentation.is_file() or not embedding.is_file():
        raise FileNotFoundError()
    if not 0 <= count <= 12:
        raise ValueError("Invalid speaker count")
    if count == 1:
        return [(0., len(audio)/16000, 0)]
    config = sherpa.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa.OfflineSpeakerSegmentationPyannoteModelConfig(
                model=str(segmentation), window_shift_ratio=.4), num_threads=2),
        embedding=sherpa.SpeakerEmbeddingExtractorConfig(model=str(embedding), num_threads=2),
        clustering=sherpa.FastClusteringConfig(num_clusters=count or -1, threshold=.8),
        min_duration_on=.2, min_duration_off=.3)
    if not config.validate():
        raise ValueError("Invalid speaker configuration")
    engine = sherpa.OfflineSpeakerDiarization(config)
    if engine.sample_rate != 16000:
        raise ValueError("Invalid speaker sample rate")

    def on_progress(done, total):
        if done % 5 == 0 or done == total:
            progress("Разделение голосов…", done, total)
        return 0

    result = engine.process(audio, callback=on_progress)
    return [(s.start, s.end, s.speaker) for s in result.sort_by_start_time()
            if s.speaker >= 0 and s.end > s.start]


def _voice_at(start, end, turns):
    """Vote by covered time, distinguishing overlap from a clean change of voice."""
    duration = max(.001, end-start)
    coverage = defaultdict(float)
    for a, b, speaker in turns:
        covered = min(end, b) - max(start, a)
        if covered > 0:
            coverage[speaker] += covered
    if not coverage:
        return None
    ordered = sorted(coverage, key=coverage.get, reverse=True)
    best = ordered[0]
    if len(ordered) > 1:
        second = coverage[ordered[1]]
        if coverage[best] + second > duration*1.35:
            return "overlap"
        if second > .8 * coverage[best]:
            return None
    return best if coverage[best] >= .25 * duration else None


def _timed_words(words, tokens):
    """Whisper can time pieces of a hyphenated word or punctuation separately."""
    if len(words) == len(tokens) and all(w.word.strip() == t[0] for w, t in zip(words, tokens)):
        return words
    pieces = [w for w in words if w.word.strip()]
    result = []
    i = 0
    for token in tokens:
        start = i
        remaining = token[0]
        while remaining and i < len(pieces):
            piece = pieces[i].word.strip()
            if not remaining.startswith(piece):
                return []
            remaining = remaining[len(piece):]
            i += 1
        if remaining:
            return []
        result.append(SimpleNamespace(start=pieces[start].start, end=pieces[i-1].end))
    return result if i == len(pieces) else []


def _word_voices(segment, tokens, turns):
    """Keep source substrings. The recognizer may not have a timestamp for every token."""
    words = _timed_words(segment.words or [], tokens)
    if not words:
        return [(_voice_at(segment.start, segment.end, turns), segment.start)]
    labels = []
    for word in words:
        # GigaAM provides word onsets. Its estimated ends may include long pauses.
        a = max(segment.start, word.start-.08)
        b = min(segment.end, word.start+.48, max(word.start+.06, word.end-.06))
        labels.append(_voice_at(a, b, turns))
    # Very short gaps in segmentation shouldn't cut a continuous reply in three.
    for k in range(1, len(labels)-1):
        if (labels[k] is None and labels[k-1] == labels[k+1]
                and words[k].end-words[k].start < .6):
            labels[k] = labels[k-1]
    return [(label, w.start) for label, w in zip(labels, words)]


def speaker_lines(segments, turns, format_time):
    """Split on a word boundary even if several people occur in one ASR segment."""
    ids = {}
    lines = []
    cursor = 0
    for segment in segments:
        text = segment.text.strip()
        tokens = list(re.finditer(r"\S+", text))
        if not tokens:
            continue
        while cursor < len(turns) and turns[cursor][1] <= segment.start:
            cursor += 1
        end = cursor
        while end < len(turns) and turns[end][0] < segment.end:
            end += 1
        labels = _word_voices(segment, tokens, turns[cursor:end])
        boundaries = [0] + [i for i in range(1, len(labels)) if labels[i][0] != labels[i-1][0]]
        for k, first in enumerate(boundaries):
            label, time = labels[first]
            if label is None:
                title = "Участник ?"
            elif label == "overlap":
                title = "Говорят одновременно"
            else:
                number = ids.setdefault(label, len(ids)+1)
                title = f"Участник {number}"
            stop = tokens[boundaries[k+1]].start() if k+1 < len(boundaries) else len(text)
            sentence = text[tokens[first].start():stop].strip()
            stamp = segment.start if first == 0 else max(segment.start, min(time, segment.end))
            lines.append(f"[{format_time(stamp)}] [{title}] {sentence}")
    return "\n".join(lines)


def assign_speakers(audio, segments, count, format_time, progress):
    """An optional analysis failure must leave the already recognized text intact."""
    try:
        turns = speaker_turns(audio, count, progress)
        if not turns:
            return None, "Не удалось выделить голоса. Расшифровка сохранена без меток."
        return speaker_lines(segments, turns, format_time), ""
    except (ImportError, FileNotFoundError):
        return None, ("Для разделения голосов обновите аудиомодуль через "
                      "Anonymizer\\audio\\Install.ps1 -AppOnly. Текст сохранён без меток.")
    except Exception as exc:
        return None, f"Разделение голосов не выполнено ({type(exc).__name__}). Текст сохранён без меток."

