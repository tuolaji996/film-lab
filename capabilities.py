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
    return dict(modes=modes, gpu='RX 6900 XT' if '6900 XT' in name else name,
                face_available=find_spec('onnxruntime') is not None)


def verify_acceleration():
    """Make explicit GPU requests a startup requirement before accepting any job."""
    requested = os.environ.get('FILM_REQUIRE_GPU','')
    if not requested:
        return
    expected = {'gl': ('gl',), 'vk': ('vk',), 'both': ('gl','vk')}.get(requested)
    if not expected:
        raise RuntimeError('Invalid FILM_REQUIRE_GPU: choose gl, vk or both')
    info = capabilities()
    for mode in expected:
        if mode not in info['modes']:
            raise RuntimeError(f'Required {mode} device not available. Check driver mounts, '
                               'graphics support and device permissions. See docs/docker.md.')
        # Test the actual model and read back its output, not just the adapter name.
        subprocess.run([sys.executable, str(ROOT/'capabilities.py'), mode],
                       cwd=ROOT, timeout=90, check=True)
        print(f"Film Lab: {mode} inference verified on {info['gpu']}", file=sys.stderr, flush=True)


def test_frame(mode):
    import numpy as np
    if mode == 'gl':
        from glai import restore
    elif mode == 'vk':
        from ncnn.gpu_superres import restore
    else:
        raise ValueError('Unknown GPU model')
    sample = np.random.default_rng(22).integers(0, 256, size=(48,80,3), dtype=np.uint8)
    result, = restore([sample], (240,144))
    if result.shape != (144,240,3) or result.dtype != np.uint8 or result.std() < 4:
        raise RuntimeError(f'{mode} produced invalid output')


if __name__ == '__main__':
    if sys.argv[1] == '--json':
        import json
        verify_acceleration()
        print(json.dumps(capabilities()))
    else:
        test_frame(sys.argv[1])
