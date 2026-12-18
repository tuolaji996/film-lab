"""Local portrait restoration for the sequential Film Lab worker.

CodeFormer (Zhou et al., NeurIPS 2022), noncommercial S-Lab License 1.0.
https://github.com/sczhou/CodeFormer
ONNX: https://github.com/facefusion/facefusion-assets/releases/download/models-3.0.0/codeformer.onnx
SHA256: 21710e7ab61c82683576c428e9c1b6fe1ed419586b7b39e394c3449c294b550f
YuNet (Shiqi Yu), MIT. See models/codeformer-LICENSE and models/face-yunet-LICENSE.
https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet
SHA256: 8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4
"""
from functools import lru_cache
from pathlib import Path
from threading import local
import os
import sys

import cv2
import numpy as np

_MODELS = Path(os.environ.get("FILM_FACE_MODEL_ROOT") or os.environ.get("FILM_MODEL_ROOT", Path(__file__).resolve().parent / "models"))
_THREAD = local()
# FFHQ five-point template, eye centres, nose and mouth corners.
_REFERENCE = np.float32([[192.98, 239.95], [318.90, 240.19], [256.63, 314.02],
                         [201.26, 371.41], [313.09, 371.15]])
_Y, _X = np.ogrid[:512, :512]
_RADIUS = ((_X - 256) / 175) ** 2 + ((_Y - 275) / 218) ** 2
_MASK = np.clip((1 - _RADIUS) / 0.52, 0, 1).astype(np.float32)
_MASK = _MASK ** 2 * (3 - 2 * _MASK) * 0.66


def _cpu_quotas(root=Path('/sys/fs/cgroup'), membership=Path('/proc/self/cgroup')):
    """Read visible Linux CPU limits, including parent slices and Docker's cgroup root."""
    try:
        groups = membership.read_text().splitlines()
    except OSError:
        groups = []
    # A container may mount only its own cgroup. Always check the mount root.
    paths = {root}
    for line in groups:
        parts = line.split(':', 2)
        if len(parts) != 3:
            continue
        _, controllers, path = parts
        if controllers and 'cpu' not in controllers.split(','):
            continue
        relative = Path(path.lstrip('/'))
        if '..' in relative.parts:
            continue
        mounts = [root] if not controllers else [root/'cpu', root/'cpu,cpuacct', root/'cpuacct,cpu']
        for mount in mounts:
            if not mount.is_dir():
                continue
            current = mount / relative
            paths.add(current)
            while current != mount:
                current = current.parent
                paths.add(current)
    for path in paths:
        try:
            if (path/'cpu.max').is_file():  # cgroup v2
                quota, period = map(int, (path/'cpu.max').read_text().split())
            else:  # cgroup v1
                quota = int((path/'cpu.cfs_quota_us').read_text())
                period = int((path/'cpu.cfs_period_us').read_text())
            if quota > 0 and period > 0:
                yield max(1, quota // period)
        except (OSError, ValueError):  # Unlimited, missing or unreadable
            continue


def face_threads():
    """Cap one shared ONNX inference pool by CPU affinity, quota and user preference."""
    try:
        cpus = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cpus = os.cpu_count() or 1
    requested = int(os.environ.get('FILM_FACE_THREADS', '0'))
    if requested < 0:
        raise ValueError('FILM_FACE_THREADS must be 0 (auto) or a positive integer')
    return max(1, min(cpus, requested or 8, *_cpu_quotas()))


@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = face_threads()
    print(f"CodeFormer CPU: {opts.intra_op_num_threads} intra-op thread(s)", file=sys.stderr, flush=True)
    opts.inter_op_num_threads = 1
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(_MODELS / "codeformer.onnx"), opts,
                                providers=["CPUExecutionProvider"])


def _landmarks(frame):
    height, width = frame.shape[:2]
    factor = min(1.0, 960 / max(width, height))
    if factor != 1:
        frame = cv2.resize(frame, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    size = frame.shape[1], frame.shape[0]
    if not hasattr(_THREAD, "yunet"):
        model = str(_MODELS / "face_detection_yunet_2023mar.onnx")
        _THREAD.yunet = cv2.FaceDetectorYN.create(model, "", size, 0.81, 0.3, 500)
    _THREAD.yunet.setInputSize(size)
    _, rows = _THREAD.yunet.detect(frame)
    if rows is None:
        return
    for face in sorted(rows, key=lambda r: r[2] * r[3], reverse=True):
        if min(face[2:4]) < 28:
            continue
        points = face[4:14].reshape(5, 2) / factor
        if np.linalg.norm(points[0] - points[1]) >= 11:
            yield points


@lru_cache(maxsize=3)
def _restore(pixels):
    # Reuse exact repeats (held frames) only within the current worker process.
    crop = np.frombuffer(pixels, dtype=np.uint8).reshape(512, 512, 3)
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    x = rgb.astype(np.float32) / 127.5 - 1
    tensors = {"input": x.transpose(2, 0, 1)[None], "weight": np.array(0.82, dtype=np.float64)}
    prediction = _session().run(["output"], tensors)[0][0].transpose(1, 2, 0)
    rgb = np.clip((prediction + 1) * 127.5 + 0.5, 0, 255).astype(np.uint8)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)


def enhance(source, output):
    """Return a BGR result and count. Apply luminance only to preserve tint and monochrome."""
    height, width = output.shape[:2]
    result, count = output, 0
    for points in _landmarks(source):
        align, _ = cv2.estimateAffinePartial2D(points, _REFERENCE, method=cv2.LMEDS)
        if align is None:
            continue
        projected = points @ align[:, :2].T + align[:, 2]
        if np.mean(np.linalg.norm(projected - _REFERENCE, axis=1)) > 24:
            continue
        crop = cv2.warpAffine(source, align, (512, 512), flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_REFLECT_101)
        restored = _restore(crop.tobytes())
        back = cv2.invertAffineTransform(align)
        back[0] *= width / source.shape[1]
        back[1] *= height / source.shape[0]
        corners = np.float32([[0, 0], [0, 512], [512, 0], [512, 512]])
        bounds = corners @ back[:, :2].T + back[:, 2]
        x0, y0 = np.maximum(np.floor(bounds.min(axis=0)).astype(int), 0)
        x1, y1 = np.minimum(np.ceil(bounds.max(axis=0)).astype(int), (width, height))
        if x1 <= x0 or y1 <= y0:
            continue
        back[:, 2] -= (x0, y0)
        size = (int(x1 - x0), int(y1 - y0))
        alpha = cv2.warpAffine(_MASK, back, size)
        restored = cv2.warpAffine(restored, back, size)
        if count == 0:
            result = output.copy()
        roi = result[y0:y1, x0:x1]
        delta = restored - cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        # Retain the film's broad illumination and limit contrast changes.
        delta -= 0.85 * cv2.GaussianBlur(delta, (0, 0), min(18, min(size) / 22))
        change = np.clip(delta, -52, 52) * alpha
        roi[:] = np.clip(roi + np.rint(change)[:, :, None], 0, 255).astype(np.uint8)
        count += 1
        if count == 3:
            break
    return result, count
