"""Song routing must retain the scene clock and native Continuum path."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import server


class SongQueueTests(unittest.IsolatedAsyncioTestCase):
    async def queue_song(self, optional):
        with tempfile.TemporaryDirectory() as folder:
            audio = 'h3_voice_song_55_70.wav'
            (Path(folder) / audio).write_bytes(b'uploaded audio')
            response = SimpleNamespace(is_success=True, json=lambda: {
                server.continuum.SAMPLER: {'input': {'optional': optional}}})
            client = AsyncMock()
            client.__aenter__.return_value.get.return_value = response
            body = server.GenerateBody(prompt='The performer sings.', mode='ref',
                continuation_method='continuum', continuum_segment_prompts=['Sings.', 'Keeps singing.', 'Ends phrase.'],
                scene_audio_file=audio, scene_audio_mode='reference', duration=5, quality='480',
                steps=8, asset_auto_match=False, silent_audio=False,
                music_video={'song_name': 'Song.wav', 'start_sec': 55, 'duration_sec': 15,
                             'audio_file': audio, 'audio_offset': 0})
            with patch.object(server, 'REF_AUDIOS', Path(folder)), \
                 patch.object(server, '_jobs', []), patch.object(server, '_save_jobs'), \
                 patch.object(server, '_free_llm_for_production', new_callable=AsyncMock), \
                 patch.object(server.comfy, 'healthy', new_callable=AsyncMock, return_value=True), \
                 patch.object(server.httpx, 'AsyncClient', return_value=client):
                return await server.generate(body)

    async def test_singing_stays_native_and_retains_scene_song_interval(self):
        job = await self.queue_song({'driving_audio': ['AUDIO'], 'audio_vae': ['VAE']})
        self.assertEqual(job['mode'], 'continuum')
        self.assertEqual(len(job['continuum_prompts']), 3)
        self.assertEqual(job['music_video']['start_sec'], 55)
        self.assertEqual(job['music_video']['audio_offset'], 0)
        self.assertFalse(job['silent_audio'])
        self.assertNotIn('no singing lipsync', job['prompt'])
        self.assertEqual(job['scene_audio_file'], 'h3_voice_song_55_70.wav')

    async def test_older_continuum_cannot_silently_ignore_song_guidance(self):
        with self.assertRaises(server.HTTPException) as caught:
            await self.queue_song({})
        self.assertEqual(caught.exception.status_code, 409)


if __name__ == '__main__':
    unittest.main()
