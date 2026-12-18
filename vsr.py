"""RealBasicVSR x4 with optional resampling to the requested delivery size."""
from functools import lru_cache
import os
from pathlib import Path

import cv2
import numpy as np
import torch

from vsr_vendor.network import RealBasicVSR


@lru_cache(maxsize=1)
def _model():
    torch.set_num_threads(max(1, min(os.cpu_count() or 1, int(os.environ.get("FILM_VSR_THREADS", 6)))))
    path = Path(os.environ.get("FILM_MODEL_ROOT", Path(__file__).resolve().with_name("models"))) / "realbasicvsr_ema.pt"
    model = RealBasicVSR()
    model.load_state_dict(torch.load(path, weights_only=True, map_location="cpu"), strict=True)
    return model.eval().to(memory_format=torch.channels_last)


@torch.inference_mode()
def restore(frames, size, first=0, last=None):
    """Restore BGR uint8 frames[first:last] using surrounding context at (width, height)."""
    if not len(frames):
        return []
    if last is None:
        last = len(frames)
    if not 0 <= first <= last <= len(frames):
        raise ValueError("invalid output window")
    if first == last:
        return []
    model = _model()
    rgb = np.ascontiguousarray(np.stack(frames)[..., ::-1])
    inputs = torch.from_numpy(rgb).permute(0, 3, 1, 2).float().div_(255.)
    output = []
    for result in model(inputs, first, last):
        bgr = result[0].mul_(255).round_().clamp_(0, 255).byte().permute(1, 2, 0).numpy()
        bgr = np.ascontiguousarray(bgr[..., ::-1])
        if bgr.shape[1::-1] != size:
            bgr = cv2.resize(bgr, size, interpolation=cv2.INTER_AREA)
        output.append(bgr)
    return output
