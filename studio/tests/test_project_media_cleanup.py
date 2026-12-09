import json
import tempfile
import unittest
from pathlib import Path
from lib.project_media_cleanup import collect


class ProjectMediaCleanupTests(unittest.TestCase):
    def test_shared_asset_survives_until_last_project_is_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = root / 'music_projects/files'
            files.mkdir(parents=True)
            media = files / ('a' * 64 + '.wav')
            media.write_bytes(b'song')
            other = root / 'music_projects/other.json'
            other.write_text(json.dumps({'song': {'file_id': media.name}}))
            removed = {'song': {'file_id': media.name}}
            self.assertEqual(collect(root, removed=removed, min_age=0)['files'], 0)
            self.assertTrue(media.exists())
            other.unlink()
            self.assertEqual(collect(root, removed=removed, min_age=0)['files'], 1)
            self.assertFalse(media.exists())

    def test_unrelated_and_job_derived_inputs_stay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'ref_audio'
            folder.mkdir()
            jid = '12345678-1234-1234-1234-123456789abc'
            (folder / f'h3_studio_{jid}_tail.wav').write_bytes(b'live')
            (folder / 'unrelated.wav').write_bytes(b'keep')
            (root / 'jobs.json').write_text(json.dumps([{'id': jid}]))
            result = collect(root, removed={'file': f'h3_studio_{jid}_tail.wav'}, min_age=0)
            self.assertEqual(result['files'], 0)
            self.assertEqual(len(list(folder.iterdir())), 2)

    def test_active_worker_and_bad_project_are_protected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'music_stems' / ('a' * 24)
            folder.mkdir(parents=True)
            (folder / 'status.json').write_text('{"status":"running"}')
            wav = folder / 'vocals.wav'
            wav.write_bytes(b'keep')
            self.assertEqual(collect(root, sweep=True, min_age=0)['files'], 0)
            (folder / 'status.json').write_text('{"status":"done"}')
            (root / 'jobs.json').write_text('{broken')
            self.assertTrue(collect(root, sweep=True, min_age=0)['errors'])
            self.assertTrue(wav.exists())

    def test_collection_only_considers_deleted_projects_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'ref_videos'
            folder.mkdir()
            (folder / 'owned.mp4').write_bytes(b'owned')
            (folder / 'other.mp4').write_bytes(b'other')
            result = collect(root, removed={'video':'owned.mp4'}, min_age=0)
            self.assertEqual(result['files'], 1)
            self.assertTrue((folder / 'other.mp4').exists())
