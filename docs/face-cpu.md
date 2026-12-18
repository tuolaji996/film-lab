# CodeFormer CPU threads

In v1.1.0, turn on **Enhance faces** in the web interface for noncommercial use. On the first such job, [the Ruby downloader](../face_models.rb) verifies existing files or downloads [YuNet, CodeFormer and their licences](models.md#portrait-models) over HTTPS (about 360 MiB). The data directory stores downloaded models under `models/` for reuse. The published GPU image omits these weights.

The Python 3.12 worker runs face enhancement on the CPU even when a GPU upscales the video. One ONNX Runtime session per rendering process shares its thread pool across faces and frames. It runs tensor operations in parallel and applies face corrections in the original order. A second copy of the model for each core would use much more memory.

## Choose a thread limit

- With the launcher, use `./deploy.sh --face-threads 4` or `./deploy.sh --docker --gpu --face-threads 4`.
- With Docker Compose, set `FILM_FACE_THREADS=4` in the environment before starting the service.
- With the prebuilt image, pass `-e FILM_FACE_THREADS=4` before the image name in the [Docker run command](docker.md#prebuilt-gpu-image).

Use `FILM_FACE_THREADS=0` (default) for automatic selection. The worker chooses up to eight threads, limited by its CPU affinity and the smallest visible cgroup CPU quota. A positive integer replaces the automatic limit of eight. The same affinity and cgroup limits still apply. The worker reads standard Linux cgroup v1 and v2 CPU files and rounds fractional CPU budgets down to whole cores, with a minimum of one thread. External limits hidden by a container's cgroup namespace may require setting a lower value manually.

For a shared machine, try two or four threads. Larger machines can test a higher limit and compare throughput. This setting affects CodeFormer only. Video decoding, encoding, detection, and upscaling have their own thread settings. Set the limit before launching a new worker. When a face first triggers the model, the job's `worker.log` records the selected thread count.

## Measured example

An eight-vCPU AMD Ryzen 9 5900XT Hyper-V guest ran the same [public test portrait](https://raw.githubusercontent.com/scikit-image/scikit-image/v0.24.0/skimage/data/astronaut.png) through YuNet and CodeFormer. The 512×512 source was reduced to 360×360 and padded horizontally to 640×360. A Lanczos-scaled 1920×1080 frame was provided for blending. Each thread setting used a fresh process with OpenCV restricted to one thread. Two warm measurements followed one cold call. The face cache was cleared before each call. Timings include detection, alignment, inference and blending, excluding video codecs and upscaling.

| CPU setting | Cold | Warm calls | Warm CPU time / wall time |
| --- | ---: | ---: | ---: |
| 1 thread | 8.601 s | 7.699 s, 7.672 s | 1.00 |
| Auto, 8 threads | 3.031 s | 2.274 s, 2.275 s | 5.83–5.90 |

The resulting frames were byte-identical in this test. Peak resident memory was about 2.1 GiB for both processes. Speeds depend on hardware, host load, and the number of visible faces. CodeFormer is for noncommercial use only. See [model licenses](models.md).

In a native checkout with the worker environment installed, this CPU policy test runs without downloading weights.

```sh
.venv/bin/python -m unittest discover -s tests -p test_faces.py
```
