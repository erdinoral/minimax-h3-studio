import unittest
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from lib import loras


PIKA = loras.find_spec(lora_id="pika-flex-ref2va")
SWAP = "h3_character_swap_v1.5.safetensors"


class MotionSwapSourceLockTests(unittest.TestCase):
    def body(self, **extra):
        data = dict(v2v_role="swap", lora_name=SWAP, lora_id="character-swap-v15",
                    lora_strength=1.0, lora_strengths={SWAP: 1.0}, steps=12,
                    sampler="res_multistep", scheduler="simple")
        data.update(extra)
        return SimpleNamespace(**data)

    def test_orta_character_swap_adds_pika_ref2va(self):
        body = self.body()
        with patch.object(server, "spec_ready", return_value=True):
            server._with_motion_swap_source_lock(body, "v2v")
        self.assertEqual(body.lora_name, f"{SWAP}|{PIKA['file']}")
        self.assertEqual(body.lora_strengths[PIKA["file"]], 1.0)
        self.assertEqual(body.lora_id, "character-swap-v15")

    def test_face_swap_also_gets_the_source_lock(self):
        face = "SS_FaceSwap_MiniMax_H3_REF2VA.safetensors"
        body = self.body(v2v_role="face_swap", lora_name=face, lora_id="face-swap",
                         lora_strengths={face: 1.0})
        with patch.object(server, "spec_ready", return_value=True):
            server._with_motion_swap_source_lock(body, "v2v")
        self.assertIn(PIKA["file"], body.lora_name.split("|"))

    def test_draft_pika_fl2va_is_replaced_with_ref2va(self):
        fl2va = loras.find_spec(lora_id="pika-flex-fl2va")["file"]
        body = self.body(lora_name=f"{fl2va}|{SWAP}",
                         lora_id="pika-flex-fl2va", steps=6, sampler="lcm",
                         lora_strengths={fl2va: 1.0, SWAP: 1.0})
        with patch.object(server, "spec_ready", return_value=True):
            server._with_motion_swap_source_lock(body, "v2v")
        self.assertEqual(body.lora_name.split("|"), [PIKA["file"], SWAP])
        self.assertEqual(body.lora_id, "pika-flex-ref2va")
        self.assertNotIn(fl2va, body.lora_name.split("|"))

    def test_motion_transfer_does_not_get_the_swap_lock(self):
        body = self.body(v2v_role="", lora_name="", lora_id="")
        server._with_motion_swap_source_lock(body, "v2v")
        self.assertEqual(body.lora_name, "")

    def test_scene_jobs_are_unchanged(self):
        body = self.body(v2v_role="swap")
        server._with_motion_swap_source_lock(body, "t2v")
        self.assertEqual(body.lora_name, SWAP)

    def test_missing_pika_fails_closed(self):
        body = self.body()
        with patch.object(server, "spec_ready", return_value=False):
            with self.assertRaises(server.HTTPException) as caught:
                server._with_motion_swap_source_lock(body, "v2v")
        self.assertEqual(caught.exception.status_code, 400)

    def test_continuum_motion_shot_remaps_the_fl2va_draft(self):
        fl2va = loras.find_spec(lora_id="pika-flex-fl2va")
        body = SimpleNamespace(lora_name=fl2va["file"], lora_id="pika-flex-fl2va",
                               lora_strength=1.0, lora_strengths={fl2va["file"]: 1.0},
                               ref_videos=["clip.mp4"], sheet_job=False)
        with patch.object(server, "spec_ready", return_value=True):
            src, graph = server._lora_src_for_shot(body, None, "continuum")
        self.assertEqual(graph, "ref2va")
        self.assertEqual(src.lora_name, PIKA["file"])
        self.assertEqual(src.lora_id, "pika-flex-ref2va")

    def test_scene_draft_stays_on_fl2va(self):
        fl2va = loras.find_spec(lora_id="pika-flex-fl2va")
        body = SimpleNamespace(lora_name=fl2va["file"], lora_id="pika-flex-fl2va",
                               lora_strength=1.0, lora_strengths={fl2va["file"]: 1.0},
                               sheet_job=False)
        with patch.object(server, "spec_ready", return_value=True):
            src, graph = server._lora_src_for_shot(body, None, "t2v")
        self.assertEqual(graph, "fl2va")
        self.assertEqual(src.lora_name, fl2va["file"])

    def test_locked_swap_uses_the_six_step_lcm_recipe(self):
        body = self.body()
        with patch.object(server, "spec_ready", return_value=True):
            server._with_motion_swap_source_lock(body, "v2v")
            steps, sampler, scheduler = server._with_lora_preset(
                body, 12, "res_multistep", "simple", graph="ref2va")
        self.assertEqual((steps, sampler, scheduler), (6, "lcm", "simple"))


if __name__ == "__main__":
    unittest.main()
