# Docker deployment

Film Lab runs Nginx and the local Python worker in one unprivileged Linux x86-64 container. The base image uses Python 3.12 on Debian slim. Docker Compose v2 publishes Nginx only. The worker listens on a private Unix socket. The default CPU mode uses FFmpeg from imageio-ffmpeg. Use the native Linux deployment for hardware acceleration, including the [Hyper-V AMD GPU-PV setup](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv).

## One-command launcher

Run one of the following commands from the project directory with Python 3, Docker Engine and the Compose v2 plugin installed. LAN login generation also uses OpenSSL on the host. Replace the sample address with your private IPv4 address.

```bash
./deploy.sh --docker
./deploy.sh --docker --lan 192.168.1.50 --output "$HOME/Videos/Film Lab"
```

The launcher creates directories, selects a free port, builds the container, waits for its health check and prints the URL. In LAN mode it also prints where to find the generated login. Keep that file private and read the LAN precautions below. Add `--port 8765` to keep a fixed URL. Use `--faces` or `--vsr` to enable the optional models after reviewing their licences. Use `docker compose down` in the project directory to stop the container.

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
