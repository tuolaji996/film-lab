# Optional model downloads

Fast mode runs FFmpeg without model files. Model inference and video processing stay on the machine running Film Lab.

## Portrait models

In v1.1.0, turn on **Enhance faces** in the web interface before starting a job. This option is for **noncommercial use only**. The first portrait job downloads YuNet, CodeFormer and their licences over HTTPS unless a verified local copy is available. The public GPU image omits the portrait weights. The launcher accepts the old `--faces` option for compatibility and ignores it.

The [Ruby downloader](../face_models.rb) checks each file’s size and SHA-256 digest before installation. Allow about 360 MiB for the files in addition to the 2 GiB disk reserve and space for your video. It looks for a complete verified set in this order.

1. The data directory’s `models/` subdirectory (`$FILM_DATA/models`), normally `./film-data/models` in a native installation or `/data/models` in Docker.
2. The directory specified by `FILM_MODEL_ROOT`, if set.
3. The application’s `models/` directory, normally `/app/models` in Docker.

If no directory contains all four files, Film Lab downloads the missing or invalid files into the data directory’s model cache. Keep this directory across launches. If the download fails, check outgoing HTTPS access, free disk space and write permissions on the data directory.

For offline use, copy all four files from a verified cache into one of the locations above. Use regular files and directories without symlinks. See [read-only Docker mounts](docker.md#optional-portrait-enhancement) and [CodeFormer CPU settings](face-cpu.md).

- `face-yunet-LICENSE`
- `codeformer-LICENSE`
- `face_detection_yunet_2023mar.onnx`
- `codeformer.onnx`

## Upscaling models

The [prebuilt GPU image](docker.md#prebuilt-gpu-image) includes FSRCNNX and experimental SRMD. For a native installation, run `./deploy.sh --gl` for FSRCNNX or `./deploy.sh --vulkan` for both engines on a supported Hyper-V setup. Vulkan SRMD uses the [NCNN setup](../ncnn/README.md). The `--vsr` launcher option installs CPU PyTorch and RealBasicVSR. The [Ruby launcher](../deploy.rb) prepares these models for the Python 3.12 worker.

## Sources and licences

| Option | Source and scope | Local files |
| --- | --- | --- |
| `--gl` | [igv FSRCNNX release 1.1](https://github.com/igv/FSRCNN-TensorFlow/releases/tag/1.1), 16-channel luma shader. The shader header specifies [LGPL-3.0-or-later](../glai/LICENSE). | `glai/fsrcnnx16.glsl`, about 241 KiB |
| **Enhance faces** | [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet), MIT. [CodeFormer](https://github.com/sczhou/CodeFormer) ONNX from [FaceFusion models 3.0.0](https://github.com/facefusion/facefusion-assets/releases/tag/models-3.0.0). The [S-Lab license](https://github.com/sczhou/CodeFormer/blob/b33cc7d639d6545bfcccc7e0bc6ae51f24e79c2b/LICENSE) restricts use to noncommercial purposes. See the upstream terms for other uses. | `models/face_detection_yunet_2023mar.onnx`, `models/codeformer.onnx` and their license files, about 360 MiB |
| `--vsr` | [OpenMMLab RealBasicVSR REDS checkpoint](https://github.com/open-mmlab/mmagic/tree/0a560bba9b79ebe78574e1d4cbbdd0e798e63568/configs/real_basicvsr). [Network adaptation](../vsr_vendor/README.md) under [Apache-2.0](../vsr_vendor/LICENSE). Check upstream conditions for the model and training data. | `models/realbasicvsr_ema.pt`, about 25 MiB after a temporary 142 MiB download |

For FSRCNNX and RealBasicVSR, the installer checks SHA-256 before replacing files. A second run skips valid files. The exact URLs and digests are in [setup-models.py](../scripts/setup-models.py) and [convert.py](../vsr_vendor/convert.py). The [Ruby downloader](../face_models.rb) lists the portrait model URLs and digests.

The RealBasicVSR checkpoint predates the PyTorch ZIP format. The converter checks the full pinned SHA-256 before loading that legacy pickle-based file. It exports the EMA generator and checks the resulting archive against the expected bytes for the pinned CPU build of PyTorch. Inference loads this archive with `weights_only=True`. Only use the pinned upstream checkpoint. If a checksum fails, check the upstream release and Python environment before retrying.

To confirm the multiframe installation, run `.venv/bin/python -m vsr_vendor.selftest`. To check OpenGL inference on a supported setup, run `.venv/bin/python -m glai.benchmark`.
