"""Run python -m glai.benchmark [optional test photograph]."""

import sys
from time import perf_counter

import cv2
import numpy as np

import glai


def main():
    cv2.setNumThreads(2)
    print("Renderer:", glai.renderer(), flush=True)
    random = np.random.default_rng(14)
    x = random.integers(0, 256, (360, 640, 3), dtype=np.uint8)
    if len(sys.argv) > 1:
        test = cv2.imread(sys.argv[1])
        if test is None:
            raise SystemExit("Cannot decode test image")
        if min(test.shape[:2]) < 512:
            raise SystemExit("Test image must be at least 512x512")
        for scale in (2, 3, 4):
            dim = 512 // scale
            truth = test[: dim * scale, : dim * scale]
            out = truth.shape[1::-1]
            image = cv2.resize(truth, (dim, dim), interpolation=cv2.INTER_AREA)
            result = glai.restore([image], out)[0]
            base = cv2.resize(image, out, interpolation=cv2.INTER_LANCZOS4)
            print(
                f"{scale}x PSNR dB. Lanczos {cv2.PSNR(truth, base):.2f}. FSRCNNX {cv2.PSNR(truth, result):.2f}."
            )
        x = cv2.resize(test, (640, 360))
    for out in [(1280, 720), (1920, 1080)]:
        ref = glai.restore([x], out)[0]
        assert ref.shape == (out[1], out[0], 3) and ref.dtype == np.uint8
        assert (
            np.mean(cv2.absdiff(ref, cv2.resize(x, out, interpolation=cv2.INTER_CUBIC)))
            > 0.2
        )
        t = perf_counter()
        for k in range(60):
            result = glai.restore([np.roll(x, k, axis=1)], out)[0]
        assert not np.array_equal(result, ref)
        print("fps", out, round(60 / (perf_counter() - t), 2), flush=True)


if __name__ == "__main__":
    main()
