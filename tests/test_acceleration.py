"""Host selection and explicit GPU readiness policy. No hardware required."""
import os
import subprocess
import unittest
from unittest.mock import patch

import capabilities


class Profile(unittest.TestCase):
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
