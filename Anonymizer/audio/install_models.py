"""Separate provisioning step. In --check mode only read local files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import urllib.request


def valid(path, sha):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == sha


def provision(name, spec, check):
    folder = Path(os.environ["LOCALAPPDATA"]) / "AnonymizerPDF-Audio" / "models" / name
    for filename, sha in spec["files"].items():
        target = folder / filename
        if valid(target, sha):
            continue
        if check:
            raise RuntimeError(f"Missing or invalid {name}/{filename}")
        folder.mkdir(parents=True, exist_ok=True)
        print("Downloading", name, filename, flush=True)
        url = f"https://huggingface.co/{spec['repo']}/resolve/{spec['revision']}/{filename}?download=true"
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as stream:
            tmp = Path(stream.name)
        try:
            with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as output:
                shutil.copyfileobj(response, output, 1024*1024)
            if not valid(tmp, sha):
                raise RuntimeError(f"SHA256 mismatch for {name}/{filename}")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
    print("Verified", name, spec["revision"], flush=True)


if __name__ == "__main__":
    specs = json.loads(Path(__file__).with_name("models.lock.json").read_text("utf8"))
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Verify local SHA256 values without downloading")
    parser.add_argument("--models", nargs="+", choices=specs.keys(), default=list(specs))
    args = parser.parse_args()
    for name in args.models:
        provision(name, specs[name], args.check)
