"""Run an unprivileged Nginx edge and a private Uvicorn Unix socket together."""
import ipaddress
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
PRIVATE = tuple(map(ipaddress.ip_network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')))


def address(host, lan):
    ip = ipaddress.IPv4Address(host)
    if (lan and not any(ip in net for net in PRIVATE)) or (not lan and not ip.is_loopback):
        raise ValueError('Use a private IPv4 address for LAN mode, or loopback without LAN.')
    return str(ip)


def config(directory):
    env = os.environ
    container = env.get('FILM_CONTAINER') == '1'
    lan = env.get('FILM_LAN') == '1'
    host = address(env.get('FILM_HOST','127.0.0.1'), lan)
    port = int(env['FILM_PORT'])
    external = int(env.get('FILM_PUBLIC_PORT', port))
    if not 1024 <= port <= 65535 or (external != 0 and not 1024 <= external <= 65535):
        raise ValueError('Invalid port')
    listen = '0.0.0.0' if container else host
    hosts = host.replace('.', '[.]')
    if not lan:
        hosts = f'({hosts}|localhost)'
    ports = str(external) if external else '[0-9]+'
    auth = ''
    if lan:
        password = Path(env['FILM_AUTH_FILE']).resolve()
        if not password.is_file() or not password.stat().st_size:
            raise ValueError('Missing LAN credentials')
        (directory/'users').symlink_to(password)
        auth = '''
        allow 127.0.0.1;
        allow 10.0.0.0/8;
        allow 172.16.0.0/12;
        allow 192.168.0.0/16;
        deny all;
        auth_basic "Film Lab";
        auth_basic_user_file users;
        '''
    return f"""
worker_processes 1;
pid nginx.pid;
error_log stderr warn;
events {{ worker_connections 512; }}
http {{
    access_log off;
    server_tokens off;
    client_max_body_size 0;
    client_body_timeout 300s;
    client_body_temp_path body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    scgi_temp_path scgi;
    uwsgi_temp_path uwsgi;
    map $http_origin $valid_origin {{
        default 0;
        "" 1;
        "~^http://{hosts}:{ports}$" 1;
    }}
    server {{
        listen {listen}:{port};
        server_name {host};
        if ($http_host !~ "^{hosts}:{ports}$") {{ return 403; }}
        if ($valid_origin = 0) {{ return 403; }}
        {auth}
        location / {{
            proxy_http_version 1.1;
            proxy_set_header Host 127.0.0.1;
            proxy_set_header Authorization "";
            proxy_set_header Origin "";
            proxy_request_buffering off;
            proxy_buffering off;
            proxy_read_timeout 600s;
            proxy_send_timeout 600s;
            proxy_pass http://unix:{directory}/api.sock:;
        }}
    }}
}}
"""


@contextmanager
def child(args):
    process = subprocess.Popen(args, cwd=ROOT)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main():
    os.umask(0o077)
    nginx = os.environ.get('FILM_NGINX') or shutil.which('nginx') or '/usr/sbin/nginx'
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    with tempfile.TemporaryDirectory(prefix='film-',dir='/tmp') as temp:
        folder = Path(temp)
        (folder/'logs').mkdir()
        (folder/'nginx.conf').write_text(config(folder))
        args = [nginx, '-p', temp+'/', '-c','nginx.conf','-g','daemon off; error_log stderr;']
        subprocess.run(args+['-t'], check=True)
        with child([sys.executable,'-m','uvicorn','server:app','--uds',temp+'/api.sock',
                    '--no-proxy-headers','--no-access-log']) as api:
            for _ in range(2400):
                if (folder/'api.sock').exists():
                    break
                if api.poll() is not None:
                    raise RuntimeError('Backend failed to start')
                time.sleep(.1)
            else:
                raise RuntimeError('Backend startup timed out')
            with child(args) as edge:
                while edge.poll() is None and api.poll() is None:
                    time.sleep(.4)
                raise SystemExit('A Film Lab process exited')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
