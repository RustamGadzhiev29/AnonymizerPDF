import subprocess
import sys
import unittest
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark import score, tokens, distance
import speech


class AudioChecks(unittest.TestCase):
    def test_russian(self):
        self.assertEqual(tokens("Акт — Ёлкина, № 15!"), ["акт", "елкина", "15"])
        self.assertEqual(score("Суд идёт.", "СУД идет!")["errors"], 0)
        self.assertEqual(score("Иск не признал", "Иск признал")["errors"], 1)
        self.assertEqual(score("Анна", "Алла")["errors"], 1)
        self.assertEqual(score("Решение", "Решение суда")["errors"], 1)
        self.assertEqual(distance([], ["да"]), 1)
        self.assertEqual(score("два слова", ""), {"words": 2, "errors": 2})
        with self.assertRaises(ValueError):
            score("! ", "тест")

    def test_reject_paths_as_model_names(self):
        with self.assertRaises(ValueError):
            speech.load_model("../model")

    def test_decode_and_arguments(self):
        import tempfile
        import wave
        # Use a new, local fixture and a stub instead of loading a model.
        def transcribe(audio, **options):
            self.assertEqual(len(audio), 16000)
            self.assertEqual(options["language"], "ru")
            self.assertTrue(options["word_timestamps"])
            return iter(["segment"]), None

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "образец.wav"
            with wave.open(str(path), "wb") as wav:
                wav.setparams((2, 2, 8000, 0, "NONE", ""))
                wav.writeframes(bytes(32000))
            self.assertEqual(speech.recognize(SimpleNamespace(transcribe=transcribe), path),
                             (1.0, ["segment"]))

    @unittest.skipUnless(sys.platform == "win32", "Windows path handling")
    def test_network_share(self):
        with self.assertRaises(ValueError):
            speech.require_local(r"\\test.invalid\share\test.wav")

    def test_worker_network_guard(self):
        program = """
import sys, socket
sys.path.insert(0, sys.argv[1])
import speech
speech.offline_worker()
try:
    socket.getaddrinfo('localhost', 0)
except PermissionError:
    pass
else:
    raise RuntimeError('Guard not active')
"""
        subprocess.run([sys.executable, "-I", "-B", "-c", program,
                        str(Path(speech.__file__).parent)], check=True)


if __name__ == "__main__":
    unittest.main()
