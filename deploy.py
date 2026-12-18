"""Portable Linux launcher. Bootstrap from Python's standard library."""
import argparse
import os
from pathlib import Path
import secrets
import re
import shutil
import socket
import subprocess as sp
import sys
import tempfile

from gateway import address

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / '.runtime'


def run(*args, **kwargs):
    sp.run(args, check=True, **kwargs)


def default_ip():
    # Route lookup only. UDP connect sends no traffic.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(('192.0.2.1', 9))
        return s.getsockname()[0]


def select_port(host, requested):
    if requested != 0 and not 1024 <= requested <= 65535:
        raise SystemExit('Port must be 0 (random) or 1024–65535.')
    with socket.socket() as s:
        s.bind((host, requested))
        return s.getsockname()[1]


def credentials(folder):
    auth = folder/'.film-users'
    login = folder/'login.txt'
    if auth.is_symlink() or login.is_symlink():
        raise SystemExit('Credential files cannot be symlinks')
    if not auth.exists():
        token = secrets.token_urlsafe(18)
        hashed = sp.check_output(['openssl','passwd','-6','-stdin'],input=(token+'\n').encode())
        with login.open('x') as f:
            f.write(f'User: film\nPassword: {token}\n')
        with auth.open('xb') as f:
            f.write(b'film:'+hashed)
    if not auth.is_file() or not auth.stat().st_size or auth.stat().st_mode & 0o077:
        raise SystemExit('Use a private non-empty .film-users file (mode 600).')
    print('LAN user: film. Local credentials:', login if login.exists() else auth, flush=True)
    return auth


def nginx():
    binary = shutil.which('nginx') or '/usr/sbin/nginx'
    if Path(binary).is_file():
        return binary
    local = RUNTIME/'nginx/usr/sbin/nginx'
    if not local.is_file():
        if not shutil.which('apt-get'):
            raise SystemExit('Install nginx or use --docker.')
        with tempfile.TemporaryDirectory() as stage:
            run('apt-get','download','nginx',cwd=stage)
            for pkg in Path(stage).glob('*.deb'):
                run('dpkg-deb','-x',pkg,RUNTIME/'nginx')
    if not local.is_file():
        raise SystemExit('Please install the nginx package for your distribution.')
    return str(local)


def install(args, env):
    python = ROOT/'.venv/bin/python'
    uv = shutil.which('uv')
    if not uv:
        bootstrap = RUNTIME/'bootstrap/bin/uv'
        if not bootstrap.exists():
            run(sys.executable,'-m','venv',RUNTIME/'bootstrap')
            run(RUNTIME/'bootstrap/bin/python','-m','pip','install','uv==0.12.19')
        uv = str(bootstrap)
    env['PATH'] = str(Path(uv).parent)+os.pathsep+env['PATH']
    if not python.exists():
        run(uv,'venv','--python','3.12',ROOT/'.venv')
    deps = [uv,'pip','install','--python',python,'-r','requirements.txt']
    if args.vsr:
        deps.extend(['-r','requirements-vsr.txt'])
    run(*deps)
    extra = []
    if args.faces:
        extra.append('--faces')
    if args.vsr:
        extra.append('--vsr')
    if args.gl or args.vulkan:
        extra.append('--gl')
    if extra:
        run(python,'scripts/setup-models.py',*extra)
    if args.vulkan and not ((ROOT/'ncnn/srmd').exists() and (ROOT/'gpu/probe').exists()):
        run('bash','gpu/setup.sh',env=env)
    env['FILM_NGINX'] = nginx()
    return python


def docker_profile(args, env):
    """Select a single GPU overlay on the local Linux Docker host."""
    target = args.gpu
    if args.vulkan:
        target = 'hyperv'
    elif not target and args.gl:
        target = 'auto'
    if not target:
        return []
    if target == 'auto':
        if Path('/dev/dxg').is_char_device():
            target = 'hyperv'
        elif Path('/dev/nvidiactl').is_char_device():
            target = 'nvidia'
        else:
            target = 'dri'
    if target == 'hyperv':
        required = ('/usr/lib/wsl/lib/libdxcore.so', '/usr/lib/wsl/lib/libd3d12.so',
                    '/usr/lib/wsl/lib/libd3d12core.so')
        if (not Path('/dev/dxg').is_char_device()
                or not all(Path(f).is_file() for f in required)
                or not Path('/usr/lib/wsl/drivers').is_dir()):
            raise SystemExit('GPU-PV requires /dev/dxg, D3D12, DXCore and guest drivers. See gpu/README.md.')
        # Explicit --gl skips Dozen and works without the RX 6900 XT SRMD worker.
        env['FILM_VULKAN'] = '0' if args.gl else '1'
        env['FILM_REQUIRE_GPU'] = 'gl' if args.gl else 'both'
    elif target == 'dri':
        nodes = sorted(Path('/dev/dri').glob('renderD*'))
        node = Path(env.get('FILM_RENDER_NODE') or (nodes[0] if nodes else '/dev/dri/renderD128'))
        if (not re.fullmatch(r'/dev/dri/renderD[0-9]+', str(node))
                or node.is_symlink() or not node.is_char_device()):
            raise SystemExit('No DRM render device. Set FILM_RENDER_NODE=/dev/dri/renderDNNN or omit --gpu.')
        env['FILM_RENDER_NODE'] = str(node)
        env['FILM_RENDER_GID'] = str(node.stat().st_gid)
    elif target == 'nvidia' and not Path('/dev/nvidiactl').is_char_device():
        raise SystemExit('NVIDIA driver missing. Check /dev/nvidiactl and NVIDIA Container Toolkit.')
    print('Docker GPU profile:',target,flush=True)
    return ['-f','compose.yaml','-f',f'compose.{target}.yaml']


def main():
    os.umask(0o077)
    os.chdir(ROOT)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--docker', action='store_true', help='Build and start Docker Compose in the background')
    parser.add_argument('--lan', nargs='?', const='auto', metavar='PRIVATE_IP',help='LAN access with HTTP Basic authentication')
    parser.add_argument('--port', type=int, default=0,help='Host port, 0 picks an available port')
    parser.add_argument('--data', type=Path, default=ROOT/'film-data', help='Private uploads and queue directory')
    parser.add_argument('--output', type=Path, default=ROOT/'exports', help='Restored MP4 directory')
    parser.add_argument('--faces', action='store_true',help='Install noncommercial CodeFormer and YuNet')
    parser.add_argument('--vsr', action='store_true',help='Install CPU RealBasicVSR and PyTorch')
    parser.add_argument('--gl', action='store_true',help='Install FSRCNNX for hardware OpenGL 4.3')
    parser.add_argument('--vulkan', action='store_true',help='Build experimental Hyper-V Dozen and SRMD, includes --gl')
    parser.add_argument('--gpu', nargs='?', const='auto', choices=('auto','hyperv','dri','nvidia'),
                        help='Enable Docker GPU compute (default profile selection: auto)')
    parser.add_argument('--face-threads', type=int, default=os.environ.get('FILM_FACE_THREADS','0'),
                        help='CPU thread limit for CodeFormer, 0 for automatic')
    args = parser.parse_args()
    if args.face_threads < 0:
        parser.error('--face-threads must be zero or positive.')
    if args.gpu and not args.docker:
        parser.error('--gpu selects Docker profiles. For native deployments use --gl or --vulkan.')
    if args.docker and sum(map(bool, (args.gpu, args.gl, args.vulkan))) > 1:
        parser.error('Select one of --gpu, --gl or --vulkan for Docker.')
    if args.docker and os.getuid() == 0:
        parser.error('Run the launcher as the unprivileged user who owns the data directories.')
    lan = args.lan is not None
    host = address((default_ip() if args.lan == 'auto' else args.lan) if lan else '127.0.0.1',lan)
    data, output = (p.expanduser().resolve() for p in (args.data,args.output))
    for p in (data,output):
        if (ROOT/'web').resolve() in (p,*p.parents):
            parser.error('Keep application data outside the web directory.')
        p.mkdir(mode=0o700, parents=True, exist_ok=True)
    if data == output or data in output.parents or output in data.parents:
        parser.error('Use separate, non-nested data and output directories.')
    env = dict(os.environ, FILM_HOST=host, FILM_DATA=str(data), FILM_EXPORT=str(output),
               FILM_LAN=str(int(lan)), FILM_CONTAINER='0', FILM_UID=str(os.getuid()), FILM_GID=str(os.getgid()),
               FILM_FACES=str(int(args.faces)), FILM_VSR=str(int(args.vsr)), FILM_STORAGE_LABEL=str(output),
               OMP_NUM_THREADS='6', OMP_WAIT_POLICY='PASSIVE', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='6')
    env['FILM_FACE_THREADS'] = str(args.face_threads)
    profile = docker_profile(args,env) if args.docker else []
    if lan:
        env['FILM_AUTH_FILE'] = str(credentials(data))
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    if args.docker:
        run('docker','compose','version')
    else:
        python = install(args,env)
    port = select_port(host,args.port)
    env['FILM_PORT'] = env['FILM_PUBLIC_PORT'] = str(port)
    if args.docker:
        run('docker','compose',*profile,'up','-d','--build','--wait','--wait-timeout','210',env=env)
    url = f'http://{host}:{port}/'
    print(f'Film Lab   {url}\nMP4        {output}',flush=True)
    if not args.docker:
        os.execve(python,[str(python),'gateway.py'],env)


if __name__ == '__main__':
    main()
