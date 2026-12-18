"""One job per process. Persist only completed one-minute video segments."""
from fractions import Fraction
import errno
import json
import math
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import time
import traceback

import av
import cv2
import imageio_ffmpeg
import numpy as np

import storage

cv2.setNumThreads(2)
if Path('/dev/dxg').exists():
    os.environ.setdefault('LIBVA_DRIVER_NAME','d3d12')
    os.environ.setdefault('GALLIUM_DRIVER','d3d12')
os.chdir(sys.argv[1])
state = Path('job.json')
j = json.loads(state.read_text())
started = time.monotonic()
elapsed = j['elapsed']
ff = [imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-hide_banner','-loglevel','error','-y','-filter_threads','2']
children = set()


class FilmError(Exception):
    pass


def update(detail, **fields):
    j.update(detail=detail,tick=time.time(),elapsed=round(elapsed + time.monotonic()-started,1),**fields)
    tmp = Path('info.tmp')
    tmp.write_text(json.dumps(j,ensure_ascii=False))
    tmp.replace(state)


def guard():
    if shutil.disk_usage('.').free < storage.RESERVE:
        raise FilmError('空間不足，請釋放磁碟空間並重新修復')


def even(x):
    return max(2, 2*round(x/2))


def probe():
    with av.open('source', options={'protocol_whitelist':'file','format_whitelist':'mov,matroska,avi,mpeg,mpegts,flv,asf,ogg'}) as c:
        s = next(t for t in c.streams.video if not t.disposition & av.stream.Disposition.attached_pic)
        if not (32 <= min(s.cctx.width,s.cctx.height) and max(s.cctx.width,s.cctx.height)<=8192 and s.cctx.width*s.cctx.height<=16588800):
            raise FilmError('不支援此影片尺寸')
        fps = s.average_rate or s.guessed_rate or Fraction(25,1)
        if not 1 <= fps <= 120:
            fps = Fraction(25,1)
        fps = Fraction(fps.numerator,fps.denominator).limit_denominator(1001)
        length = float(s.duration*s.time_base) if s.duration else (c.duration or 0)/av.time_base
        if length>0 and j['start']>=length:
            raise FilmError('開始秒數超出片長')
        width,height = s.cctx.width*float(s.sample_aspect_ratio or 1), s.cctx.height
        rotation = next(c.decode(s)).rotation
        if abs(rotation)==90:
            width,height = height,width
        factor = 4 if j['scale']=='4x' else int(j['scale'][:-1])/height
        size = (even(width*factor),even(height*factor))
        if max(size)>4096 or size[0]*size[1]>4096*2160 or min(size)<32:
            raise FilmError('輸出尺寸超出範圍，請改選 720p 或 1080p')
        # Cap inference area for CPU memory, keeping original display aspect ratio.
        ratio = min(1.,math.sqrt((720*480)/(width*height)),960/max(width,height))
        small = (even(width*ratio),even(height*ratio))
        if min(small)<32:
            raise FilmError('影片長寬比超出範圍')
        use_gpu = j['mode']=='fast' and Path(os.environ.get('FILM_RENDER_NODE','/dev/dri/renderD128')).is_char_device() and s.cctx.name=='h264' and s.cctx.pix_fmt=='yuv420p' and rotation==0
        src = ['-protocol_whitelist','file','-f',c.format.name.split(',')[0],'-threads','2']
        sec = max(0,length-j['start'])
        if j['duration']:
            sec = min(sec,j['duration']) if sec else j['duration']
        return fps,sec,size,small,src,s.index,use_gpu


def spawn(args,**kwargs):
    p = sp.Popen(ff+args,**kwargs)
    children.add(p)
    return p


def finish(p):
    if p.wait():
        raise FilmError('影片解碼或編碼失敗，請檢查檔案或可用空間')
    children.discard(p)


def windows(pipe, shape, deep):
    w,h = shape
    def read():
        data = pipe.read(w*h*3)
        if not data:
            return None
        if len(data)!=w*h*3:
            raise FilmError('讀取畫格失敗')
        return np.frombuffer(data,np.uint8).reshape(h,w,3)
    frame = read()
    prev = None
    while frame is not None:
        batch = [frame]
        frame = read()
        if deep:
            while len(batch)<6 and frame is not None:
                batch.append(frame)
                frame=read()
        yield prev,batch,frame
        prev=batch[-1]


def restore(prev,batch,nxt,size):
    import vsr
    # Carry one context frame in each direction. Do not propagate across hard cuts.
    left = int(prev is not None)
    frames = ([prev] if left else []) + batch + ([nxt] if nxt is not None else [])
    thumbnails=[cv2.resize(a,(48,32),interpolation=cv2.INTER_AREA) for a in frames]
    cuts=[0]+[k for k in range(1,len(frames)) if np.mean(cv2.absdiff(thumbnails[k-1],thumbnails[k]))>50]+[len(frames)]
    results=[]
    for a,b in zip(cuts,cuts[1:]):
        lo,hi=max(left,a),min(left+len(batch),b)
        if lo<hi:
            results.extend(vsr.restore(frames[a:b],size,lo-a,hi-a))
    return results


def main():
    guard()
    update('檢查影片',status='running')
    fps,seconds,size,small,src,vid,gpu = probe()
    w,h = size
    deep = j['mode']=='vsr'
    neural = j['mode']!='fast'
    outsize = f'{w}x{h}'
    expected = round(seconds*fps)
    checkpoint = Path('checkpoint.json')
    done,face_count,segments = json.loads(checkpoint.read_text()) if checkpoint.exists() else (0,0,0)
    update('準備模型及影片',seconds=round(seconds,3),width=w,height=h,frames=done,faces=face_count,fps=float(fps))
    first = done
    offset = float(first/fps)
    cmd = src + ['-ss',str(j['start']+offset),'-i','source','-map','0:'+str(vid),'-an','-sn']
    if j['duration']:
        cmd += ['-t',str(max(.001,j['duration']-offset))]
    sample = small if neural else size
    def decode(hardware):
        hw = ['-hwaccel','vaapi','-hwaccel_device',os.environ.get('FILM_RENDER_NODE','/dev/dri/renderD128'),'-hwaccel_output_format','vaapi'] if hardware else []
        scale = (f'scale_vaapi=w={w}:h={h},hwdownload,format=nv12' if hardware else
                 f'bwdif=mode=send_frame:deint=interlaced,scale={sample[0]}:{sample[1]}:flags=lanczos')
        filters = scale+f',setsar=1,fps={fps}'
        if neural and not deep:
            filters+=',hqdn3d=1.4:1.0:2.1:1.5'
        if not neural:
            filters+=',hqdn3d=2.0:1.5:3:2.25,unsharp=5:5:0.55:3:3:0'
        return spawn(hw+cmd+['-vf',filters,'-pix_fmt','bgr24','-threads','1','-f','rawvideo','pipe:1'],stdout=sp.PIPE)
    decoder=decode(gpu)
    stream=windows(decoder.stdout,sample,deep)
    head=next(stream,None)
    if gpu and head is None:
        decoder.wait()
        children.discard(decoder)
        gpu=False
        decoder=decode(False)
        stream=windows(decoder.stdout,sample,deep)
        head=next(stream,None)
    label = 'RealBasicVSR' if deep else ('VA-API 縮放與降噪銳化' if gpu else 'CPU 降噪銳化')
    if j['mode']=='gl':
        import glai
        try:
            label = 'FSRCNNX · '+glai.renderer()
        except Exception as exc:
            raise FilmError('無法使用 GPU，請檢查本機圖形工作階段或改用快速修復') from exc
    if j['mode']=='vk':
        from ncnn import gpu_superres
        label = 'SRMD · Vulkan · RX 6900 XT'
    update(label,hardware_scale=gpu,engine=label)
    encoder=None
    segment_length=round(60*fps)
    def commit():
        nonlocal segments,encoder
        encoder.stdin.close()
        finish(encoder)
        encoder=None
        Path('encoding.mp4').replace(f'segment{segments}.mp4')
        segments+=1
        tmp=Path('checkpoint.tmp')
        tmp.write_text(json.dumps([done,face_count,segments]))
        tmp.replace(checkpoint)
    last=0
    while head is not None:
        prev,batch,nxt=head
        guard()
        if deep:
            update(f'多幀修復中 · 第 {done+1}–{done+len(batch)} 幀')
            outputs=restore(prev,batch,nxt,size)
        elif j['mode']=='gl':
            outputs=glai.restore(batch,size)
        elif j['mode']=='vk':
            try:
                outputs=gpu_superres.restore(batch,size)
            except Exception as exc:
                raise FilmError('Vulkan 推論失敗，請改用 FSRCNNX') from exc
        else:
            outputs=batch
        for raw,out in zip(batch,outputs,strict=True):
            if j['face']:
                import faces
                if deep or done==first:
                    update(f'人像增強 · 第 {done+1} 幀')
                out,n=faces.enhance(raw,out)
                face_count+=n
            # Keep true monochrome material neutral even with RGB generative models.
            if j['mode'] in ('vk','vsr') and np.array_equal(raw[:,:,0],raw[:,:,1]) and np.array_equal(raw[:,:,1],raw[:,:,2]):
                out=cv2.cvtColor(cv2.cvtColor(out,cv2.COLOR_BGR2GRAY),cv2.COLOR_GRAY2BGR)
            if encoder is None:
                encoder=spawn(['-f','rawvideo','-pix_fmt','bgr24','-s',outsize,'-r',str(fps),'-i','pipe:0',
                    '-an','-c:v','libx264','-threads','3','-preset','fast','-crf','21','-pix_fmt','yuv420p',
                    '-vf','setsar=1','encoding.mp4'],stdin=sp.PIPE)
            encoder.stdin.write(out)
            done+=1
            if done%segment_length==0:
                commit()
            if time.monotonic()-last>.5 or deep:
                last=time.monotonic()
                update(label, progress=min(99,round(100*done/expected,1)) if expected else 0,frames=done,faces=face_count)
        head=next(stream,None)
    finish(decoder)
    if encoder is not None:
        commit()
    if done==0:
        raise FilmError('找不到可修復的畫格，請檢查開始時間或檔案')
    update('合併畫面及音訊',progress=99,frames=done,faces=face_count)
    # Budget for AAC at 128 kb/s plus mux overhead on both volumes.
    video_bytes = sum(p.stat().st_size for p in Path('.').glob('segment*.mp4'))
    needed = int((video_bytes + float(done/fps)*16000) * 1.05) + storage.RESERVE
    with storage.directory(j.get('folder',''), create=True) as fd:
        if min(shutil.disk_usage('.').free, shutil.disk_usage(fd).free) < needed:
            raise FilmError('空間不足，無法合併影片')
    Path('parts.txt').write_text(''.join(f'file segment{k}.mp4\n' for k in range(segments)))
    args = ['-f','concat','-safe','1','-i','parts.txt']+src+['-ss',str(j['start']),'-i','source',
            '-map','0:v:0','-map','1:a:0?','-c:v','copy','-c:a','aac','-b:a','128k','-ac','2',
            '-t',str(float(done/fps)),'-map_metadata','-1','-map_chapters','-1','-movflags','+faststart','merged.mp4']
    finish(spawn(args))
    with av.open('merged.mp4') as movie:
        if movie.streams.video[0].frames != done:
            raise FilmError('輸出畫格數量異常，請重新修復')
    storage.publish(Path.cwd(), j)
    update('修復完成',status='done',progress=100,seconds=round(float(done/fps),3))
    for p in Path('.').glob('segment*.mp4'):
        p.unlink()
    checkpoint.unlink(missing_ok=True)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        traceback.print_exc()
        detail = str(exc) if isinstance(exc,FilmError) else ('無法讀取影片，請確認格式與檔案完整性' if not j['width'] else '修復失敗，請檢查任務紀錄或改用快速模式')
        if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT):
            detail='空間不足，請釋放磁碟空間並重新修復'
        update(detail,status='error')
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait()
        for tmp in ('encoding.mp4','merged.mp4'):
            Path(tmp).unlink(missing_ok=True)
