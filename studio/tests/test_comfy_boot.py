import sys
import tempfile
import unittest
from pathlib import Path
import importlib.util


def _load_comfy_boot():
    path = Path(__file__).resolve().parents[2] / "comfy_boot.py"
    spec = importlib.util.spec_from_file_location("comfy_boot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ComfyBootPathTests(unittest.TestCase):
    def test_boot_does_not_put_studio_on_sys_path(self):
        text = (Path(__file__).resolve().parents[2] / "comfy_boot.py").read_text(encoding="utf-8")
        self.assertNotIn('sys.path.insert(0, str(app_dir.parent / "studio"))', text)
        self.assertNotIn('sys.path.insert(0, str(root / "studio"))', text)
        self.assertIn("prefer_comfy_server", text)
        self.assertIn("load_accelerator_setup", text)

    def test_repo_root_has_no_server_py_shadow(self):
        root = Path(__file__).resolve().parents[2]
        self.assertFalse((root / "server.py").exists(), "root server.py shadows Comfy PromptServer")


class ComfyBootPreferServerTests(unittest.TestCase):
    def test_drops_cached_empty_or_studio_server(self):
        boot = _load_comfy_boot()
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            app.mkdir()
            comfy_server = app / "server.py"
            comfy_server.write_text("class PromptServer:\n    pass\n", encoding="utf-8")
            fake = type(sys)("server")
            fake.__file__ = str(Path(tmp) / "server.py")
            sys.modules["server"] = fake
            try:
                boot.prefer_comfy_server(app)
                self.assertNotIn("server", sys.modules)
                self.assertEqual(sys.path[0], str(app.resolve()))
            finally:
                sys.modules.pop("server", None)

    def test_keeps_comfy_server_cache(self):
        boot = _load_comfy_boot()
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            app.mkdir()
            (app / "server.py").write_text("class PromptServer:\n    pass\n", encoding="utf-8")
            good = type(sys)("server")
            good.__file__ = str(app / "server.py")
            good.PromptServer = object
            sys.modules["server"] = good
            try:
                boot.prefer_comfy_server(app)
                self.assertIs(sys.modules["server"], good)
            finally:
                sys.modules.pop("server", None)


class ComfyBootManagerSkipTests(unittest.TestCase):
    def test_manager_is_renamed_not_deleted_and_restored(self):
        boot = _load_comfy_boot()
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            manager = custom / boot.MANAGER_NAME
            manager.mkdir(parents=True)
            (manager / "__init__.py").write_text("# manager", encoding="utf-8")
            disabled = boot.disable_manager_for_session(custom)
            self.assertIsNotNone(disabled)
            self.assertFalse(manager.exists())
            self.assertTrue(disabled.is_dir())
            self.assertTrue((disabled / "__init__.py").is_file())
            boot.restore_manager(disabled)
            self.assertTrue(manager.is_dir())
            self.assertFalse(disabled.exists())
            self.assertTrue((manager / "__init__.py").is_file())

    def test_already_disabled_manager_is_kept_and_restorable(self):
        boot = _load_comfy_boot()
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            disabled = custom / boot.MANAGER_DISABLED
            disabled.mkdir(parents=True)
            (disabled / "prestartup_script.py").write_text("pass", encoding="utf-8")
            path = boot.disable_manager_for_session(custom)
            self.assertEqual(path, disabled)
            self.assertTrue(disabled.is_dir())
            boot.restore_manager(path)
            self.assertTrue((custom / boot.MANAGER_NAME).is_dir())
            self.assertFalse(disabled.exists())

    def test_missing_manager_is_a_noop(self):
        boot = _load_comfy_boot()
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            custom.mkdir()
            self.assertIsNone(boot.disable_manager_for_session(custom))
            boot.restore_manager(None)


class ComfyBootWeightReadRetryTests(unittest.TestCase):
    def test_boot_installs_retry_before_comfy_starts(self):
        text = (Path(__file__).resolve().parents[2] / "comfy_boot.py").read_text(encoding="utf-8")
        self.assertIn("install_weight_read_retry()", text)
        self.assertLess(text.index("install_weight_read_retry()"), text.index("runpy.run_path"))
        install = text.split("def install_weight_read_retry()", 1)[1].split("def main()", 1)[0]
        self.assertIn("comfy_aimdo.control", install)
        self.assertNotIn("import comfy_aimdo.host_buffer", install)

    def test_transient_reader_failure_is_retried_then_succeeds(self):
        boot = _load_comfy_boot()
        calls = {"n": 0}

        def read():
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("hostbuf_file_reader_read failed")
            return "ok"

        boot.time.sleep = lambda _seconds: None
        self.assertEqual(boot._retry_weight_read(read), "ok")
        self.assertEqual(calls["n"], 3)

    def test_other_runtime_errors_are_not_retried(self):
        boot = _load_comfy_boot()
        calls = {"n": 0}

        def read():
            calls["n"] += 1
            raise RuntimeError("CUDA out of memory")

        with self.assertRaises(RuntimeError):
            boot._retry_weight_read(read)
        self.assertEqual(calls["n"], 1)

    def test_wrapper_retries_both_aimdo_read_paths(self):
        boot = _load_comfy_boot()
        boot.time.sleep = lambda _seconds: None
        module = type(sys)("comfy_aimdo.host_buffer")
        state = {"device": 0, "slice": 0}

        def read_file_to_device(*_args, **_kwargs):
            state["device"] += 1
            if state["device"] == 1:
                raise RuntimeError("hostbuf_file_reader_read failed")
            return "device"

        class HostBuffer:
            def read_file_slice(self, *_args, **_kwargs):
                state["slice"] += 1
                if state["slice"] == 1:
                    raise RuntimeError("HostBuffer.read_file_slice failed")
                return "slice"

        module.read_file_to_device = read_file_to_device
        module.HostBuffer = HostBuffer
        module.lib = object()
        package = type(sys)("comfy_aimdo")
        control = type(sys)("comfy_aimdo.control")
        control.init = lambda *args, **kwargs: True
        previous = {
            name: sys.modules.get(name)
            for name in ("comfy_aimdo", "comfy_aimdo.host_buffer", "comfy_aimdo.control")
        }
        sys.modules["comfy_aimdo"] = package
        sys.modules["comfy_aimdo.host_buffer"] = module
        sys.modules["comfy_aimdo.control"] = control
        try:
            self.assertTrue(boot.install_weight_read_retry())
            self.assertEqual(module.read_file_to_device(None, 0, 1, 0, 0, 0), "device")
            self.assertEqual(module.HostBuffer().read_file_slice(None, 0, 1), "slice")
            self.assertEqual(state, {"device": 2, "slice": 2})
            self.assertTrue(boot.install_weight_read_retry())
            self.assertEqual(module.read_file_to_device(None, 0, 1, 0, 0, 0), "device")
            self.assertEqual(state["device"], 3)
        finally:
            for name, value in previous.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value

    def test_retry_waits_until_aimdo_init(self):
        boot = _load_comfy_boot()
        boot.time.sleep = lambda _seconds: None
        module = type(sys)("comfy_aimdo.host_buffer")
        module.lib = None
        module.read_file_to_device = lambda *_args, **_kwargs: "device"

        class HostBuffer:
            def read_file_slice(self, *_args, **_kwargs):
                return "slice"

        module.HostBuffer = HostBuffer
        package = type(sys)("comfy_aimdo")
        control = type(sys)("comfy_aimdo.control")
        control.lib = None

        def init(*_args, **_kwargs):
            control.lib = object()
            return True

        control.init = init
        previous = {
            name: sys.modules.get(name)
            for name in ("comfy_aimdo", "comfy_aimdo.host_buffer", "comfy_aimdo.control")
        }
        sys.modules["comfy_aimdo"] = package
        sys.modules["comfy_aimdo.control"] = control
        sys.modules["comfy_aimdo.host_buffer"] = module
        try:
            self.assertTrue(boot.install_weight_read_retry())
            self.assertFalse(getattr(module.read_file_to_device, "_h3_weight_read_retry", False))
            self.assertIsNone(module.lib)
            self.assertTrue(control.init())
            self.assertIs(module.lib, control.lib)
            self.assertTrue(getattr(module.read_file_to_device, "_h3_weight_read_retry", False))
        finally:
            for name, value in previous.items():
                if value is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = value

    def test_four_failed_reads_still_raise(self):
        boot = _load_comfy_boot()
        boot.time.sleep = lambda _seconds: None
        calls = {"n": 0}

        def read():
            calls["n"] += 1
            raise RuntimeError("hostbuf_file_reader_read failed")

        with self.assertRaises(RuntimeError):
            boot._retry_weight_read(read)
        self.assertEqual(calls["n"], 4)


class StudioStartupDeferTests(unittest.TestCase):
    def test_startup_schedules_housekeeping_in_background(self):
        source = (Path(__file__).resolve().parents[1] / "server.py").read_text(encoding="utf-8")
        self.assertIn("async def _startup_housekeeping", source)
        self.assertIn('asyncio.create_task(_startup_housekeeping(), name="h3-startup-housekeeping")', source)
        critical = source.split("async def startup()", 1)[1].split("@app.on_event(\"shutdown\")", 1)[0]
        self.assertNotIn("_archive_job_to_gallery", critical)
        self.assertNotIn("_sweep_orphaned_media()", critical)
        self.assertNotIn("await llm.probe()", critical)
        house = source.split("async def _startup_housekeeping", 1)[1].split("@app.on_event(\"startup\")", 1)[0]
        self.assertIn("_archive_job_to_gallery", house)
        self.assertIn("_sweep_orphaned_media()", house)
        self.assertIn("await llm.probe()", house)


if __name__ == "__main__":
    unittest.main()
