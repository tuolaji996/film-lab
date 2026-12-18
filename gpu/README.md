# Optional Vulkan compute on Hyper-V

The validated configuration is a Windows 11 host with a Radeon RX 6900 XT (16 GB) and an Ubuntu 26.04 x86-64 Hyper-V guest. The [companion GPU-PV driver and setup guide](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv) must first make the GPU available inside the guest. Check that `/dev/dxg` is accessible and D3D12 and DXCore work. A guest showing only Microsoft Basic Render Driver in PCI listings may still have working GPU-PV.

[FSRCNNX](../glai/README.md) uses OpenGL through Mesa D3D12 and can run without the optional Vulkan build. [SRMD](../ncnn/README.md) uses a local NCNN executable and Mesa Dozen. The SRMD worker checks the AMD vendor and RX 6900 XT model. For containers use the [Docker GPU profiles and validation notes](../docs/docker.md). Other GPU models, WSL and PCI passthrough are unverified. This setup does not install ROCm or accelerate RealBasicVSR or CodeFormer.

## Build the optional SRMD runtime

Run on the guest itself, after setting up Film Lab. Use the final checkout location because Mesa writes an absolute path into its local Vulkan manifest. Requirements on Ubuntu 26.04 include GCC/G++, `curl`, `unzip`, `tar`, `xz`, `python3`, `uv`, current APT indexes with Universe enabled, a Vulkan loader and working GPU-PV. Use a temporary directory with room for a Mesa build and permission to execute local build tools.

```sh
./gpu/setup.sh
./gpu/with-vulkan vulkaninfo --summary
./gpu/test-compute
.venv/bin/python ncnn/verify.py
```

The setup script downloads [Mesa 26.0.8](https://archive.mesa3d.org/mesa-26.0.8.tar.xz) and checks the [upstream SHA-256](https://docs.mesa3d.org/relnotes/26.0.8.html). It fetches build dependencies using APT and uv into a temporary directory, compiles a private Dozen Vulkan driver, runs the GPU probe and invokes `ncnn/build.sh`. It needs no root access and leaves system GPU drivers unchanged. Set `JOBS=2` to limit build parallelism. Restart Film Lab after setup so it can detect the new mode.

The probe rejects software devices and checks 256 GPU-computed integers. On the test guest, the reported adapter was `Microsoft Direct3D12 (AMD Radeon RX 6900 XT)`, vendor/device `1002:73bf`, Vulkan 1.2.335. The probe printed `PASS: 256/256 compute values match, last = 65032`. The additional SRMD test requires the Mesa software Vulkan ICD for its independent reference output. During actual restoration only the SRMD worker receives the Dozen manifest path.

Dozen is experimental and reports a conformance warning. This build has no X11 or Wayland presentation support. Avoid setting its Vulkan manifest globally. If the probe fails, check the GPU-PV driver and preview a clip using FSRCNNX or CPU processing.

## Reuse an existing installation

Set `FILM_GPU_ROOT` to the absolute path of a trusted Film Lab installation in the environment of the running service. It should contain `gpu/dzn/share/vulkan/icd.d/dzn_icd.json`, `ncnn/srmd` and its libraries and model directory for SRMD, and `glai/fsrcnnx16.glsl` for FSRCNNX. The default is the current checkout. Build and download commands always install into the checkout where you run them. Rebuild Dozen if you move that checkout.
