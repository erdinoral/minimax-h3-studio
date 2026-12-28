import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from lib import continuum
from lib.comfy import DEFAULT_MODELS

import server


def base_job(**extra):
    job = dict(id="mc", prompt="Dance", continuum_prompts=["Dance"] * 3, duration=5, width=864, height=480,
               steps=12, seed=7, h3_models=DEFAULT_MODELS, continuum_run="mc")
    job.update(extra)
    return job


class ContinuumVideoGraph(unittest.TestCase):
    def build(self, job):
        with patch("lib.comfy.apply_spectrum", side_effect=lambda g, **kwargs: g):
            return continuum.build(job)

    def test_reference_video_follows_the_timeline(self):
        graph = self.build(base_job(continuum_ref_video="mcont-a.mp4"))
        sample = graph["c_sample"]["inputs"]
        self.assertEqual(graph["c_video_in"], {"class_type": "LoadVideo", "inputs": {"file": "mcont-a.mp4"}})
        self.assertEqual(graph["c_video_frames"]["inputs"]["video"], ["c_video_in", 0])
        self.assertEqual(sample["reference_video_1"], ["c_video_frames", 0])
        self.assertEqual(sample["video_reference_mode"], "Follow Timeline")
        self.assertEqual(sample["video_reference_size"], "Match Output")

    def test_strong_tail_is_thirty_nine_frames_of_the_swapped_scene(self):
        graph = self.build(base_job(continuum_continuity="strong", continuum_ref_video="mcont-a.mp4"))
        self.assertEqual(graph["c_sample"]["inputs"]["continuity"], "Strong — 39 frames (Experimental)")

    def test_plain_continuum_has_no_video_input(self):
        graph = self.build(base_job())
        self.assertNotIn("c_video_in", graph)
        self.assertNotIn("reference_video_1", graph["c_sample"]["inputs"])

    def test_song_timeline_drives_sampling_and_unchanged_final_audio(self):
        graph = self.build(base_job(continuum_driving_audio='song-55-70.wav', silent_audio=False))
        self.assertEqual(graph['c_driving_audio']['inputs']['audio'], 'song-55-70.wav')
        self.assertEqual(graph['c_sample']['inputs']['driving_audio'], ['c_driving_audio', 0])
        self.assertEqual(graph['c_sample']['inputs']['audio_vae'], ['24', 0])
        self.assertEqual(graph['c_finish']['inputs']['driving_audio'], ['c_sample', 4])
        self.assertEqual(graph['c_sample']['inputs']['chunks'], 3)


class MotionContinuumEndpoint(unittest.TestCase):
    def queue(self, seconds, **body):
        generate = AsyncMock(side_effect=lambda run: {"id": "job1", "continuum_prompts": ["x"] * run.continuum_chunks})
        slices = []
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(server, "REF_VIDEOS", Path(tmp)), \
                patch.object(server, "_ref_video_path", return_value=Path(tmp) / "src.mp4"), \
                patch.object(server.motion_long, "probe_seconds", return_value=seconds), \
                patch.object(server.video_labels, "probe", return_value={"width": 1080, "height": 1920}), \
                patch.object(server.motion_long, "slice_reference",
                             side_effect=lambda src, out, start, sec: slices.append((start, sec)) or out), \
                patch.object(server.comfy, "upload_video", new_callable=AsyncMock, return_value="mcont-up.mp4"), \
                patch.object(server, "generate", generate):
            payload = {"prompt": "Dance", "ref_videos": ["src.mp4"], "join_method": "continuum"}
            payload.update(body)
            result = asyncio.run(server.motion_transfer_long(server.MotionTransferLongBody(**payload)))
        return result, generate.await_args.args[0], slices

    def test_one_native_run_with_five_second_chunks(self):
        result, run, slices = self.queue(15.0, v2v_role="face_swap", ref_images=["me.png"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["join_method"], "continuum")
        self.assertEqual((run.mode, run.continuation_method, run.duration, run.continuum_chunks),
                         ("v2v", "continuum", 5, 3))
        self.assertTrue(run.continuum_video_follow)
        self.assertEqual(run.ref_videos, ["mcont-up.mp4"])
        self.assertEqual(run.aspect, "9:16")
        self.assertEqual((run.v2v_role, run.ref_images, run.lane), ("face_swap", ["me.png"], "motion"))
        self.assertIsNone(run.swap_bindings)
        self.assertRegex(run._motion_original_audio, r"^mcont-[0-9a-f]{10}\.mp4$")
        self.assertNotEqual(run._motion_original_audio, "src.mp4")
        self.assertEqual(slices, [(0.0, 15.0)])
        self.assertEqual(run.continuum_continuity, "strong")

    def test_continuum_keeps_the_same_swap_bindings(self):
        bindings = [
            {"target_id": "f1", "target_label": "person on the left", "ref_name": "a.png"},
            {"target_id": "f2", "target_label": "person on the right", "ref_name": "b.png"},
        ]
        _, run, _ = self.queue(
            15.0, v2v_role="face_swap", ref_images=["a.png", "b.png"], swap_bindings=bindings,
        )
        self.assertEqual(run.swap_bindings, bindings)
        self.assertEqual(run.ref_images, ["a.png", "b.png"])

    def test_character_swap_locks_aspect_to_the_source_video(self):
        _, run, _ = self.queue(15.0, v2v_role="swap", ref_images=["hero.png"], aspect="16:9")
        self.assertEqual(run.aspect, "9:16")
        self.assertEqual((run.v2v_role, run.ref_images), ("swap", ["hero.png"]))

    def test_plain_motion_keeps_the_requested_aspect(self):
        _, run, _ = self.queue(15.0, aspect="16:9")
        self.assertEqual(run.aspect, "16:9")
        self.assertIsNone(run.v2v_role)

    def test_original_soundtrack_is_uploaded_for_the_mouth(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "mcont-up.mp4"
            source.write_bytes(b"video")

            def slice_reference(src, out, start, sec):
                out.write_bytes(b"slice")
                return out

            generate = AsyncMock(side_effect=lambda run: {"id": "job1", "continuum_prompts": ["x"] * run.continuum_chunks})
            with patch.object(server, "REF_VIDEOS", folder), \
                    patch.object(server, "REF_AUDIOS", folder), \
                    patch.object(server, "_ref_video_path", return_value=folder / "src.mp4"), \
                    patch.object(server.motion_long, "probe_seconds", return_value=15.0), \
                    patch.object(server.video_labels, "probe", return_value={"width": 1080, "height": 1920}), \
                    patch.object(server.motion_long, "slice_reference", side_effect=slice_reference), \
                    patch.object(server.motion_long, "has_audio", return_value=True), \
                    patch.object(server, "extract_audio", return_value=folder / "drive.wav"), \
                    patch.object(server.comfy, "upload_video", new_callable=AsyncMock, return_value="mcont-up.mp4"), \
                    patch.object(server.comfy, "upload_audio", new_callable=AsyncMock, return_value="mcont-drive.wav"), \
                    patch.object(server, "generate", generate):
                asyncio.run(server.motion_transfer_long(server.MotionTransferLongBody(
                    prompt="Dance", ref_videos=["src.mp4"], join_method="continuum", v2v_role="face_swap")))
            run = generate.await_args.args[0]
            self.assertEqual(run._motion_driving_audio, "mcont-drive.wav")
            self.assertTrue(run._motion_original_audio.endswith(".mp4"))

    def test_driving_audio_wins_and_the_raw_file_is_not_pasted_over_it(self):
        fields = server._motion_continuum_audio("mcont-drive.wav", "mcont.mp4", True)
        self.assertEqual(fields, {"continuum_driving_audio": "mcont-drive.wav"})
        self.assertEqual(server._motion_continuum_audio(None, "mcont.mp4", True),
                         {"motion_original_audio": "mcont.mp4"})
        self.assertEqual(server._motion_continuum_audio("mcont-drive.wav", "mcont.mp4", False),
                         {"motion_original_audio": "mcont.mp4"})

    def test_generated_audio_is_kept_when_original_audio_is_disabled(self):
        _, run, _ = self.queue(15.0, include_video_audio=False)
        self.assertIsNone(run._motion_original_audio)

    def test_fifteen_second_request_stays_three_five_second_sections(self):
        result, run, slices = self.queue(15.0, segment_seconds=15, join_method="parts")
        self.assertEqual(result["join_method"], "continuum")
        self.assertEqual((run.duration, run.continuum_chunks), (5, 3))
        self.assertIn("no cut, fade or jump", run.prompt)
        self.assertEqual(slices, [(0.0, 15.0)])

    def test_chunk_count_follows_the_video_length(self):
        _, run, slices = self.queue(16.0)
        self.assertEqual(run.continuum_chunks, 4)
        self.assertEqual(slices, [(0.0, 16.0)])
        _, run, slices = self.queue(22.0)
        self.assertEqual(run.continuum_chunks, 5)
        self.assertEqual(slices, [(0.0, 22.0)])
        _, run, slices = self.queue(30.0)
        self.assertEqual(run.continuum_chunks, 6)
        self.assertEqual(slices, [(0.0, 30.0)])
        _, run, slices = self.queue(13.0)
        self.assertEqual(run.continuum_chunks, 3)
        self.assertEqual(slices, [(0.0, 13.0)])
        _, run, _ = self.queue(4.0)
        self.assertEqual(run.continuum_chunks, 1)
        self.assertEqual(run.continuum_continuity, "balanced")

    def test_timed_actions_stay_in_one_prompt(self):
        _, run, _ = self.queue(10.0, beats=[{"start": 0, "text": "walks"}, {"start": 6, "text": "jumps"}])
        self.assertTrue(run.prompt.startswith("Dance In this shot: walks. Then jumps."))
        self.assertIn("no cut, fade or jump", run.prompt)
        self.assertIsNone(run.continuum_segment_prompts)

    def test_unknown_join_method_is_refused(self):
        with patch.object(server, "_ref_video_path", return_value=Path("src.mp4")), \
                patch.object(server.motion_long, "probe_seconds", return_value=10.0):
            with self.assertRaises(server.HTTPException):
                asyncio.run(server.motion_transfer_long(server.MotionTransferLongBody(
                    prompt="Dance", ref_videos=["src.mp4"], join_method="other")))


if __name__ == "__main__":
    unittest.main()
