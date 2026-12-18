# Docker deployment

[Latest release](https://github.com/tuolaji996/film-lab/releases/latest)

Film Lab runs Nginx and its Python worker in a single unprivileged Linux x86-64 container. Compose v2 publishes Nginx only. The worker listens on a private Unix socket. The default Debian image uses FFmpeg on CPU. The optional Ubuntu GPU image requires working drivers on the Docker host.

## Prebuilt GPU image

Use Docker Engine on Linux amd64 with working GPU drivers. Run the setup block and **one** hardware command in the same Bash terminal. You can skip Git, Python, Compose and the local build. The `gpu` and `latest` tags track the current GPU release. Use `v1.0.0-gpu` to select version 1.0.0.

### 1. Pull and prepare storage

Run as a regular user with Docker access. Choose two separate private directories for uploads and restored movies. Keep these paths when replacing the container.

```bash
image=ghcr.io/tuolaji996/film-lab:gpu
docker pull "$image"
data="$HOME/film-lab-gpu/data"
exports="$HOME/film-lab-gpu/exports"
mkdir -p -m 700 "$data" "$exports"
args=(
  --name film-lab-gpu --detach --init --stop-timeout 30
  --user "$(id -u):$(id -g)" --cap-drop ALL --security-opt no-new-privileges
  --read-only --tmpfs /tmp:rw,nosuid,nodev,mode=1777
  --publish 127.0.0.1:7865:8080 --env FILM_PUBLIC_PORT=7865
  --mount "type=bind,src=$data,dst=/data"
  --mount "type=bind,src=$exports,dst=/exports"
)
```

If port 7865 is in use, change both occurrences of `7865` above and use the new port in the browser. Keep the internal port at 8080. For optional portrait enhancement, follow [the model setup below](#optional-portrait-enhancement) before starting the container.

### 2. Choose your GPU

**Native AMD or Intel** requires hardware OpenGL 4.3. Adjust the node if your GPU uses a different number under `/dev/dri`.

```bash
node=/dev/dri/renderD128
docker run "${args[@]}" --device "$node:$node:rw" --group-add "$(stat -c %g "$node")" \
  -e EGL_PLATFORM=surfaceless -e FILM_RENDER_NODE="$node" "$image"
```

**NVIDIA** requires the NVIDIA driver and NVIDIA Container Toolkit configured for Docker.

```bash
docker run "${args[@]}" --gpus 1 -e NVIDIA_DRIVER_CAPABILITIES=graphics,utility,compute \
  -e EGL_PLATFORM=surfaceless "$image"
```

**Hyper-V Radeon RX 6900 XT** requires the [AMD GPU-PV driver](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv) in the guest. This command checks both OpenGL and experimental Vulkan inference. For OpenGL alone, change `FILM_REQUIRE_GPU=both` to `FILM_REQUIRE_GPU=gl`.

```bash
docker run "${args[@]}" --device /dev/dxg:/dev/dxg:rw \
  --mount type=bind,src=/usr/lib/wsl/lib,dst=/usr/lib/wsl/lib,readonly \
  --mount type=bind,src=/usr/lib/wsl/drivers,dst=/usr/lib/wsl/drivers,readonly \
  -e GALLIUM_DRIVER=d3d12 -e MESA_D3D12_DEFAULT_ADAPTER_NAME=Radeon \
  -e FILM_REQUIRE_GPU=both "$image"
```

### 3. Check startup

Run `docker logs --tail 80 film-lab-gpu`. Look for `gl inference verified` and, in dual-engine mode, `vk inference verified`. Open [http://127.0.0.1:7865/](http://127.0.0.1:7865/). If a required engine fails its test, the server exits.

Stop and resume with `docker stop film-lab-gpu` and `docker start film-lab-gpu`. To update, finish active jobs, stop the container, run `docker rm film-lab-gpu`, then repeat steps 1 and 2. The two host directories persist. Deleting a job in the web interface also deletes its managed export.

### Optional portrait enhancement

The prebuilt image omits the CodeFormer and YuNet weights. For **noncommercial use only**, review the [model licences](models.md). From a Film Lab source checkout with Python 3.12, run the following after step 1, before step 2. The installer checks the model hashes. If you already have the verified files, skip the installer and set `models` to their absolute directory.

```bash
python3.12 scripts/setup-models.py --faces
models="$PWD/models"
args+=(--mount "type=bind,src=$models,dst=/app/models,readonly" -e FILM_FACE_THREADS=0)
```

The directory must contain `codeformer.onnx` and `face_detection_yunet_2023mar.onnx`. The default selects up to eight CPU threads within visible CPU limits. To bundle optional models in a personal build, use the launcher below.

## One-command launcher

Run one of the following commands from the project directory with Python 3, Docker Engine and the Compose v2 plugin installed. LAN login generation also uses OpenSSL on the host. Replace the sample address with your private IPv4 address.

```bash
./deploy.sh --docker
./deploy.sh --docker --lan 192.168.1.50 --output "$HOME/Videos/Film Lab"
```

The launcher creates directories, selects a free port, builds the container, waits for its health check and prints the URL. In LAN mode it also prints where to find the generated login. Keep that file private and read the LAN precautions below. Add `--port 8765` to keep a fixed URL. Use `--faces` or `--vsr` to enable the optional models after reviewing their licences. Use `docker compose down` in the project directory to stop the container.

## GPU deployment

**Validation status for v1.0.0.** GitHub Actions [built and ran the GPU image](https://github.com/tuolaji996/film-lab/actions/runs/50259052302) on a CPU-only runner. In a separate test the exported image filesystem ran under Bubblewrap on a Hyper-V Ubuntu guest, with only the GPU device and read-only driver directories listed below. Both FSRCNNX and SRMD used a Radeon RX 6900 XT to restore 12 frames from 640×360 to 1920×1080 through Nginx. The tests also checked audio, HTTP range preview, download and deletion. Docker Engine with physical GPU access and other GPU models still need separate hardware validation.

Choose one command. To request automatic detection, run `./deploy.sh --docker --gpu` (equivalent to `--gpu auto`). Detection checks `/dev/dxg` first, then NVIDIA, then DRI. GPU startup runs inference with the required models and stops on failure. Run `./deploy.sh --docker` to choose CPU mode explicitly.

| Command | Hardware and requirements |
| --- | --- |
| `./deploy.sh --docker --gpu hyperv` | Ubuntu Hyper-V guest with Radeon RX 6900 XT GPU-PV. Requires both FSRCNNX OpenGL and SRMD Vulkan. Equivalent to `./deploy.sh --docker --vulkan`. |
| `./deploy.sh --docker --gl` | OpenGL 4.3 and FSRCNNX only, including Hyper-V guests without Vulkan support. |
| `./deploy.sh --docker --gpu dri` | Native Linux with AMD or Intel graphics. Exposes the first available render node, typically `/dev/dri/renderD128`. Set `FILM_RENDER_NODE` to select another node. The launcher supplies its group ID. |
| `./deploy.sh --docker --gpu nvidia` | Native Linux with NVIDIA drivers and NVIDIA Container Toolkit configured for Docker. Requests one GPU for hardware OpenGL. |

For Hyper-V, first install the [AMD GPU-PV driver](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv) and confirm D3D12 works in the guest. The [Hyper-V overlay](../compose.hyperv.yaml) passes only `/dev/dxg` as a GPU device and mounts `/usr/lib/wsl/lib` and `/usr/lib/wsl/drivers` read-only. See the [DRI](../compose.dri.yaml) and [NVIDIA](../compose.nvidia.yaml) overlays for the other host configurations.

For an existing Hyper-V guest with the driver installed, start both GPU engines and optionally enable CPU portrait restoration for personal, noncommercial use:

```bash
./deploy.sh --docker --gpu hyperv --faces --face-threads 6
docker compose logs --tail 80 film-lab
```

Look for both `gl inference verified` and `vk inference verified` with the correct adapter. To test actual output, install FFmpeg on the client, use the URL printed by the launcher and run `python3 tests/smoke.py URL --mode gl` and `python3 tests/smoke.py URL --mode vk`. For LAN mode add `--login /path/to/login.txt` and use only your own trusted server. The test uploads and removes its own synthetic clip.

The GPU image builds Linux userspace libraries from the checked-in recipe. Drivers from the Windows host stay on the guest. The Hyper-V profile needs neither a desktop session nor a DRM render node. Its optional Fast mode uses CPU filters. The native [NVIDIA reservation](https://docs.docker.com/compose/how-tos/gpu-support/) uses [graphics driver capabilities](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html) for OpenGL. No profile accelerates CodeFormer or RealBasicVSR on the GPU.

## Direct Compose setup

Run these commands as a regular user with access to Docker Engine and the Compose v2 plugin. Start in the repository root. For custom storage, replace the two absolute paths before creating the directories. Choose separate private directories outside the checkout. Keep the same environment for subsequent Compose commands.

```bash
export FILM_UID="$(id -u)" FILM_GID="$(id -g)"
export FILM_DATA="$HOME/film-lab-state"
export FILM_EXPORT="$HOME/Videos/Film Lab"
mkdir -p -m 700 "$FILM_DATA" "$FILM_EXPORT"
docker compose up --build --detach --wait
echo "http://$(docker compose port film-lab 8080)/"
```

By default Docker chooses a free port on 127.0.0.1. Run the last command again if a container restart or recreation changes the port. For a fixed port, export `FILM_PORT=8765` before starting the service.

The data directory stores uploads, the queue, checkpoints and any local credentials. Finished MP4s go in the export directory, optionally inside a subfolder selected in the UI. Deleting a job also removes its managed export. Copy important exports elsewhere before deleting jobs. Stopping Compose preserves both bind mounts.

## Trusted LAN

Use HTTP on a trusted private network only. Basic authentication does not encrypt credentials or videos. Keep the service off the public internet. All authenticated users share one queue, including download and deletion access.

Use a private IPv4 address already assigned to the Docker host. Replace the example address and port as needed. The command prompts for a password and writes its hash outside the repository. Repeating it replaces the existing login. On Debian or Ubuntu the `htpasswd` command comes from `apache2-utils`.

```bash
export FILM_HOST=192.168.1.50 FILM_LAN=1 FILM_PORT=8765
(umask 077 && htpasswd -cB "$FILM_DATA/.film-users" film)
docker compose up --build --detach --wait
echo "http://$(docker compose port film-lab 8080)/"
```

The application refuses a non-loopback host without LAN mode and requires a nonempty password file for LAN mode. Keep your firewall restricted to trusted clients. To switch back to local access, run `unset FILM_HOST FILM_LAN FILM_PORT` and then `docker compose up --detach --wait`.

## Optional CPU models

For personal use, run `./deploy.sh --docker --faces --face-threads 6` to request up to six CPU threads for CodeFormer. The default `0` chooses up to eight automatically. Both settings respect CPU affinity and cgroup quotas. This limit affects only CodeFormer inference, including when GPU upscaling is active. With direct Compose use `FILM_FACE_THREADS`. See [CPU limits and benchmarks](face-cpu.md).

Review the [model sources and licences](models.md) before enabling extras. CodeFormer is restricted to noncommercial use. A build with optional models downloads and verifies their weights inside the image. Do not distribute that image without permission. Local weights and private job files are excluded from the build context.

```bash
export FILM_FACES=1
export FILM_VSR=1
docker compose up --build --detach --wait
```

Set either switch to 0 to omit that model. CPU inference can take several seconds per frame. Try a five-second clip first.

## Troubleshooting

```bash
docker compose config --quiet
docker compose ps
docker compose logs --tail 80 film-lab
docker compose down
```

If writes fail, check that the host directories exist and that the configured numeric UID and GID can write to both. On a rootless Docker Engine the container user may be mapped to different host IDs. Do not run the worker as root. Keep data and exports on persistent disks with enough space for the input, segment files, merged output and a safety reserve.
