import ast
import unittest
from pathlib import Path
from typing import Any, Optional
from types import SimpleNamespace

ROOT = Path(__file__).parents[1]

def function_from(file, name, env):
    tree=ast.parse((ROOT/file).read_text(encoding="utf-8"))
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
    exec(compile(ast.Module(body=[node],type_ignores=[]),name,"exec"),env)
    return env[name]

class IndependentWeights(unittest.TestCase):
    def test_five_adapter_stack_reaches_guider_with_all_independent_weights(self):
        apply=function_from("lib/comfy.py","apply_lora",dict(Any=Any,Optional=Optional,Path=Path))
        graph={"6":{"inputs":{}},"guider":{"inputs":{"model":["6",0]}}}
        weights={f'{name}.safetensors':i/4 for i,name in enumerate('abcde')}
        apply(graph,'|'.join(weights),weights)
        self.assertEqual(graph['guider']['inputs']['model'],['lora_stack_5',0])
        for index,(name,weight) in enumerate(weights.items(),1):
            node=graph['7' if index==1 else f'lora_stack_{index}']['inputs']
            self.assertEqual(node['lora_name'],name)
            self.assertEqual(node['strength_model'],weight)

    def test_model_loaders_receive_different_weights_and_zero(self):
        apply=function_from("lib/comfy.py","apply_lora",dict(Any=Any,Optional=Optional,Path=Path))
        graph={"6":{"inputs":{}},"guider":{"inputs":{"model":["6",0]}}}
        apply(graph,"a.safetensors|b.safetensors|c.safetensors",{"a.safetensors":1.0,"b.safetensors":0.4,"c.safetensors":0.0})
        self.assertEqual([graph[n]["inputs"]["strength_model"] for n in ("7","lora_stack_2","lora_stack_3")],[1.0,0.4,0.0])
        self.assertEqual(graph["guider"]["inputs"]["model"],["lora_stack_3",0])
    def test_legacy_scalar_still_applies(self):
        apply=function_from("lib/comfy.py","apply_lora",dict(Any=Any,Optional=Optional,Path=Path))
        graph={"6":{"inputs":{}}}
        apply(graph,"a.safetensors|b.safetensors",0.6)
        self.assertEqual(graph["7"]["inputs"]["strength_model"],0.6)
        self.assertEqual(graph["lora_stack_2"]["inputs"]["strength_model"],0.6)
    def test_graph_filter_keeps_file_weight_association(self):
        lookup=lambda **kw: {"graphs":["ref2va"] if kw["file"]=="ref.safetensors" else ["fl2va"],"strength":0.8}
        select=function_from("server.py","_lora_for_graph",dict(Optional=Optional,find_spec=lookup,is_still_lora=lambda s:False,slog=SimpleNamespace(info=lambda *a,**k:None)))
        names, weights=select(dict(mode="t2v",lora_name="ref.safetensors|actor.safetensors",lora_strength=.7,lora_strengths={"ref.safetensors":1.0,"actor.safetensors":0.0}))
        self.assertEqual(names,"actor.safetensors")
        self.assertEqual(weights,{"actor.safetensors":0.0})
    def test_continuum_with_references_keeps_ref2va_lora(self):
        lookup=lambda **kw: {"graphs":["ref2va"] if kw["file"]=="ref.safetensors" else ["fl2va"],"strength":0.8}
        select=function_from("server.py","_lora_for_graph",dict(Optional=Optional,find_spec=lookup,is_still_lora=lambda s:False,slog=SimpleNamespace(info=lambda *a,**k:None)))
        job=dict(mode="continuum",lora_name="ref.safetensors",lora_strength=.8)
        self.assertEqual(select(dict(job,ref_images=["actor.png"]))[0],"ref.safetensors")
        self.assertEqual(select(dict(job,ref_videos=["clip.mp4"]))[0],"ref.safetensors")
        self.assertIsNone(select(job)[0])
    def test_motion_continuum_drops_the_fl2va_speed_adapter(self):
        lookup=lambda **kw: {"graphs":["fl2va"] if "fl2va" in kw["file"] else ["ref2va"],"strength":1.0}
        select=function_from("server.py","_lora_for_graph",dict(Optional=Optional,find_spec=lookup,is_still_lora=lambda s:False,slog=SimpleNamespace(info=lambda *a,**k:None)))
        job=dict(mode="continuum",lora_name="pika_h3_flex_fl2va_comfy_bf16.safetensors",lora_strength=1.0,ref_videos=["clip.mp4"])
        self.assertIsNone(select(job)[0])
        job["lora_name"]="pika_h3_flex_ref2va_comfy_bf16.safetensors"
        self.assertEqual(select(job)[0],"pika_h3_flex_ref2va_comfy_bf16.safetensors")
