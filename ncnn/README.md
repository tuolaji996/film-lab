# SRMD on Radeon RX 6900 XT

Film Lab's Vulkan option passes BGR frames to a persistent local process over pipes. The process uses NCNN Vulkan for a general photographic SRMD network with denoising level 2. Upscaling is frame-wise with native 2×, 3× and 4× models. It is independent from the multiframe RealBasicVSR engine and the optional face enhancer. The requested output height determines the closest available model, followed by a size adjustment if needed.

Only this worker receives the path to the local, experimental Mesa DZN driver in ../gpu. DZN exposes Vulkan via Direct3D 12 on this Hyper-V guest. The worker checks for AMD vendor 0x1002 and an RX 6900 XT device name, rejects software renderers during normal operation and uses Vulkan input/output buffers. A 120-second watchdog protects device initialization and individual inference requests. Driver updates may change the results. Keep the original film and preview a sample before full restoration.

## Installation

Follow [GPU setup](../gpu/README.md). The single command `./gpu/setup.sh` at the repository root builds the local Dozen driver, downloads the checksummed NCNN SDK and SRMD release and compiles the worker. If the driver already exists, `./ncnn/build.sh` refreshes the SDK and models and rebuilds just the worker. Only source and license files ship in this repository.

## Local verification

With Mesa software Vulkan available at `/usr/share/vulkan/icd.d/lvp_icd.json`, run `../.venv/bin/python verify.py` from this directory. The check compares a tiny synthetic image with the upstream SRMD executable running on Mesa software Vulkan. It then warms up the physical GPU worker and tests moving 640×360 frames through each model. The printed throughput excludes encoding, decoding and CodeFormer.

The Python entry point is `ncnn.gpu_superres.restore(frames, (width, height))`. Use it serially from one render process. Worker logs include the selected physical adapter.

## Dependencies and provenance

- [NCNN 20261020 Ubuntu 26.04 shared SDK](https://github.com/Tencent/ncnn/releases/download/20261020/ncnn-20261020-ubuntu-2604-shared.zip) from Tencent, checked against GitHub release SHA-256 `a774d2f4f75598f4849600c0a1e15f9e59b0460ce79cae905a90cabef7448c9e`. License in LICENSE-ncnn.txt.
- [SRMD 20220728 Ubuntu release](https://github.com/nihui/srmd-ncnn-vulkan/releases/download/20220728/srmd-ncnn-vulkan-20220728-ubuntu.zip) from nihui, recorded download SHA-256 `0020a65e2b4e183ce469c11734656035203cc6597bf42a1277abf0fbef610a6c`. The downloaded release contains model parameters, a software reference binary and the MIT license. See LICENSE-srmd.txt. Degradation constants in srmd.cpp are adapted from the project's preprocessing shader. See the [original SRMD research](https://github.com/cszn/SRMD).
