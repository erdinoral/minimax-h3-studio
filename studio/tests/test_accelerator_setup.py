import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import accelerator_setup as setup


class AcceleratorSetupTests(unittest.TestCase):
    def test_sage_wheel_matches_the_torch_install_targets(self):
        self.assertEqual(setup.sage_wheel("Windows", "AMD64", "8.6", "NVIDIA GeForce RTX 3060"), setup.WIN_SAGE_WHEEL)
        self.assertEqual(setup.sage_wheel("Windows", "AMD64", "7.5", "NVIDIA GeForce RTX 2060"), setup.WIN_SAGE_WHEEL)
        self.assertIsNone(setup.sage_wheel("Windows", "AMD64", "7.5", "NVIDIA GeForce GTX 1660"))
        self.assertIsNone(setup.sage_wheel("Windows", "AMD64", "6.1", "NVIDIA GeForce GTX 1080"))
        self.assertEqual(setup.sage_wheel("Linux", "x86_64", "12.0", "NVIDIA RTX 5090"), setup.LINUX_SAGE_WHEEL)
        self.assertEqual(setup.sage_wheel("Linux", "aarch64", "12.1", "NVIDIA GB10"), setup.ARM_SAGE_WHEEL)
        self.assertIsNone(setup.sage_wheel("Darwin", "arm64", "0", "Apple"))

    def test_existing_spectrum_node_is_not_downloaded_again(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "ComfyUI-Spectrum-MiniMax-H3"
            dest.mkdir()
            (dest / "__init__.py").write_text("# node", encoding="utf-8")
            calls = []
            self.assertFalse(setup.ensure_spectrum(Path(temp), run=lambda *args, **kwargs: calls.append(args)))
        self.assertEqual(calls, [])

    def test_missing_spectrum_node_is_cloned_at_the_pinned_revision(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def run(command, check, timeout):
                if command[0:2] == ["git", "clone"]:
                    dest = Path(command[-1])
                    dest.mkdir()
                    (dest / "__init__.py").write_text("# node", encoding="utf-8")
                return None

            self.assertTrue(setup.ensure_spectrum(root, run=run))
            self.assertTrue((root / "ComfyUI-Spectrum-MiniMax-H3" / "__init__.py").is_file())

    def test_missing_sage_package_downloads_the_matching_wheel(self):
        commands = []

        def run(command, check, timeout):
            commands.append(command)
            return None

        with patch.object(setup.importlib.util, "find_spec", return_value=None), \
                patch.object(setup.shutil, "which", return_value=None), \
                patch.object(setup.platform, "system", return_value="Windows"), \
                patch.object(setup.platform, "machine", return_value="AMD64"):
            self.assertTrue(setup.ensure_sage(run, ("NVIDIA GeForce RTX 3060", "8.6")))
        self.assertEqual(commands[0][0], sys.executable)
        self.assertIn(setup.WIN_SAGE_WHEEL, commands[0])

    def test_installed_sage_package_is_left_alone(self):
        with patch.object(setup.importlib.util, "find_spec", return_value=object()):
            self.assertFalse(setup.ensure_sage(lambda *args, **kwargs: self.fail("downloaded"), ("RTX 3060", "8.6")))

    def test_download_failure_does_not_raise(self):
        def boom(*args, **kwargs):
            raise OSError("offline")

        with tempfile.TemporaryDirectory() as temp, \
                patch.object(setup.importlib.util, "find_spec", return_value=object()):
            setup.ensure_default_accelerators(Path(temp), run=boom, gpu=("RTX 3060", "8.6"))


if __name__ == "__main__":
    unittest.main()
