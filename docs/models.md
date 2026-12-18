# Optional model downloads

Film Lab can run the fast FFmpeg mode without downloading model files. Run the following commands from the repository root using the same Python 3.12 environment as the service. Restart the service after adding models. With uv, use `uv pip install --python .venv/bin/python` in place of `.venv/bin/python -m pip install` if the virtual environment does not include pip.

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/setup-models.py --gl
.venv/bin/python scripts/setup-models.py --faces
.venv/bin/python -m pip install -r requirements-vsr.txt
.venv/bin/python scripts/setup-models.py --vsr
```

Run only the steps you need. The download script accepts combined options. With both requirements files installed, `--all` installs all three groups, including **noncommercial CodeFormer**. Vulkan SRMD uses a separate [NCNN setup](../ncnn/README.md).

| Option | Source and scope | Local files |
| --- | --- | --- |
| `--gl` | [igv FSRCNNX release 1.1](https://github.com/igv/FSRCNN-TensorFlow/releases/tag/1.1), 16-channel luma shader. The shader header specifies [LGPL-3.0-or-later](../glai/LICENSE). | `glai/fsrcnnx16.glsl`, about 241 KiB |
| `--faces` | [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet), MIT. [CodeFormer](https://github.com/sczhou/CodeFormer) ONNX from [FaceFusion models 3.0.0](https://github.com/facefusion/facefusion-assets/releases/tag/models-3.0.0). The [S-Lab license](https://github.com/sczhou/CodeFormer/blob/b33cc7d639d6545bfcccc7e0bc6ae51f24e79c2b/LICENSE) restricts use to noncommercial purposes. See the upstream terms for other uses. | `models/face_detection_yunet_2023mar.onnx`, `models/codeformer.onnx` and their license files, about 360 MiB |
| `--vsr` | [OpenMMLab RealBasicVSR REDS checkpoint](https://github.com/open-mmlab/mmagic/tree/0a560bba9b79ebe78574e1d4cbbdd0e798e63568/configs/real_basicvsr). [Network adaptation](../vsr_vendor/README.md) under [Apache-2.0](../vsr_vendor/LICENSE). Check upstream conditions for the model and training data. | `models/realbasicvsr_ema.pt`, about 25 MiB after a temporary 142 MiB download |

The installer downloads into temporary directories, verifies SHA-256 and replaces each destination only after validation. A second run verifies existing files and skips valid ones. The exact URLs and digests are in [setup-models.py](../scripts/setup-models.py) and [convert.py](../vsr_vendor/convert.py). These files belong in the application tree, separate from uploaded videos. Once installed, inference runs locally.

The RealBasicVSR checkpoint predates the PyTorch ZIP format. The converter checks the full pinned SHA-256 before loading that legacy pickle-based file. It exports the EMA generator and checks the resulting archive against the expected bytes for the pinned CPU build of PyTorch. Inference loads this archive with `weights_only=True`. Only use the pinned upstream checkpoint. If a checksum fails, check the upstream release and Python environment before retrying.

To confirm the multiframe installation, run `.venv/bin/python -m vsr_vendor.selftest`. To check OpenGL inference on a supported setup, run `.venv/bin/python -m glai.benchmark`.
