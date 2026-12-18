"""Detect the locally installed inference paths once per server process."""
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def probe(args):
    try:
        return subprocess.run(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=20, check=True, text=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ''


@lru_cache(maxsize=1)
def capabilities():
    weights = Path(os.environ.get('FILM_MODEL_ROOT', ROOT/'models'))
    gpu = Path(os.environ.get('FILM_GPU_ROOT', ROOT))
    modes = []
    name = ''
    if (gpu/'glai/fsrcnnx16.glsl').is_file():
        name = probe([sys.executable, '-c', 'import glai; print(glai.renderer())'])
        if name:
            modes.append('gl')
    if (gpu/'ncnn/srmd').is_file() and (gpu/'gpu/test-compute').is_file():
        info = probe([str(gpu/'gpu/test-compute')])
        if 'PASS' in info and '6900 XT' in info:
            modes.append('vk')
            name = name or 'RX 6900 XT'
    modes.append('fast')
    if (weights/'realbasicvsr_ema.pt').is_file() and find_spec('torch'):
        modes.append('vsr')
    faces = all((weights/f).is_file() for f in ('codeformer.onnx','face_detection_yunet_2023mar.onnx'))
    return dict(modes=modes, gpu='RX 6900 XT' if '6900 XT' in name else name,
                face_available=faces and find_spec('onnxruntime') is not None)
