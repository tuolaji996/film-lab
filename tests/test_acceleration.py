"""Host selection and explicit GPU readiness policy. No hardware required."""
import argparse
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import capabilities
from deploy import docker_profile


def profile(gpu=None, gl=False, vulkan=False):
    env = {}
    params = argparse.Namespace(gpu=gpu, gl=gl, vulkan=vulkan)
    return docker_profile(params,env),env


class Profile(unittest.TestCase):
    def test_native_cpu_does_not_request_devices(self):
        self.assertEqual(profile(), ([], {}))

    @patch.object(Path,'is_char_device',return_value=True)
    @patch.object(Path,'is_file',return_value=True)
    @patch.object(Path,'is_dir',return_value=True)
    def test_hyperv(self, *_):
        files,env = profile('auto')
        self.assertEqual(files[-1], 'compose.hyperv.yaml')
        self.assertEqual(env, {'FILM_REQUIRE_GPU':'both','FILM_VULKAN':'1'})
        self.assertEqual(profile('hyperv'), profile(vulkan=True))
        self.assertEqual(profile(gl=True)[1], {'FILM_REQUIRE_GPU':'gl','FILM_VULKAN':'0'})

    @patch.object(Path,'is_char_device',return_value=False)
    def test_no_hardware(self, _):
        for mode in ('auto','hyperv','nvidia','dri'):
            with self.assertRaises(SystemExit):
                profile(mode)

    @patch.dict(os.environ, FILM_REQUIRE_GPU='both')
    @patch.object(capabilities,'capabilities')
    def test_missing_gpu_is_fatal(self, probe):
        probe.return_value={'modes':['fast']}
        with self.assertRaisesRegex(RuntimeError,'Required gl'):
            capabilities.verify_acceleration()

    @patch.dict(os.environ, FILM_REQUIRE_GPU='both')
    @patch.object(capabilities,'capabilities')
    @patch.object(subprocess,'run')
    def test_both_inference_checks_required(self, run, probe):
        probe.return_value={'modes':['gl','vk','fast'],'gpu':'Test renderer'}
        capabilities.verify_acceleration()
        self.assertEqual([c.args[0][-1] for c in run.call_args_list], ['gl','vk'])
        run.side_effect=subprocess.CalledProcessError(1,'vk')
        with self.assertRaises(subprocess.CalledProcessError):
            capabilities.verify_acceleration()


if __name__ == '__main__':
    unittest.main()
