import ast
import unittest
from pathlib import Path
from types import SimpleNamespace


class ProgressResetCompatibilityTests(unittest.TestCase):
    def test_new_and_legacy_core_arguments_are_forwarded_and_pause_handler_retained(self):
        source = Path(__file__).resolve().parents[1] / 'comfy_nodes/h3_studio_render_control/__init__.py'
        node = next(n for n in ast.parse(source.read_text(encoding='utf8')).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'reset_studio_progress')
        calls, handlers = [], []
        scope = {
            '_reset_progress_state': lambda *args, **kwargs: calls.append((args, kwargs)),
            'PromptServer': SimpleNamespace(instance=SimpleNamespace(prompt_queue=SimpleNamespace(
                get_current_queue=lambda: ([(0, 'prompt', {}, {'h3_studio_render_token': 'token'})], [])))),
            'StudioPauseProgress': lambda token, prompt: (token, prompt),
            'add_progress_handler': handlers.append,
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), scope)
        reset = scope['reset_studio_progress']
        reset('prompt', 'graph')
        reset('prompt', 'graph', 'client-id')
        reset('prompt', 'graph', client_id='client-id')
        self.assertEqual(calls, [(('prompt', 'graph'), {}),
                                 (('prompt', 'graph', 'client-id'), {}),
                                 (('prompt', 'graph'), {'client_id': 'client-id'})])
        self.assertEqual(handlers, [('token', 'graph')] * 3)

    def test_worker_guard_replaces_the_comfy_prompt_loop(self):
        import sys
        import types
        source = Path(__file__).resolve().parents[1] / 'comfy_nodes/h3_studio_render_control/worker_guard.py'
        spec = __import__('importlib.util', fromlist=['spec_from_file_location']).spec_from_file_location(
            'h3_worker_guard_test', source)
        guard = __import__('importlib.util', fromlist=['module_from_spec']).module_from_spec(spec)
        spec.loader.exec_module(guard)
        host = types.ModuleType('comfy_main_for_guard')
        host.prompt_worker_loop = lambda *args: None
        host.execution = host.comfy = host.args = host.product_tips = host.hook_breaker_ac10a0 = object()
        previous = sys.modules.get('__main__')
        sys.modules['__main__'] = host
        try:
            guard.install()
        finally:
            if previous is not None:
                sys.modules['__main__'] = previous
            else:
                sys.modules.pop('__main__', None)
        self.assertTrue(host._h3_worker_guard)
        self.assertIsNot(host.prompt_worker_loop, None)
        self.assertEqual(host.prompt_worker_loop.__name__, 'prompt_worker_loop')
