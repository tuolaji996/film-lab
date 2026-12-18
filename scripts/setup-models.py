#!/usr/bin/env python3
"""Download optional Film Lab models and validate each file before installation."""

import argparse
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
GL = (
    ROOT / "glai" / "fsrcnnx16.glsl",
    "https://github.com/igv/FSRCNN-TensorFlow/releases/download/1.1/FSRCNNX_x2_16-0-4-1.glsl",
    "d5a24a271e5d9a3f7f7a053b150c460a44c25b3cf7f770857d57cc3a2e1c9965",
)


def valid(path: Path, digest: str) -> bool:
    if not path.is_file() or path.is_symlink():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def fetch(dest: Path, url: str, digest: str) -> None:
    if valid(dest, digest):
        print(f"Verified existing {dest.name}")
        return
    print(f"Downloading {dest.name}", flush=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as directory:
        staged = Path(directory) / dest.name
        for attempt in range(3):
            try:
                request = Request(url, headers={"User-Agent": "Film-Lab-Setup/1.0"})
                with urlopen(request, timeout=120) as response, staged.open("wb") as file:
                    shutil.copyfileobj(response, file, 1024 * 1024)
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
        if not valid(staged, digest):
            raise ValueError(f"SHA-256 mismatch for {dest.name}")
        staged.replace(dest)


def install_vsr() -> None:
    sys.path.insert(0, str(ROOT))
    try:
        from vsr_vendor import convert
    except ModuleNotFoundError as error:
        raise SystemExit("Install requirements-vsr.txt first.") from error
    output = MODELS / "realbasicvsr_ema.pt"
    if valid(output, convert.EMA_SHA256):
        print(f"Verified existing {output.name}")
        return
    MODELS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=MODELS) as directory:
        path = Path(directory) / "realbasicvsr.pth"
        fetch(path, convert.URL, convert.SHA256)
        convert.convert(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gl", action="store_true", help="install the FSRCNNX shader")
    parser.add_argument("--vsr", action="store_true", help="install and convert RealBasicVSR")
    parser.add_argument("--all", action="store_true", help="install FSRCNNX and RealBasicVSR")
    opts = parser.parse_args()
    if not any(vars(opts).values()):
        parser.print_help()
        return
    if opts.gl or opts.all:
        fetch(*GL)
    if opts.vsr or opts.all:
        install_vsr()


if __name__ == "__main__":
    main()
