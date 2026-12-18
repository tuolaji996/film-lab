"""Private job state and operator-selected exports. Linux only."""
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import re
import shutil
import stat
import unicodedata

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('FILM_DATA') or ROOT).expanduser().resolve()
JOBS = DATA / 'jobs'
EXPORT = Path(os.environ.get('FILM_EXPORT') or DATA / 'exports').expanduser().resolve()
RESERVE = 2 * 1024**3
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def setup():
    # Never publish exports or job state through the static assets endpoint.
    for path in (JOBS, EXPORT):
        if path.resolve().is_relative_to((ROOT / 'web').resolve()):
            raise ValueError('Choose a data directory outside web/')
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if JOBS.is_symlink() or EXPORT.is_relative_to(JOBS) or EXPORT in JOBS.parents:
        raise ValueError('Job and export directories must be separate')


def label(value):
    value = unicodedata.normalize('NFC', value)
    if not re.fullmatch(r'[\w -]{0,64}', value) or len(value.encode()) > 255:
        raise ValueError('資料夾名稱無效')
    return value.strip()


@contextmanager
def directory(folder, create=False):
    """Pin the directory so a replaced folder cannot redirect a later operation."""
    folder = label(folder)
    root = os.open(EXPORT, DIR_FLAGS)
    try:
        if not folder:
            yield root
            return
        if create:
            try:
                os.mkdir(folder, mode=0o700, dir_fd=root)
            except FileExistsError:
                pass
        fd = os.open(folder, DIR_FLAGS, dir_fd=root)
        try:
            yield fd
        finally:
            os.close(fd)
    finally:
        os.close(root)


def filename(path, job):
    if not re.fullmatch('[0-9a-f]{32}', path.name) or job['id'] != path.name:
        raise ValueError('Invalid job ID')
    stem = re.sub(r'[^\w -]+', '_', Path(job['name']).stem)[:48].strip() or 'film'
    return f"{stem}-{path.name}.mp4"


def identity(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def record(path, info, complete):
    # Keep filesystem identifiers out of the public API.
    tmp = path / 'export.tmp'
    tmp.write_text(json.dumps(identity(info)[:4 if complete else 2]))
    tmp.replace(path / 'export.json')


def discard(path, job):
    """Never delete a different file placed at the same name by the operator."""
    marker = path / 'export.json'
    if not marker.is_file():
        return
    saved = json.loads(marker.read_text())
    name = filename(path, job)
    try:
        with directory(job.get('folder', '')) as fd:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISREG(info.st_mode) and saved in (identity(info), identity(info)[:2]):
                os.unlink(name, dir_fd=fd)
    except (FileNotFoundError, NotADirectoryError):
        pass
    marker.unlink(missing_ok=True)


def publish(path, job):
    """Export a verified file without overwriting existing files on either volume."""
    src = path / 'merged.mp4'
    name = filename(path, job)
    discard(path, job)  # Recover from an interrupted cross-volume copy.
    with directory(job.get('folder', ''), create=True) as fd:
        try:
            os.link(src, name, dst_dir_fd=fd)
        except OSError as exc:
            if exc.errno not in (errno.EXDEV, errno.EPERM, errno.EOPNOTSUPP):
                raise
            if shutil.disk_usage(fd).free < src.stat().st_size + RESERVE:
                raise OSError(errno.ENOSPC, 'Insufficient export space')
            # Also works for destinations which lack hard-link support.
            dest = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
            try:
                with os.fdopen(dest, 'wb') as out, src.open('rb') as source:
                    record(path, os.fstat(dest), False)
                    shutil.copyfileobj(source, out, 1024**2)
                    out.flush()
                    os.fsync(dest)
                    record(path, os.fstat(dest), True)
            except BaseException:
                discard(path, job)
                raise
        else:
            record(path, src.stat(), True)
    src.unlink()


def open_video(path, job):
    """Allow legacy in-job MP4s and only serve exports that Film Lab created."""
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    marker = path / 'export.json'
    if not marker.is_file():
        file = os.open(path / 'output.mp4', flags)
        expected = None
    else:
        expected = json.loads(marker.read_text())
        with directory(job.get('folder', '')) as fd:
            file = os.open(filename(path, job), flags, dir_fd=fd)
    info = os.fstat(file)
    if not stat.S_ISREG(info.st_mode) or (expected is not None and expected != identity(info)):
        os.close(file)
        raise FileNotFoundError
    return file
