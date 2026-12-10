import unittest
from unittest.mock import AsyncMock, patch, MagicMock
from lib.comfy import ComfyClient


class CancelSubmissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_before_submission_never_queues_a_graph(self):
        client = ComfyClient('http://comfy')
        client.queue_prompt = AsyncMock()
        self.assertIsNone(await client.queue_job({'status': 'cancelled'}, {}))
        client.queue_prompt.assert_not_awaited()

    async def test_stop_during_submission_cancels_the_late_prompt_id(self):
        client = ComfyClient('http://comfy')
        job = {'status': 'running'}
        async def submitted(*args, **kwargs):
            job['status'] = 'cancelled'
            return 'old-prompt'
        client.queue_prompt = AsyncMock(side_effect=submitted)
        client.cancel_prompt = AsyncMock()
        self.assertIsNone(await client.queue_job(job, {}, render_control_token='token'))
        client.cancel_prompt.assert_awaited_once_with('old-prompt')
        self.assertEqual(job['prompt_id'], 'old-prompt')
        self.assertEqual(job['status'], 'cancelled')

    async def test_normal_submission_keeps_its_id_and_does_not_interrupt(self):
        client = ComfyClient('http://comfy')
        client.queue_prompt = AsyncMock(return_value='new-prompt')
        client.cancel_prompt = AsyncMock()
        job = {'status': 'running'}
        self.assertEqual(await client.queue_job(job, {}), 'new-prompt')
        client.cancel_prompt.assert_not_awaited()

    async def test_server_error_frees_memory_then_retries(self):
        client = ComfyClient('http://comfy')
        client.free_memory = AsyncMock()
        crashed = MagicMock(status_code=500, text='500 Internal Server Error Server got itself in trouble')
        accepted = MagicMock(status_code=200)
        accepted.json.return_value = {'prompt_id': 'again'}
        http = AsyncMock()
        http.post.side_effect = [crashed, accepted]
        with patch('lib.comfy.httpx.AsyncClient') as factory, patch('lib.comfy.asyncio.sleep', new_callable=AsyncMock):
            factory.return_value.__aenter__.return_value = http
            self.assertEqual(await client.queue_prompt({'1': {}}), 'again')
        client.free_memory.assert_awaited_once()
        self.assertEqual(http.post.await_count, 2)

    async def test_rejected_prompt_is_not_retried(self):
        client = ComfyClient('http://comfy')
        client.free_memory = AsyncMock()
        http = AsyncMock()
        http.post.return_value = MagicMock(status_code=400, text='missing source.png')
        with patch('lib.comfy.httpx.AsyncClient') as factory, patch('lib.comfy.asyncio.sleep', new_callable=AsyncMock):
            factory.return_value.__aenter__.return_value = http
            with self.assertRaises(RuntimeError) as caught:
                await client.queue_prompt({})
        self.assertIn('missing source.png', str(caught.exception))
        self.assertEqual(http.post.await_count, 1)
        client.free_memory.assert_not_awaited()

    def test_a_new_cut_releases_the_gpu_and_a_continue_keeps_it(self):
        import server
        self.assertFalse(server._keeps_loaded_weights({'mode': 't2v'}))
        self.assertFalse(server._keeps_loaded_weights({'mode': 't2v', 'continue_from': 'parent'}))
        self.assertTrue(server._keeps_loaded_weights({'mode': 'continue'}))
        self.assertTrue(server._keeps_loaded_weights({'mode': 'devam'}))
        self.assertTrue(server._keeps_loaded_weights({'mode': 'face_continue'}))
        self.assertTrue(server._keeps_loaded_weights({'mode': 't2v', 'continuum_prefix_chunks': 2}))
        self.assertFalse(server._keeps_loaded_weights({'mode': 't2v', 'continuum_prefix_chunks': 0}))

    async def test_cancel_never_sends_a_global_interrupt(self):
        client = ComfyClient('http://comfy')
        http = AsyncMock()
        http.post.return_value = MagicMock()
        with patch('lib.comfy.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value = http
            await client.cancel_prompt('old-prompt')
        self.assertEqual(http.post.await_args_list[0].kwargs['json'], {'delete': ['old-prompt']})
        self.assertEqual(http.post.await_args_list[1].kwargs['json'], {'prompt_id': 'old-prompt'})
