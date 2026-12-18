# Linux x86-64. Keep the CPU-only path independent of host GPU drivers.
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=6 OMP_WAIT_POLICY=PASSIVE OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=6
RUN apt-get update && apt-get install -y --no-install-recommends \
        nginx ca-certificates libgomp1 libstdc++6 libglib2.0-0t64 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 1000 film && useradd -u 1000 -g film -M -d /tmp -s /usr/sbin/nologin film \
    && install -d -o film -g film /data /exports /app/models

WORKDIR /app
COPY requirements.txt requirements-vsr.txt ./
RUN python -m pip install --only-binary=:all: -r requirements.txt \
    && python -c 'import av, cv2, imageio_ffmpeg, onnxruntime; print(imageio_ffmpeg.get_ffmpeg_version())'
ARG FILM_VSR=0
RUN case "$FILM_VSR" in \
        1) python -m pip install --only-binary=:all: -r requirements-vsr.txt ;; \
        0) : ;; *) exit 2 ;; esac

COPY scripts/setup-models.py scripts/
COPY vsr_vendor/ vsr_vendor/
ARG FILM_FACES=0
RUN set -eu; set --; \
    case "$FILM_FACES" in 1) set -- "$@" --faces ;; 0) : ;; *) exit 2 ;; esac; \
    if [ "$FILM_VSR" = 1 ]; then set -- "$@" --vsr; fi; \
    if [ "$#" -gt 0 ]; then python scripts/setup-models.py "$@"; fi; \
    chmod -R a+rX /app/models

COPY glai/ glai/
COPY ncnn/ ncnn/
COPY faces.py vsr.py render.py server.py gateway.py storage.py capabilities.py ./
COPY web/ web/
RUN python -m compileall -q . && chmod -R a+rX /app

ENV HOME=/tmp FILM_CONTAINER=1 FILM_PORT=8080 FILM_DATA=/data FILM_EXPORT=/exports \
    FILM_AUTH_FILE=/data/.film-users FILM_HOST=127.0.0.1 FILM_LAN=0 FILM_PUBLIC_PORT=0
USER film
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,http.client; host=os.environ['FILM_HOST']; port=os.environ['FILM_PUBLIC_PORT']; authority=host+':'+(port if port!='0' else '8080'); c=http.client.HTTPConnection('127.0.0.1',8080,timeout=3); c.request('GET','/api/jobs',headers={'Host':authority}); raise SystemExit(c.getresponse().status not in (200,401))"
CMD ["python", "gateway.py"]
