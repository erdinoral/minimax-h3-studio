import copy
import asyncio
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from unittest.mock import AsyncMock

import torch
import server
from lib import continuum, decode_recovery

spec = importlib.util.spec_from_file_location('checkpoint_under_test',
    Path(__file__).resolve().parents[1] / 'comfy_nodes/h3_studio_render_control/checkpoint.py')
checkpoint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checkpoint)


def job():
    return dict(id='test-job', status='error', mode='continuum', prompt='one',
        continuum_prompts=['one', 'two'], continuum_run='test-run', duration=5,
        continuum_chunk_seconds=5, continuum_predecode_unload=True,
        width=768, height=1344, seed=42, steps=20, h3_models={})


class CheckpointTests(unittest.TestCase):
    def test_round_trip_preserves_both_streams_metadata_dtype_and_none(self):
        tensor = torch.arange(16, dtype=torch.float16).reshape(1, 4, 4)
        video = [{'samples': tensor, 'alias': tensor, 'shape': (3, 4), 'label': 'original'}, None]
        audio = [{'samples': torch.ones(1, 2, 3, dtype=torch.float32)}]
        plan = {'chunks': [{'trim': 3}], 'fps': 24}
        with tempfile.TemporaryDirectory() as root:
            checkpoint.save(root, 'job', video, audio, plan, {'video_vae': 'same'})
            restored_video, restored_audio, restored_plan = checkpoint.load(root, 'job')
            self.assertEqual(restored_plan, plan)
            self.assertEqual(restored_video[0]['shape'], (3, 4))
            self.assertIsNone(restored_video[1])
            self.assertEqual(restored_video[0]['samples'].dtype, torch.float16)
            self.assertTrue(torch.equal(restored_video[0]['samples'], tensor))
            self.assertTrue(torch.equal(restored_video[0]['alias'], tensor))
            self.assertTrue(torch.equal(restored_audio[0]['samples'], audio[0]['samples']))

    def test_interrupted_save_never_publishes_a_complete_manifest(self):
        calls = []
        def interrupt():
            calls.append(True)
            if len(calls) == 2:
                raise RuntimeError('interrupted before second stream')
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                checkpoint.save(root, 'job', [{'samples': torch.ones(1)}],
                    [{'samples': torch.ones(1)}], {}, {}, interrupt)
            self.assertFalse((Path(root) / 'job/manifest.json').exists())
            self.assertFalse(decode_recovery.available({'id': 'job', 'decode_checkpoint_root': root}))

    def test_corrupt_payload_cannot_be_used_to_decode(self):
        with tempfile.TemporaryDirectory() as root:
            checkpoint.save(root, 'job', [{'samples': torch.ones(1)}], [], {}, {})
            path = Path(root) / 'job/video-000.safetensors'
            data = bytearray(path.read_bytes()); data[-1] ^= 1; path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, 'checksum'):
                checkpoint.load(root, 'job')

    def test_manifest_and_identifier_cannot_escape_checkpoint_directory(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                checkpoint.directory(root, '../other')
            checkpoint.save(root, 'job', [{'samples': torch.ones(1)}], [], {}, {})
            path = Path(root) / 'job/manifest.json'
            data = json.loads(path.read_text()); data['video'][0]['file'] = '../other'
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'filename'):
                checkpoint.load(root, 'job')


class ProtectedGraphTests(unittest.TestCase):
    def test_quality_tiled_decode_is_protected_after_refinement(self):
        original_job = job()
        with patch('lib.comfy.apply_spectrum', side_effect=lambda g, **kw: g):
            graph = continuum.build(original_job)
        graph['c_video']['class_type'] = 'VAEDecodeTiled'
        graph['c_video']['inputs'].update(tile_size=512, overlap=64,
                                        temporal_size=32, temporal_overlap=8)
        graph['c_video']['inputs']['samples'] = ['studio_quality_refine', 0]
        graph['c_audio']['inputs']['samples'] = ['studio_quality_refine', 1]
        graph = decode_recovery.protect(graph, original_job)
        self.assertEqual(graph['c_checkpoint']['inputs']['video'], ['studio_quality_refine', 0])
        self.assertEqual(graph['c_checkpoint']['inputs']['audio'], ['studio_quality_refine', 1])
        self.assertEqual(graph['c_video']['class_type'], 'H3DecodeCacheHelper')
        self.assertEqual(graph['c_finish']['inputs']['buffer_backend'], 'Disk-backed')

    def test_checkpoint_precedes_decode_without_touching_sampler_or_creating_cycles(self):
        original_job = job()
        with patch('lib.comfy.apply_spectrum', side_effect=lambda g, **kw: g):
            graph = continuum.build(original_job)
        sampler = copy.deepcopy(graph['c_sample'])
        graph = decode_recovery.protect(graph, original_job)
        self.assertEqual(graph['c_sample'], sampler)
        self.assertEqual(graph['c_checkpoint']['inputs']['video'], ['c_sample', 0])
        self.assertEqual(graph['c_checkpoint']['inputs']['audio'], ['c_sample', 1])
        self.assertEqual(graph['c_video']['inputs']['video_samples'], ['c_checkpoint', 0])
        self.assertEqual(graph['c_video']['inputs']['audio_samples'], ['c_checkpoint', 1])
        self.assertEqual(graph['c_finish']['inputs']['buffer_backend'], 'Disk-backed')
        visited = set()
        def visit(key, active):
            self.assertNotIn(key, active)
            if key in visited:
                return
            for v in graph[key]['inputs'].values():
                if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and v[0] in graph:
                    visit(v[0], active | {key})
            visited.add(key)
        visit('92', set())

    def test_decode_retry_has_no_sampler_and_uses_recorded_decoder_names(self):
        with tempfile.TemporaryDirectory() as root:
            source = job(); source['decode_checkpoint_root'] = root
            metadata = {'video_vae': 'recorded-video', 'audio_vae': 'recorded-audio',
                        'fps': 24, 'assembly': {'exact_total_duration': True}}
            checkpoint.save(root, source['id'], [{'samples': torch.ones(1)}], [], {}, metadata)
            before = (source['seed'], source['steps'], source['width'], source['height'])
            server._reset_job_for_retry(source)
            self.assertTrue(source['decode_only'])
            self.assertEqual(before, (source['seed'], source['steps'], source['width'], source['height']))
            source.setdefault('decode_checkpoint_id', source['id'])
            graph = decode_recovery.build(source)
            self.assertEqual(graph['11']['inputs']['vae_name'], 'recorded-video')
            self.assertEqual(graph['24']['inputs']['vae_name'], 'recorded-audio')
            kinds = {n['class_type'] for n in graph.values()}
            self.assertFalse(any('Sampler' in kind for kind in kinds))
            self.assertNotIn('UNETLoader', kinds)
            self.assertNotIn('CLIPLoader', kinds)

    def test_missing_checkpoint_on_decode_retry_does_not_fall_back_to_sampling(self):
        source = job(); source['decode_only'] = True
        with patch.object(decode_recovery, 'available', return_value=False):
            with self.assertRaises(server.HTTPException) as error:
                server._reset_job_for_retry(source)
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(source['status'], 'error')

    def test_full_root_retry_discards_stale_spectrum_graph_but_keeps_settings(self):
        source = job(); source['continuum_base_graph'] = {'old': {'class_type': 'SpectrumApplyMiniMaxH3'}}
        old_run = source['continuum_run']
        with patch.object(decode_recovery, 'available', return_value=False):
            server._reset_job_for_retry(source)
        self.assertNotIn('continuum_base_graph', source)
        self.assertNotEqual(source['continuum_run'], old_run)
        self.assertEqual(source['steps'], 20)


class BackendWatchTests(unittest.TestCase):
    def test_a_temporary_outage_and_a_slow_live_backend_are_not_crashes(self):
        watch = decode_recovery.BackendWatch()
        self.assertFalse(watch.observe(False, 0))
        self.assertFalse(watch.observe(False, 20))
        self.assertFalse(watch.observe(True, 25))
        self.assertFalse(watch.observe(True, 10000))
        self.assertFalse(watch.observe(False, 10001))
        self.assertTrue(watch.observe(False, 10031))


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_decode_retry_does_not_require_the_original_sampling_parent(self):
        source = job(); source['continue_from'] = 'missing-parent'
        with patch.object(server, '_jobs', [source]), patch.object(server, '_lock', asyncio.Lock()), \
             patch.object(server, '_save_jobs'), \
             patch.object(server.comfy, 'healthy', new_callable=AsyncMock, return_value=True), \
             patch.object(server, '_free_llm_for_production', new_callable=AsyncMock), \
             patch.object(decode_recovery, 'available', return_value=True):
            result = await server.retry_job(source['id'])
        self.assertTrue(result['decode_only'])
        self.assertEqual(result['status'], 'queued')

    async def test_unreachable_backend_raises_instead_of_waiting_forever(self):
        source = job()
        source.update(_reattach=True, prompt_id='old-prompt', status='queued')
        watch = decode_recovery.BackendWatch(grace=0)
        with patch.object(server, '_save_jobs'), patch.object(server, '_save_jobs_throttled'), \
             patch.object(server, '_sync_render_pause', new_callable=AsyncMock), \
             patch.object(server.comfy, 'watch_prompt', new_callable=AsyncMock), \
             patch.object(server.comfy, 'history', new_callable=AsyncMock, side_effect=OSError('connection refused')), \
             patch.object(server.comfy, 'healthy', new_callable=AsyncMock, return_value=False), \
             patch.object(decode_recovery, 'BackendWatch', return_value=watch):
            with self.assertRaisesRegex(RuntimeError, 'backend is unavailable'):
                await server._run_job_impl(source)

    async def test_loading_old_saved_root_rebuilds_without_spectrum_prefix_state(self):
        with tempfile.TemporaryDirectory() as root:
            save_id = 'a' * 12
            source = job()
            source['continuum_base_graph'] = {'old': {'class_type': 'SpectrumApplyMiniMaxH3'}}
            path = Path(root) / (save_id + '.json')
            path.write_text(json.dumps({'jobs': [source], 'name': 'saved'}))
            jobs = []
            with patch.object(server, 'QUEUE_SAVES', Path(root)), \
                 patch.object(server, '_jobs', jobs), patch.object(server, '_lock', asyncio.Lock()), \
                 patch.object(server, '_save_jobs'), \
                 patch.object(server, '_free_llm_for_production', new_callable=AsyncMock):
                result = await server.load_queue_save(save_id)
            self.assertEqual(result['count'], 1)
            self.assertNotEqual(jobs[0]['id'], source['id'])
            self.assertNotIn('continuum_base_graph', jobs[0])
            self.assertEqual(jobs[0]['continuum_prompts'], source['continuum_prompts'])
            self.assertEqual(jobs[0]['seed'], source['seed'])


if __name__ == '__main__':
    unittest.main()
