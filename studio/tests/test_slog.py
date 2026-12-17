import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import slog


class PinokioLogTests(unittest.TestCase):
    def tearDown(self):
        for handler in list(slog._logger.handlers):
            handler.close()
        slog._logger.handlers.clear()
        slog._READY = False

    def test_console_text_drops_the_pinokio_abort_token(self):
        raw = "httpx.ConnectError: All connection attempts failed"
        safe = slog.pinokio_safe(raw)
        self.assertNotRegex(safe, r"(?i)error:")
        self.assertIn("ConnectError.", safe)
        self.assertEqual(slog.pinokio_safe("ERROR | still fine"), "ERROR | still fine")

    def test_startup_traceback_stays_in_the_file_and_off_the_terminal(self):
        with tempfile.TemporaryDirectory() as temp:
            stdout = io.StringIO()
            old = sys.stdout
            sys.stdout = stdout
            try:
                slog.setup(Path(temp))
                try:
                    raise ConnectionError("All connection attempts failed")
                except ConnectionError as exc:
                    slog.warn("comfy not reachable yet", kind=type(exc).__name__)
                    slog.exception("startup Comfy queue peek failed", exc, console=False)
            finally:
                sys.stdout = old
                for handler in list(slog._logger.handlers):
                    handler.close()
            shown = stdout.getvalue()
            self.assertIn("comfy not reachable yet", shown)
            self.assertNotIn("startup Comfy queue peek failed", shown)
            self.assertNotRegex(shown, r"(?i)error:")
            logged = (Path(temp) / "errors.log").read_text(encoding="utf-8")
            self.assertIn("ConnectionError: All connection attempts failed", logged)
            self.assertIn("startup Comfy queue peek failed", logged)


if __name__ == "__main__":
    unittest.main()
