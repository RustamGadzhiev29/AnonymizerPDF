"""Local Russian speech recognition. No downloads or model identifiers at runtime."""
from pathlib import Path
import os
import sys

MODELS = ("small", "medium", "large-v3-turbo")


def require_local(path):
    if sys.platform == "win32":
        import ctypes
        path = Path(os.path.abspath(path))
        if len(path.drive) != 2 or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError("Select a local file")
    path = Path(path).resolve(strict=True)
    if sys.platform == "win32" and (len(path.drive) != 2 or
            ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6)):
        raise ValueError("Select a local file")
    return path


def offline_worker():
    """Use only inside the speech worker process, before importing ML libraries."""
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1",
                      TOKENIZERS_PARALLELISM="false")

    def deny_network(event, args):
        if event in {"socket.getaddrinfo", "socket.connect", "socket.sendto",
                     "socket.bind", "socket.gethostbyname", "socket.gethostbyaddr",
                     "urllib.Request"}:
            raise PermissionError("Network disabled in speech worker")
    sys.addaudithook(deny_network)


def load_model(name, threads=6):
    if name not in MODELS or threads < 1:
        raise ValueError("Unknown model or invalid thread count")
    root = Path(os.environ["LOCALAPPDATA"]) / "AnonymizerPDF-Audio" / "models"
    folder = require_local(root / name)
    required = ["config.json", "model.bin", "tokenizer.json"]
    required += (["preprocessor_config.json", "vocabulary.json"]
                 if name == "large-v3-turbo" else ["vocabulary.txt"])
    for filename in required:
        if not (folder / filename).is_file():
            raise FileNotFoundError(f"{name}: missing {filename}")
    from faster_whisper import WhisperModel
    return WhisperModel(str(folder), device="cpu", compute_type="int8", cpu_threads=threads,
                        num_workers=1, local_files_only=True)


def decode(source, *, desktop=False):
    import av
    import numpy as np
    # Only the supplied file object is needed. Forbid secondary URLs / playlists.
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    pcm = bytearray()
    with require_local(source).open("rb") as stream:
        with av.open(stream, mode="r", options={"protocol_whitelist": "pipe"}) as container:
            if desktop and container.format.name not in ("mp3", "wav"):
                raise ValueError("Unsupported audio container")
            if not container.streams.audio:
                raise ValueError("Missing audio stream")
            for frame in container.decode(audio=0):
                for out in resampler.resample(frame):
                    pcm.extend(out.to_ndarray().tobytes())
            for out in resampler.resample(None):
                pcm.extend(out.to_ndarray().tobytes())
    if not pcm:
        raise ValueError("Empty audio")
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    return audio


def transcribe(model, audio):
    segments, _ = model.transcribe(audio, language="ru", task="transcribe",
                                   temperature=0.0, beam_size=5, condition_on_previous_text=False,
                                   vad_filter=True, word_timestamps=True)
    return segments


def recognize(model, source):
    audio = decode(source)
    return len(audio) / 16000, list(transcribe(model, audio))
