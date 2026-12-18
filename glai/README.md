# Film Lab GPU super-resolution

The worker needs hardware OpenGL 4.3 compute. It tries two EGL devices and then the default standalone context. It rejects common software renderers. On a Hyper-V guest with `/dev/dxg`, it prefers Mesa D3D12. The tested configuration uses a Radeon RX 6900 XT via the [Hyper-V GPU-PV driver](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv). Native Linux EGL and GLX drivers may also work. Run the smoke test to verify a specific device. Refer to [GPU setup](../gpu/README.md) for Vulkan and shared asset paths.

After installing the Film Lab Python environment, run `.venv/bin/python scripts/setup-models.py --gl` to download and verify the shader. Restart the service after installation.

Each invocation of `glai.restore(frames,(width,height))` accepts BGR uint8 frames. The pretrained FSRCNNX model processes the luma at 2x. For 3x and 4x output, the model runs twice with the intermediate image retained in a GPU texture. An area filter resamples the final 4x result to 3x when requested. Chroma is interpolated separately. This is frame-by-frame neural super-resolution. Temporal noise reduction and optional CodeFormer face processing are separate stages of the application.

The script converts the original mpv pass and binding declarations to GLSL compute, keeps convolution activations in RGBA16F images and implements the original subpixel aggregation with integer coordinates. Inference runs locally after setup. A single worker should call this from a single thread.

## Weights and license

[FSRCNNX_x2_16-0-4-1.glsl](https://github.com/igv/FSRCNN-TensorFlow/releases/download/1.1/FSRCNNX_x2_16-0-4-1.glsl) by igv, release 1.1. The file is stored byte-for-byte as `fsrcnnx16.glsl` under LGPL-3.0-or-later. See `LICENSE` and `COPYING`. Its SHA-256 is `d5a24a271e5d9a3f7f7a053b150c460a44c25b3cf7f770857d57cc3a2e1c9965`. If locally modifying this shader, update the corresponding hash in `__init__.py` to match.

## Smoke test

Run from the Film Lab root with `.venv/bin/python -m glai.benchmark`. Pass a photograph of at least 512 by 512 pixels to also measure reconstruction PSNR after synthetic 2x, 3x and 4x degradation. The speed test warms the model and processes 60 shifted 640x360 images per size. It includes the BGR input and output copies and image processing. It excludes decoding, encoding, audio and person enhancement. Performance varies with host GPU contention and VM load. Synthetic scores do not predict individual film results.
