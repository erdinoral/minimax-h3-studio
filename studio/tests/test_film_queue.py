"""Exercise the actual queue function with in-memory services; no GPU or live data."""
import ast
import asyncio
import sys
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import cinema, film_project


def body(**kw):
    defaults = dict(duration=5, quality="736", aspect="16:9", purpose="short_film", silent_audio=False,
                    music_id=None, prompt_rewriter_enabled=False, modes=["t2v", "t2v"],
                    link_continue=True, append_to_chain=False, steps=18, sampler="s", scheduler="s",
                    face_lock=True, ref_images=["unrelated.png"], ref_role="face", ref_image_size="max",
                    seed=7, lane="director", cinema_batch="batch", score_id=None)
    return NS(**{**defaults, **kw})


class QueueTests(unittest.IsolatedAsyncioTestCase):
    def namespace(self):
        tree = ast.parse((Path(__file__).resolve().parents[1]/"server.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_batch")
        ns = dict(BatchBody=object, ALLOWED_DURATIONS=[5], QUALITY_SHORT_EDGE={"736": 736},
                  comfy=NS(healthy=AsyncMock(return_value=True)), _free_llm_for_production=AsyncMock(),
                  _lora_fields=lambda _: {}, _enforce_adult_policy=lambda **_: None,
                  apply_audio_policy=lambda p, _: p, _chain_tip=lambda: None,
                  resolve_size=lambda *_: (864, 480), _lookup_face_lock=lambda _: ([], "max"),
                  _lock=asyncio.Lock(), _lora_src_for_shot=lambda b, bound, mode: (b, "ref2va"),
                  _with_lora_preset=lambda b, st, sa, sc, **kw: (st, sa, sc),
                  normalize_quality=lambda q:q, _sage_mode=lambda _: "disabled", uuid=uuid, time=time,
                  h3_models=NS(resolve=lambda _: {}, graph_for_mode=lambda m:m),
                  enhance_ref_prompt=lambda p, **_:p, _jobs=[], _save_jobs=lambda:None,
                  slog=NS(info=lambda *a, **kw:None), cinema=cinema)
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "queue-under-test", "exec"), ns)
        return ns

    async def test_disjoint_shots_do_not_inherit_batch_faces(self):
        ns=self.namespace()
        prepared=[{"prompt":"<Picture 1> Emberborn", "ref_images":["hero.png"]},
                  {"prompt":"<Picture 1> Ignarok", "ref_images":["dragon.png","city.png"],"has_location":True}]
        result=await ns["_batch"](body(prompts=["hero", "dragon"]),prepared=prepared)
        self.assertEqual([j["ref_images"] for j in result["jobs"]], [["hero.png"],["dragon.png","city.png"]])
        self.assertTrue(all(j["mode"]=="ref" for j in result["jobs"]))
        self.assertTrue(all(j["continue_from"] is None for j in result["jobs"]))

    async def test_continue_preserves_exact_reference_order(self):
        ns=self.namespace()
        refs=["face.png","armor.png","dragon.png","city.png"]
        prepared=[{"prompt":"first", "ref_images":refs},{"prompt":"second", "ref_images":refs}]
        jobs=(await ns["_batch"](body(prompts=["first","second"],modes=["t2v","continue"]),prepared=prepared))["jobs"]
        self.assertEqual(jobs[1]["mode"],"face_continue")
        self.assertEqual(jobs[1]["ref_images"],refs)
        self.assertEqual(jobs[1]["continue_from"],jobs[0]["id"])

    async def test_approved_frame_is_carried_to_job(self):
        ns=self.namespace()
        jobs=(await ns["_batch"](body(prompts=["walk"],modes=["t2v"]),prepared=[{"prompt":"walk","ref_images":["hero.png"],"first_frame_name":"approved.png"}]))["jobs"]
        self.assertEqual(jobs[0]["first_frame_name"],"approved.png")
        self.assertEqual(jobs[0]["mode"],"face_continue")

    async def test_wardrobe_cast_and_place_order_is_exact(self):
        ns=self.namespace()
        refs=["face.png","armor.png","dragon.png","city.png"]
        prepared=[{"prompt":"<Picture 1> face\n<Picture 2> armor\n<Picture 3> dragon\n<Picture 4> city",
                   "ref_images":refs,"has_character":True,"has_creature":True,"has_location":True}]
        jobs=(await ns["_batch"](body(prompts=["cast"],ref_images=["batch-face.png"]),prepared=prepared))["jobs"]
        self.assertEqual(jobs[0]["ref_images"], refs)
        self.assertEqual(jobs[0]["mode"], "ref")


if __name__ == "__main__": unittest.main()
