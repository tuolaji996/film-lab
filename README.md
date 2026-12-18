# Film Lab · 映修

**English** · [Français](README.fr.md) · [繁體中文](README.zh-TW.md) · [Latest release](https://github.com/tuolaji996/film-lab/releases/latest)

Restore old movies in your browser, on your own Linux machine. Upload a clip, preview five seconds, then reuse the same upload to process the full film. A 640×360 video becomes 1920×1080 by default. A 4:3 film stays 4:3 at 1440×1080.

![Film Lab with a completed five-second 360p to 1080p GPU restoration and preview, download, reuse and delete controls](docs/images/demo-en.png)

*A five-second test clip processed on a Radeon RX 6900 XT with FSRCNNX. The queue shows the 1080p result.*

## GPU image for Linux amd64

```bash
docker pull ghcr.io/tuolaji996/film-lab:gpu
```

Use the [Docker guide](docs/docker.md#prebuilt-gpu-image) for the run command for AMD, Intel, NVIDIA or Hyper-V GPU-PV. The image includes Ruby and Python. You only need Docker Engine and a working GPU driver on the host. [Face enhancement](docs/docker.md#optional-portrait-enhancement) downloads its models on first use.

## Quick start

For a native Linux x86-64 installation, start with Git, Ruby 3.1 or later, Puma, Rack and Nginx. On Ubuntu, the launcher can download missing packages with APT and unpack them locally. It uses `uv` to prepare the Python 3.12 video worker. If you need to bootstrap `uv`, install Python 3 with `venv` and pip. The first setup needs internet access. Video processing runs locally.

```bash
git clone https://github.com/tuolaji996/film-lab.git
cd film-lab
./deploy.sh
```

Open the URL printed in the terminal. **The default is local access on a randomly selected port.** Keep the terminal open while processing. Press Ctrl+C to stop. The default installation uses FFmpeg for denoising, sharpening and scaling, with no model downloads.

To build and run in the background, use `./deploy.sh --docker` as a regular user with Docker access. The [launcher](deploy.rb) needs Ruby 3.1 or later, Docker Engine and Compose v2. The container supplies the web and video dependencies. Stop with `docker compose down` from the same directory. See [Docker settings](docs/docker.md).

## Restore a film

1. Choose an MP4, MOV, MKV or AVI. Keep **Auto restore**, **1080p** and **Test 5 s**, then choose **Start restoration**.
2. Preview the result in the queue. For noncommercial projects, try **Enhance faces** on a close-up. Compare the eyes and mouth in motion. Generated details can change a person’s appearance.
3. Choose **Reuse source**, then **Full video** and start again. Download the finished MP4. **Delete** stops the job and removes its server files, including the managed export. Originals on your device and downloaded copies are preserved.

**Advanced settings** let you pick an installed engine, 720p or 4× output, a 60-second test, a start time and an export subfolder. Automatic selection prefers FSRCNNX, then SRMD, then FFmpeg. Select RealBasicVSR manually for multi-frame processing.

### Enhance faces on first use

In v1.1.0, switch on **Enhance faces** before starting a job. The first portrait job downloads YuNet, CodeFormer and their licences over HTTPS (about 360 MiB), verifies SHA-256 checksums and saves the files under `$FILM_DATA/models` (`/data/models` in Docker). Keep this directory to reuse the models offline. Existing verified files in the application’s `models/` directory or `FILM_MODEL_ROOT` also work. The published image omits the portrait weights. The legacy launcher flag `--faces` has no effect. **Noncommercial use only.** See [model sources and licences](docs/models.md).

## LAN and storage

```bash
./deploy.sh --lan --port 8765 --data "$HOME/film-state" --output "$HOME/Videos/Restored"
```

- `--lan` selects the default network interface. On a machine with several interfaces, specify an assigned private IPv4 address with `--lan 192.168.1.50`. Open the printed IP and port from the other device. Omit `--port` for a random port or choose 1024–65535.
- LAN setup uses OpenSSL. The first LAN launch creates user `film` and stores the generated password in `login.txt` under `--data`. **Use a trusted LAN only.** Nginx HTTP Basic authentication leaves traffic unencrypted. Anyone with access can view, download and delete jobs. Keep the service off the public internet.
- `--data` holds uploads, credentials and checkpoints. `--output` holds finished MP4s. Defaults are `./film-data` and `./exports`. Use separate writable directories outside `web/`, neither inside the other. Keep paths stable so earlier jobs can find their exports.
- Film Lab saves roughly one minute of completed video per checkpoint. Allow space for the upload, temporary segments, the final MP4 and a 2 GiB reserve. A higher-resolution export may exceed the original file size.

## GPU and virtualization

| Environment | Processing and validation |
| --- | --- |
| Linux x86-64, native | CPU processing tested on Ubuntu 26.04. Eligible H.264 sources can use VA-API decoding and scaling. |
| Windows 11 host, Hyper-V, Ubuntu 26.04 guest, AMD Radeon RX 6900 XT 16 GB | Tested via GPU-PV. FSRCNNX uses OpenGL through D3D12. SRMD uses NCNN and experimental Mesa Dozen Vulkan compute. |
| Other hardware with OpenGL 4.3 | FSRCNNX probes hardware EGL or GLX. Other GPU models, WSL and PCI passthrough are unverified. The SRMD worker targets the RX 6900 XT. |
| Docker Compose | CPU by default. Optional GPU configurations are available, with end-to-end GPU validation on Docker Engine still pending. |

For Hyper-V, set up the [companion AMD GPU-PV driver](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv) first. Check the [GPU build requirements](gpu/README.md) before running `--vulkan`. This path uses D3D12 and requires no ROCm.

| Optional flag | What it installs |
| --- | --- |
| `--gl` | [FSRCNNX](glai/README.md) for hardware OpenGL. With Docker, requests OpenGL only, including on Hyper-V. |
| `--vulkan` | Native setup builds Dozen and [SRMD](ncnn/README.md) and includes `--gl`. With Docker, equivalent to `--gpu hyperv`. |
| `--vsr` | [RealBasicVSR](vsr_vendor/README.md) with CPU PyTorch. It uses neighboring frames and can take seconds per frame. |

Combine flags as needed, for example `./deploy.sh --gl --face-threads 4` to limit CodeFormer to four CPU threads. Neural processing targets low-resolution sources and may downsample larger inputs. Keep the original for archival use.

### Docker GPU and face processing

Run `./deploy.sh --docker --gpu` for automatic detection, or specify `--gpu hyperv`, `--gpu nvidia` or `--gpu dri`. Detection checks Hyper-V, NVIDIA and AMD/Intel DRI in that order. Install host drivers first. Hyper-V requires both OpenGL and Vulkan unless you use `./deploy.sh --docker --gl`. A failed model probe stops GPU startup. NVIDIA requires NVIDIA Container Toolkit. For AMD or Intel, set `FILM_RENDER_NODE` to choose a device. See [Docker hardware setup](docs/docker.md).

For personal use, `./deploy.sh --docker --face-threads 6` requests up to six CPU threads for CodeFormer only. The default `0` selects automatically. CPU affinity and cgroup quotas apply to both native and Docker runs.

## Automatic compression

Every engine produces an MP4 with H.264 (libx264, CRF 21, fast preset, yuv420p) and the first audio track, if present, encoded as stereo AAC at 128 kb/s. Playback uses a constant frame rate. Additional audio tracks, subtitles and chapters are omitted.

## How Film Lab works

```mermaid
flowchart TD
    UI["Browser · web/"] --> N["Nginx · gateway.rb"]
    N --> P["Puma + Rack · server.rb"]
    P --> Q["Job queue · queue.rb"]
    Q --> M["Optional portrait models · face_models.rb"]
    M --> W["Python 3.12 · render.py"]
    Q --> W
    W --> G["GPU upscaling · FSRCNNX / SRMD"]
    W --> C["CPU restoration · FFmpeg / RealBasicVSR"]
    G --> F["Optional face enhancement · CodeFormer"]
    C --> F
    F --> E["FFmpeg · H.264 MP4"]
    E --> D["Preview and download · /exports"]
```

The [web interface](web/) sends requests to [Nginx](gateway.rb), which forwards them over a private Unix socket to [Ruby’s Rack application](server.rb) running on Puma. The [queue](queue.rb) prepares [portrait models](face_models.rb) when requested and starts the [Python 3.12 worker](render.py) for one job at a time. In Docker, [storage](storage.rb) keeps uploads, checkpoints and cached models in `/data` and finished videos in `/exports`.
