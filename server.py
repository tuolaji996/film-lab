"""Local single-user film restoration queue. Run with a single uvicorn worker."""
import asyncio
import fcntl
import errno
import json
import re
import os
import shutil
import signal
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Depends, HTTPException, Request, Query
from fastapi.responses import FileResponse, PlainTextResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from capabilities import capabilities, verify_acceleration
import storage
from storage import ROOT, JOBS, EXPORT, RESERVE

queue = asyncio.Queue()
active = {}
lock = asyncio.Lock()


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def status(path):
    return json.loads((path/'job.json').read_text())


def valid_job(path):
    return (re.fullmatch('[0-9a-f]{32}', path.name) and not path.is_symlink()
            and not (path/'job.json').is_symlink() and (path/'job.json').is_file())


def job_path(key):
    if not re.fullmatch('[0-9a-f]{32}', key) or not valid_job(JOBS/key):
        raise HTTPException(404, '任務不存在')
    return JOBS/key


async def stop(proc):
    if proc.returncode is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        await proc.wait()


async def run_queue():
    while True:
        path = await queue.get()
        async with lock:
            if not path.exists():
                continue
            with (path/'worker.log').open('ab') as log:
                proc = await asyncio.create_subprocess_exec(
                    sys.executable, str(ROOT/'render.py'), str(path), cwd=ROOT,
                    start_new_session=True, stdout=log, stderr=log)
            active[path] = proc
        try:
            await proc.wait()
        except asyncio.CancelledError:
            await stop(proc)
            raise
        finally:
            active.pop(path, None)
        if path.exists():
            j = status(path)
            if j['status'] not in ('done','error'):
                save(path/'job.json',dict(j,status='error',detail='工作程序中斷，請檢查記憶體和可用空間後重試'))


@asynccontextmanager
async def lifespan(app):
    verify_acceleration()
    storage.setup()
    lease = os.open(JOBS/".worker.lock", os.O_CREAT|os.O_WRONLY|os.O_NOFOLLOW, 0o600)
    fcntl.flock(lease, fcntl.LOCK_EX|fcntl.LOCK_NB)
    for path in sorted(JOBS.iterdir(),key=lambda p:p.lstat().st_mtime):
        if not valid_job(path):
            if re.fullmatch(r'\.upload-[0-9a-f]{32}',path.name) and not path.is_symlink() and path.is_dir():
                shutil.rmtree(path)
            continue
        j = status(path)
        if j['status'] in ('queued','running'):
            save(path/'job.json',dict(j,status='queued',detail='等待繼續修復'))
            queue.put_nowait(path)
    worker = asyncio.create_task(run_queue())
    yield
    worker.cancel()
    await asyncio.gather(worker, return_exceptions=True)
    os.close(lease)


app = FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1'])


@app.middleware('http')
async def local(request:Request, call_next):
    origin = request.headers.get('origin')
    if request.method not in ('GET','HEAD') and (
        origin and origin != 'http://'+request.headers.get('host','')
        or request.headers.get('sec-fetch-site','same-origin') not in ('same-origin','none')
    ):
        return PlainTextResponse('Local requests only',403)
    response = await call_next(request)
    response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
        'Cross-Origin-Resource-Policy':'same-origin',
        'Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    return response


@app.exception_handler(OSError)
async def storage_error(request, exc):
    if exc.errno in (errno.ENOSPC, errno.EDQUOT):
        return JSONResponse({'detail':'空間不足，需保留至少 2 GiB'}, status_code=507)
    return JSONResponse({'detail':'資料夾名稱無效'}, status_code=400)


def options(mode: Literal['auto','fast','vsr','gl','vk']='auto', face:bool=False, scale:Literal['720p','1080p','4x']='1080p',
            duration:Literal['5','60','0']='5', start:Annotated[int,Query(ge=0,le=864000)]=0, folder:str=''):
    info = capabilities()
    if mode == 'auto':
        mode = info['modes'][0]
    if mode not in info['modes'] or (face and not info['face_available']):
        raise HTTPException(400,'模型尚未安裝')
    try:
        folder = storage.label(folder)
        with storage.directory(folder, create=True) as fd:
            if shutil.disk_usage(fd).free < RESERVE:
                raise HTTPException(413,'空間不足，需保留至少 2 GiB')
    except (ValueError, OSError) as exc:
        raise HTTPException(400,'資料夾名稱無效') from exc
    return dict(folder=folder,mode=mode,face=face,scale=scale,duration=int(duration),start=start if duration!='0' else 0)


@app.get('/api/jobs')
async def jobs():
    entries = [status(p) for p in JOBS.iterdir() if valid_job(p)]
    for j in entries:
        j.setdefault('folder','')
        if j['status']=='running' and 'tick' in j:
            j['elapsed']+=max(0,time.time()-j['tick'])
    free = min(shutil.disk_usage(root).free for root in (JOBS, EXPORT))
    return dict(free_gb=round(free/1e9,1), jobs=sorted(entries,key=lambda j:-j['created']),
                storage=os.environ.get('FILM_STORAGE_LABEL') or str(EXPORT), **capabilities())


def submit(tmp,name,opts):
    key = uuid.uuid4().hex
    job = dict(id=key,created=time.time(),name=name,status='queued',detail='等候修復',progress=0,
               faces=0,frames=0,width=0,height=0,seconds=0,elapsed=0,**opts)
    save(tmp/'job.json',job)
    tmp.rename(JOBS/key)
    queue.put_nowait(JOBS/key)
    return job


@app.post('/api/jobs')
async def upload(request:Request,name:str,opts:dict=Depends(options)):
    name = Path(name).name.strip()[:220]
    if not name:
        raise HTTPException(400,'缺少檔名')
    if request.headers.get('content-type','').split(';')[0]!='application/octet-stream':
        raise HTTPException(415,'請選擇影片檔')
    tmp = JOBS/('.upload-'+uuid.uuid4().hex)
    tmp.mkdir()
    try:
        free = shutil.disk_usage(JOBS).free - RESERVE
        if int(request.headers.get('content-length','0'))>free:
            raise HTTPException(413,'空間不足，需保留至少 2 GiB')
        with (tmp/'source').open('wb') as out:
            async for chunk in request.stream():
                if len(chunk)+RESERVE > shutil.disk_usage(JOBS).free:
                    raise HTTPException(413,'空間不足，需保留至少 2 GiB')
                out.write(chunk)
            if not out.tell():
                raise HTTPException(400,'無法上傳空檔案')
        return submit(tmp,name,opts)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


@app.post('/api/jobs/{key}/reuse')
async def reuse(key:str,opts:dict=Depends(options)):
    path = job_path(key)
    tmp = JOBS/('.upload-'+uuid.uuid4().hex)
    tmp.mkdir()
    try:
        if (path/'source').is_symlink() or not (path/'source').is_file():
            raise HTTPException(404,'任務不存在')
        os.link(path/'source',tmp/'source')
        return submit(tmp,status(path)['name'],opts)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


@app.delete('/api/jobs/{key}')
async def delete(key:str):
    async with lock:
        path = job_path(key)
        if path in active:
            await stop(active[path])
        storage.discard(path, status(path))
        shutil.rmtree(path)
    return {'ok':True}


class OpenVideoResponse(FileResponse):
    # Hold a validated descriptor for the full response, including range requests.
    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            os.close(self.fd)


@app.get('/api/jobs/{key}/{action}')
async def video(key:str,action:Literal['video','download']):
    path = job_path(key)
    j = status(path)
    if j['status']!='done':
        raise HTTPException(409,'尚未完成')
    try:
        fd = storage.open_video(path, j)
    except (OSError, ValueError) as exc:
        raise HTTPException(404, '任務不存在') from exc
    response = OpenVideoResponse(f'/proc/self/fd/{fd}', media_type='video/mp4',
        filename=Path(j['name']).stem[:60]+'-restored.mp4', stat_result=os.fstat(fd),
        content_disposition_type='inline' if action=='video' else 'attachment')
    response.fd = fd
    return response


app.mount('/',StaticFiles(directory=ROOT/'web',html=True))
