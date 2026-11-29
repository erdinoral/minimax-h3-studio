import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lib.single_instance import acquire


class SingleInstanceTest(unittest.TestCase):
    def test_different_ports_cannot_own_same_data_and_exit_releases_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "studio.instance.lock"
            owner = acquire(path)
            code = "from lib.single_instance import acquire; acquire(__import__('sys').argv[1])"
            env = dict(os.environ, STUDIO_PORT="42004")
            try:
                blocked = subprocess.run([sys.executable, "-c", code, str(path)],
                                         env=env, capture_output=True)
                self.assertNotEqual(blocked.returncode, 0)
            finally:
                owner.close()
            released = subprocess.run([sys.executable, "-c", code, str(path)],
                                      env=env, capture_output=True)
            self.assertEqual(released.returncode, 0, released.stderr.decode())
            with acquire(path):
                pass

    def test_separate_data_directories_are_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            with acquire(Path(folder) / "one"), acquire(Path(folder) / "two"):
                pass
