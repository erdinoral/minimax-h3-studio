import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from lib.music_edit import export_sequence, probe


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg required')
class MusicEditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        clips = self.root / 'clips'
        clips.mkdir()
        self.jobs = []
        for i, color in enumerate(('red', 'blue')):
            p = clips / f'{i}.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c={color}:s=160x96:r=24:d=2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(p)], check=True)
            self.jobs.append({'id': str(i), 'status': 'done', 'local_path': str(p)})
        self.song_file = hashlib.sha256(b'test-song').hexdigest() + '.wav'
        folder = self.root / 'music_projects' / 'files'
        folder.mkdir(parents=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=5', str(folder / self.song_file)], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_export_trims_and_joins_video_with_one_audio_track(self):
        output, duration = export_sequence(self.root, self.jobs, self.song_file,
            [{'job_id': '0', 'start': 0, 'duration': 1.5, 'trim_in': .25}, {'job_id': '1', 'start': 1.5, 'duration': 1, 'trim_in': 0}], 'test')
        info = probe(output)
        self.assertAlmostEqual(duration, 2.5)
        self.assertAlmostEqual(float(info['format']['duration']), 2.5, delta=.1)
        self.assertEqual([s['codec_type'] for s in info['streams']], ['video', 'audio'])
        self.assertEqual(info['streams'][0]['width'], 160)
        raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-ss', '2', '-i', str(output), '-frames:v', '1', '-vf', 'scale=1:1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertGreater(raw[2], raw[0])  # Second selected take is blue, not a repeated first scene.

    def test_invalid_or_missing_media_is_rejected_before_rendering(self):
        for clips in ([{'job_id': '0', 'start': 1, 'duration': 1}],
                      [{'job_id': '0', 'start': 0, 'duration': 3}],
                      [{'job_id': 'missing', 'start': 0, 'duration': 1}],
                      [{'job_id': '0', 'start': 0, 'duration': float('nan')}], []):
            with self.assertRaises(ValueError):
                export_sequence(self.root, self.jobs, self.song_file, clips, 'bad')
        with self.assertRaises(ValueError):
            export_sequence(self.root, self.jobs, '../private.wav', [], 'bad')
