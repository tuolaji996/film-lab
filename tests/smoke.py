"""Exercise an actual local Film Lab endpoint without browser dependencies."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('url')
    p.add_argument('--login', type=Path, help='Local login.txt, only for an authenticated LAN deployment')
    p.add_argument('--mode', default='auto')
    p.add_argument('--faces', action='store_true', help='Exercise first-use portrait model installation (noncommercial)')
    args = p.parse_args()
    base = args.url.rstrip('/')
    headers = {'Origin':base}
    if args.login:
        password = args.login.read_text().split()[-1]
        headers['Authorization'] = 'Basic '+base64.b64encode(('film:'+password).encode()).decode()

    def call(suffix='',method='GET',data=None,extra=None):
        req = Request(base+'/api/jobs'+suffix, data=data, method=method, headers={**headers,**(extra or {})})
        return urlopen(req,timeout=60)

    ff = os.getenv('FFMPEG','ffmpeg')
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp)/'test.mp4'
        output = Path(tmp)/'out.mp4'
        subprocess.run([ff,'-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=12',
                        '-f','lavfi','-i','sine=frequency=440','-t','1','-c:v','libx264',
                        '-pix_fmt','yuv420p','-c:a','aac',str(src)],check=True)
        payload = src.read_bytes()
        hi = {'Content-Type':'application/octet-stream'}
        try:
            call('?name=test.mp4&folder=..','POST',payload,hi)
        except HTTPError as e:
            assert e.code == 400
        else:
            raise AssertionError('Invalid folder accepted')
        settings = dict(name='test.mp4',folder='Cinéma 測試',mode=args.mode,face=int(args.faces))
        task=json.load(call('?'+urlencode(settings),'POST',payload,hi))
        key=task['id']
        try:
            for _ in range(300):
                job=next(x for x in json.load(call())['jobs'] if x['id']==key)
                if job['status'] in ('done','error'):
                    break
                time.sleep(.5)
            assert job['status']=='done', job
            assert (job['width'],job['height'],job['frames']) == (1920,1080,12)
            assert job['folder']==settings['folder']
            if args.faces:
                assert job['face'] and json.load(call())['face_ready']
            preview=call('/'+key+'/video',extra={'Range':'bytes=0-15'})
            assert preview.status==206 and len(preview.read())==16
            download=call('/'+key+'/download')
            assert 'attachment' in download.headers['Content-Disposition']
            output.write_bytes(download.read())
            check=subprocess.run([ff,'-hide_banner','-i',str(output),'-map','0:v','-map','0:a',
                                  '-f','null','-'],capture_output=True,text=True,check=True)
            assert re.search('Video: h264',check.stderr) and re.search('Audio: aac',check.stderr)
            print('PASS',job['mode'],job['engine'],job['elapsed'],'s',output.stat().st_size,'bytes')
        finally:
            call('/'+key,method='DELETE').close()
            assert not any(x['id']==key for x in json.load(call())['jobs'])


if __name__=='__main__':
    main()
