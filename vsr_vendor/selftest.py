"""Run from the project root with .venv/bin/python -m vsr_vendor.selftest."""
import time

import cv2
import numpy as np
import torch

import vsr


@torch.inference_mode()
def main():
    torch.manual_seed(15)
    cv2.setNumThreads(1)
    net = vsr._model().basicvsr
    feat = torch.randn(1, 64, 150, 180).to(memory_format=torch.channels_last)
    baseline = torch.zeros(1, 3, 150, 180)
    banded = net.reconstruct(feat, baseline)
    torch.testing.assert_close(banded, net.upscale(feat), atol=5e-5, rtol=1e-4)
    print("PASS overlapping reconstruction vs untiled")

    clip = [cv2.putText(np.full((64, 96, 3), [60, 145, 165], dtype=np.uint8),
                       "T", (26+i, 35), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
            for i in range(3)]
    t = time.monotonic()
    center = vsr.restore(clip, (288, 192))[1]
    assert center.dtype == np.uint8 and center.shape == (192, 288, 3)
    assert center[..., 0].mean() < center[..., 2].mean()
    print(f"PASS 3x resize, BGR order, 3 frames in {time.monotonic()-t:.2f}s")

    selected = vsr.restore(clip, (288, 192), 1, 2)
    assert len(selected) == 1 and np.array_equal(selected[0], center)
    print("PASS context-only edges preserve center output")

    for index in (0, 2):
        modified = list(clip)
        modified[index] = np.roll(clip[index], 10, axis=0)
        delta = cv2.absdiff(center, vsr.restore(modified, (288, 192))[1])
        assert delta.max() > 1
        print(f"PASS neighbor {index} affects frame 1 (mean change {delta.mean():.2f})")


if __name__ == "__main__":
    main()
