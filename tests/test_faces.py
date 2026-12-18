"""Thread policy tests. No model downloads or GPU required."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import faces


class ThreadPolicy(unittest.TestCase):
    def test_limits(self):
        with patch.object(os, 'sched_getaffinity', return_value=set(range(32))), \
                patch.object(faces, '_cpu_quotas', return_value=()), \
                patch.dict(os.environ, FILM_FACE_THREADS='0'):
            self.assertEqual(faces.face_threads(), 8)
            os.environ['FILM_FACE_THREADS'] = '16'
            self.assertEqual(faces.face_threads(), 16)
            with patch.object(os, 'sched_getaffinity', return_value={0, 3}):
                self.assertEqual(faces.face_threads(), 2)
            with patch.object(faces, '_cpu_quotas', return_value=(7, 3)):
                self.assertEqual(faces.face_threads(), 3)
            os.environ['FILM_FACE_THREADS'] = '1'
            self.assertEqual(faces.face_threads(), 1)
            for invalid in ['-1', 'abc']:
                os.environ['FILM_FACE_THREADS'] = invalid
                with self.assertRaises(ValueError):
                    faces.face_threads()

    def test_v2(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            membership = root/'membership'
            membership.write_text('0::/user.slice/app.scope\n')
            node = root/'user.slice/app.scope'
            node.mkdir(parents=True)
            (root/'cpu.max').write_text('max 100000')
            (node.parent/'cpu.max').write_text('250000 100000')
            (node/'cpu.max').write_text('400000 100000')
            self.assertCountEqual(faces._cpu_quotas(root, membership), [2, 4])
            membership.write_text('0::/\n')
            (root/'cpu.max').write_text('50000 100000')
            self.assertEqual(list(faces._cpu_quotas(root, membership)), [1])

    def test_v1(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            membership = root/'membership'
            membership.write_text('3:cpu,cpuacct:/workers/app\n5:memory:/other\n')
            node = root/'cpu,cpuacct/workers/app'
            node.mkdir(parents=True)
            (node.parent/'cpu.cfs_quota_us').write_text('-1')
            (node.parent/'cpu.cfs_period_us').write_text('100000')
            (node/'cpu.cfs_quota_us').write_text('300000')
            (node/'cpu.cfs_period_us').write_text('100000')
            self.assertEqual(list(faces._cpu_quotas(root, membership)), [3])


if __name__ == '__main__':
    unittest.main()
