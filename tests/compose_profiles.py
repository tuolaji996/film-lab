"""Check merged Docker Compose profiles with the real CLI, without starting containers."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WSL = {'/usr/lib/wsl/lib', '/usr/lib/wsl/drivers'}


class ComposeProfiles(unittest.TestCase):
    def config(self, profile, folder, **overrides):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(('FILM_', 'COMPOSE_'))}
        env.update(FILM_DATA=str(folder / 'private data'),
                   FILM_EXPORT=str(folder / 'video exports'))
        env.update(overrides)
        # Ignore any local .env file. Use the defaults from the checked-in files.
        command = ['docker', 'compose', '--env-file', os.devnull, '-f', 'compose.yaml']
        if profile != 'cpu':
            command.extend(['-f', f'compose.{profile}.yaml'])
        output = subprocess.check_output(command + ['config', '--format', 'json'],
                                         env=env, cwd=ROOT, text=True, timeout=30)
        services = json.loads(output)['services']
        self.assertEqual(set(services), {'film-lab'})
        return services['film-lab']

    def check_access(self, service, profile, folder, lan):
        self.assertFalse(service.get('privileged'))
        self.assertTrue(service.get('read_only'))
        self.assertEqual(service.get('cap_drop'), ['ALL'])
        self.assertFalse(service.get('cap_add'))
        self.assertIn('no-new-privileges:true',
                      [opt.replace('=', ':') for opt in service['security_opt']])
        self.assertNotEqual(service.get('network_mode'), 'host')
        self.assertEqual(service['user'], '1199:1198' if lan else '1000:1000')
        self.assertEqual(len(service['ports']), 1)
        port = service['ports'][0]
        self.assertEqual(port['target'], 8080)
        host = '192.168.1.50' if lan else '127.0.0.1'
        self.assertEqual(port['host_ip'], host)
        self.assertEqual(str(port['published']), '8765' if lan else '0')
        env = service['environment']
        self.assertEqual(env['FILM_HOST'], host)
        self.assertEqual(env['FILM_LAN'], '1' if lan else '0')
        self.assertEqual(env['FILM_PUBLIC_PORT'], str(port['published']))
        mounts = {v['target']: v for v in service['volumes']}
        drivers = WSL if profile == 'hyperv' else set()
        self.assertEqual(set(mounts), {'/data', '/exports'} | drivers)
        self.assertEqual(mounts['/data']['source'], str(folder / 'private data'))
        self.assertEqual(mounts['/exports']['source'], str(folder / 'video exports'))
        for path in drivers:
            self.assertEqual(mounts[path]['type'], 'bind')
            self.assertTrue(mounts[path]['read_only'])
            self.assertEqual(mounts[path]['source'], path)
            self.assertFalse(mounts[path].get('bind', {}).get('create_host_path'))

    def check_gpu(self, service, profile):
        build = service['build']
        env = service['environment']
        devices = service.get('devices') or []
        reservations = service.get('deploy', {}).get('resources', {}).get('reservations', {})
        gpus = reservations.get('devices') or []
        self.assertEqual(build.get('dockerfile', 'Dockerfile'),
                         'Dockerfile' if profile == 'cpu' else 'Dockerfile.gpu')
        if profile == 'cpu':
            self.assertFalse(env.get('FILM_REQUIRE_GPU'))
        else:
            self.assertEqual(build['args']['FILM_VULKAN'], '1' if profile == 'hyperv' else '0')
            self.assertEqual(env['FILM_REQUIRE_GPU'], 'both' if profile == 'hyperv' else 'gl')
        if profile == 'hyperv':
            self.assertEqual(env['GALLIUM_DRIVER'], 'd3d12')
            self.assertIn('/usr/lib/wsl/lib', env['LD_LIBRARY_PATH'].split(':'))
        if profile == 'dri':
            self.assertEqual(list(map(str, service['group_add'])), ['990'])
        if profile in ('dri', 'hyperv'):
            node = '/dev/dxg' if profile == 'hyperv' else '/dev/dri/renderD128'
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0]['source'], node)
            self.assertEqual(devices[0]['target'], node)
            self.assertEqual(devices[0]['permissions'], 'rw')
        else:
            self.assertFalse(devices)
        if profile == 'nvidia':
            self.assertEqual(len(gpus), 1)
            self.assertEqual(gpus[0]['driver'], 'nvidia')
            self.assertEqual(gpus[0]['count'], 1)
            self.assertIn('gpu', gpus[0]['capabilities'])
            self.assertIn('graphics', env['NVIDIA_DRIVER_CAPABILITIES'].split(','))
        else:
            self.assertFalse(gpus)

    def test_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'private data').mkdir()
            (folder / 'video exports').mkdir()
            for profile in ('cpu', 'dri', 'hyperv', 'nvidia'):
                for lan in (False, True):
                    with self.subTest(profile=profile, lan=lan):
                        opts = {'FILM_RENDER_GID': '990'} if profile == 'dri' else {}
                        if lan:
                            opts.update(FILM_HOST='192.168.1.50', FILM_PORT='8765',
                                        FILM_LAN='1', FILM_UID='1199', FILM_GID='1198')
                        service = self.config(profile, folder, **opts)
                        self.check_access(service, profile, folder, lan)
                        self.check_gpu(service, profile)


if __name__ == '__main__':
    unittest.main()
