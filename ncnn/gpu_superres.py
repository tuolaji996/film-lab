"""SRMD, persistent Vulkan worker restricted to the RX 6900 XT."""
import atexit
import os
from pathlib import Path
import subprocess

import cv2
import numpy as np

_ROOT = Path(os.environ.get("FILM_GPU_ROOT", Path(__file__).resolve().parents[1])).resolve() / "ncnn"
_ICD = _ROOT.parent / 'gpu/dzn/share/vulkan/icd.d/dzn_icd.json'
_proc = None
_shape = None


def close():
    global _proc, _shape
    if _proc is not None:
        if _proc.poll() is None:
            _proc.stdin.close()
            try:
                _proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                _proc.kill()
                _proc.wait()
        _proc.stdout.close()
        _proc = _shape = None


atexit.register(close)


def restore(frames, size):
    """Return BGR uint8 frames. Call serially from one job process."""
    global _proc, _shape
    if not frames:
        return []
    h, w, channels = frames[0].shape
    if channels != 3 or max(h, w) > 1024:
        raise ValueError('Expected BGR up to 1024×1024')
    scale = min(4, max(2, round(size[1] / h)))
    shape = w, h, scale
    if _shape != shape:
        close()
        if not _ICD.is_file():
            raise RuntimeError('DZN manifest missing')
        env = dict(os.environ, VK_DRIVER_FILES=str(_ICD), VK_ICD_FILENAMES=str(_ICD))
        _proc = subprocess.Popen([str(_ROOT / 'srmd'), *map(str,shape)], cwd=_ROOT, env=env,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        _shape = shape
    results = []
    for frame in frames:
        if frame.shape != (h,w,3) or frame.dtype != np.uint8:
            raise ValueError('Inconsistent frame format')
        _proc.stdin.write(np.ascontiguousarray(frame))
        _proc.stdin.flush()
        count = h*w*3*scale*scale
        data = _proc.stdout.read(count)
        if len(data) != count:
            raise RuntimeError('SRMD Vulkan worker failed, status '+str(_proc.poll()))
        out = np.frombuffer(data, np.uint8).reshape(h*scale, w*scale, 3)
        if out.shape[1::-1] != size:
            interpolation = cv2.INTER_AREA if out.shape[0] > size[1] else cv2.INTER_CUBIC
            out = cv2.resize(out, size, interpolation=interpolation)
        results.append(out)
    return results
