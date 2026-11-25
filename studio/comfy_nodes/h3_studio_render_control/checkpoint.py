"""Persistent, non-pickle AV decode checkpoints; no sampling/model changes."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid


def directory(root, job_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", job_id):
        raise ValueError('Invalid decode checkpoint identifier')
    return Path(root).resolve() / job_id


def atomic_json(path, value):
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('w', encoding='utf-8') as out:
            json.dump(value, out, ensure_ascii=False, allow_nan=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def pack(value, tensors):
    import torch
    if isinstance(value, torch.Tensor):
        key = 't' + str(len(tensors))
        tensors[key] = value.detach().to('cpu').contiguous().clone()
        return {'kind': 'tensor', 'key': key}
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return {'kind': 'dict', 'items': {k: pack(v, tensors) for k, v in value.items()}}
    if isinstance(value, (tuple, list)):
        return {'kind': 'tuple' if isinstance(value, tuple) else 'list',
                'items': [pack(v, tensors) for v in value]}
    if value is None or type(value) in (str, bool, int, float):
        return {'kind': 'scalar', 'value': value}
    raise ValueError('Unsupported checkpoint value: ' + type(value).__name__)


def unpack(tree, tensors):
    kind = tree['kind']
    if kind == 'tensor':
        return tensors[tree['key']]
    if kind == 'dict':
        return {k: unpack(v, tensors) for k, v in tree['items'].items()}
    if kind in ('tuple', 'list'):
        rows = [unpack(v, tensors) for v in tree['items']]
        return tuple(rows) if kind == 'tuple' else rows
    if kind == 'scalar':
        return tree['value']
    raise ValueError('Invalid checkpoint tree')


def save(root, job_id, video, audio, plan, metadata, interrupt=lambda: None):
    from safetensors.torch import save_file
    target = directory(root, job_id)
    target.mkdir(parents=True, exist_ok=True)
    # Invalidate the completion marker before replacing any payload. A crash
    # during a new save must never expose a mixed old/new checkpoint.
    (target / 'manifest.json').unlink(missing_ok=True)
    manifest = {'version': 1, 'job_id': job_id, 'video': [], 'audio': [],
                'plan': None, 'metadata': metadata}
    tensors = {}
    manifest['plan_tree'] = pack(plan, tensors)
    path = target / 'plan.safetensors'
    tmp = target / 'plan.safetensors.tmp'
    try:
        save_file(tensors, str(tmp))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    manifest['plan_payload'] = {'bytes': path.stat().st_size, 'sha256': digest(path)}
    del tensors
    for stream, rows in (('video', video), ('audio', audio)):
        for index, row in enumerate(rows):
            interrupt()
            tensors = {}
            tree = pack(row, tensors)
            size = sum(t.numel() * t.element_size() for t in tensors.values())
            if shutil.disk_usage(target).free < size + 512 * 1024**2:
                raise RuntimeError('Insufficient disk space for the AV decode checkpoint')
            filename = f'{stream}-{index:03d}.safetensors'
            path = target / filename
            tmp = path.with_suffix('.tmp')
            try:
                save_file(tensors, str(tmp))
                with tmp.open('r+b') as saved:
                    os.fsync(saved.fileno())
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
            manifest[stream].append({'file': filename, 'tree': tree,
                                     'bytes': path.stat().st_size, 'sha256': digest(path)})
            del tensors
    interrupt()
    # JSON validation occurs before the durable marker is published.
    atomic_json(target / 'manifest.json', manifest)
    return manifest


def load(root, job_id, interrupt=lambda: None):
    from safetensors.torch import load_file
    target = directory(root, job_id)
    manifest = json.loads((target / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('version') != 1 or manifest.get('job_id') != job_id:
        raise ValueError('Invalid decode checkpoint manifest')
    outputs = []
    for stream in ('video', 'audio'):
        rows = []
        for index, entry in enumerate(manifest[stream]):
            interrupt()
            if entry['file'] != f'{stream}-{index:03d}.safetensors':
                raise ValueError('Invalid decode checkpoint filename')
            path = target / entry['file']
            if path.is_symlink() or path.resolve().parent != target or path.stat().st_size != entry['bytes']:
                raise ValueError('Decode checkpoint payload is missing or changed')
            if digest(path) != entry['sha256']:
                raise ValueError('Decode checkpoint checksum mismatch')
            rows.append(unpack(entry['tree'], load_file(str(path), device='cpu')))
        outputs.append(rows)
    plan = manifest['plan']
    if 'plan_tree' in manifest:
        path = target / 'plan.safetensors'
        entry = manifest['plan_payload']
        if path.is_symlink() or path.stat().st_size != entry['bytes'] or digest(path) != entry['sha256']:
            raise ValueError('Decode checkpoint plan checksum mismatch')
        plan = unpack(manifest['plan_tree'], load_file(str(path), device='cpu'))
    return outputs[0], outputs[1], plan


def scalar(value):
    if not isinstance(value, list) or len(value) != 1:
        raise ValueError('Expected one checkpoint parameter')
    return value[0]


class CheckpointAV:
    CATEGORY = 'H3 Studio/Recovery'
    FUNCTION = 'checkpoint'
    INPUT_IS_LIST = True
    RETURN_TYPES = ('LATENT', 'LATENT', 'H3_CONTINUUM_ASSEMBLY_PLAN')
    RETURN_NAMES = ('video', 'audio', 'assembly_plan')
    OUTPUT_IS_LIST = (True, True, False)

    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {
            'video': ('LATENT',), 'audio': ('LATENT',),
            'assembly_plan': ('H3_CONTINUUM_ASSEMBLY_PLAN',),
            'checkpoint_root': ('STRING',), 'job_id': ('STRING',),
            'metadata_json': ('STRING',), 'unload_models': ('BOOLEAN', {'default': False}),
        }}

    def checkpoint(self, video, audio, assembly_plan, checkpoint_root, job_id, metadata_json, unload_models):
        import comfy.model_management as mm
        plan = scalar(assembly_plan)
        save(scalar(checkpoint_root), scalar(job_id), video, audio, plan,
             json.loads(scalar(metadata_json)), mm.throw_exception_if_processing_interrupted)
        if scalar(unload_models):
            mm.unload_all_models()
            mm.soft_empty_cache()
        return video, audio, plan


class LoadCheckpointAV:
    CATEGORY = 'H3 Studio/Recovery'
    FUNCTION = 'restore'
    RETURN_TYPES = CheckpointAV.RETURN_TYPES
    RETURN_NAMES = CheckpointAV.RETURN_NAMES
    OUTPUT_IS_LIST = CheckpointAV.OUTPUT_IS_LIST

    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {'checkpoint_root': ('STRING',), 'job_id': ('STRING',)}}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float('nan')

    def restore(self, checkpoint_root, job_id):
        import comfy.model_management as mm
        return load(checkpoint_root, job_id, mm.throw_exception_if_processing_interrupted)


NODE_CLASS_MAPPINGS = {'H3StudioCheckpointAV': CheckpointAV,
                       'H3StudioLoadCheckpointAV': LoadCheckpointAV}
