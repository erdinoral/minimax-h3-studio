"""Studio's persistent pre-VAE checkpoint and bounded disk-backed decode path."""
import copy
import json
import os
from pathlib import Path
import re
import time


REQUIRED_NODES = {'H3StudioCheckpointAV', 'H3StudioLoadCheckpointAV', 'H3DecodeCacheHelper'}


def default_root():
    custom = os.environ.get('H3_STUDIO_CHECKPOINT_DIR')
    base = Path(os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')
    return str(Path(custom).resolve() if custom else base / 'H3Studio' / 'decode-checkpoints')


def manifest(job):
    key = job.get('decode_checkpoint_id') or job['id']
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', key):
        raise ValueError('Invalid decode checkpoint identifier')
    root = Path(job.get('decode_checkpoint_root') or default_root()).resolve()
    path = root / key / 'manifest.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('version') != 1 or data.get('job_id') != key or not data.get('video'):
        raise ValueError('Incomplete AV decode checkpoint')
    for stream in ('video', 'audio'):
        for index, row in enumerate(data[stream]):
            if row['file'] != f'{stream}-{index:03d}.safetensors':
                raise ValueError('Invalid checkpoint payload filename')
            target = path.parent / row['file']
            if target.is_symlink() or target.stat().st_size != row['bytes']:
                raise ValueError('Missing or changed AV decode checkpoint payload')
    return data


def available(job):
    try:
        manifest(job)
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _source(graph, link):
    # The previous audio offload gate depends on decoded video. Unwrap it
    # before checkpointing both latent lists, avoiding a decode/checkpoint cycle.
    while isinstance(link, list) and graph.get(link[0], {}).get('class_type') == 'VRAM_Debug':
        link = graph[link[0]]['inputs']['any_input']
    return link


def protect(graph, job):
    if job.get('decode_only') or 'c_sample' not in graph or 'c_finish' not in graph:
        return graph
    video, audio = graph.get('c_video'), graph.get('c_audio')
    if not video or not audio or video['class_type'] not in ('VAEDecode', 'VAEDecodeTiled') or audio['class_type'] != 'VAEDecodeAudio':
        raise ValueError('Protected Continuum decode requires the native video/audio VAE decoders')
    metadata = {'video_vae': graph[video['inputs']['vae'][0]]['inputs']['vae_name'],
                'audio_vae': graph[audio['inputs']['vae'][0]]['inputs']['vae_name'],
                'fps': graph['91']['inputs']['fps'],
                'assembly': copy.deepcopy(graph['c_finish']['inputs'])}
    for key in ('images', 'audio', 'assembly_plan', 'driving_audio'):
        metadata['assembly'].pop(key, None)
    checkpoint = {'video': _source(graph, video['inputs']['samples']),
                  'audio': _source(graph, audio['inputs']['samples']),
                  'assembly_plan': graph['c_finish']['inputs']['assembly_plan'],
                  'checkpoint_root': job.setdefault('decode_checkpoint_root', default_root()),
                  'job_id': job.setdefault('decode_checkpoint_id', job['id']),
                  'metadata_json': json.dumps(metadata),
                  'unload_models': bool(job.get('continuum_predecode_unload'))}
    graph['c_checkpoint'] = dict(class_type='H3StudioCheckpointAV', inputs=checkpoint)
    graph['c_video'] = dict(class_type='H3DecodeCacheHelper', inputs={
        'cache_mode': 'Auto', 'ram_budget_mb': 256, 'disk_budget_gb': 64, 'reset_token': 0,
        'video_samples': ['c_checkpoint', 0], 'video_vae': video['inputs']['vae'],
        'audio_samples': ['c_checkpoint', 1], 'audio_vae': audio['inputs']['vae']})
    for key in ('c_audio', 'c_predecode_unload', 'c_predecode_audio'):
        graph.pop(key, None)
    for node in graph.values():
        for key, value in node.get('inputs', {}).items():
            if value == ['c_audio', 0]:
                node['inputs'][key] = ['c_video', 1]
    graph['c_finish']['inputs'].update(images=['c_video', 0], audio=['c_video', 1],
                                      assembly_plan=['c_checkpoint', 2], buffer_backend='Disk-backed')
    job['decode_guard_version'] = 1
    return graph


def build(job):
    """Decode retry has no sampler, model, reference or text-encoder nodes."""
    saved = manifest(job)
    job.setdefault('decode_checkpoint_id', job['id'])
    job.setdefault('decode_checkpoint_root', default_root())
    metadata = saved['metadata']
    graph = {
        '11': dict(class_type='VAELoader', inputs={'vae_name': metadata['video_vae']}),
        '24': dict(class_type='VAELoader', inputs={'vae_name': metadata['audio_vae']}),
        'c_checkpoint': dict(class_type='H3StudioLoadCheckpointAV', inputs={
            'checkpoint_root': job['decode_checkpoint_root'], 'job_id': job['decode_checkpoint_id']}),
        'c_video': dict(class_type='H3DecodeCacheHelper', inputs={
            'cache_mode': 'Auto', 'ram_budget_mb': 256, 'disk_budget_gb': 64, 'reset_token': 0,
            'video_samples': ['c_checkpoint', 0], 'video_vae': ['11', 0],
            'audio_samples': ['c_checkpoint', 1], 'audio_vae': ['24', 0]}),
        'c_finish': dict(class_type='H3ContinuumAssembleSeamV35', inputs={
            **metadata['assembly'], 'images': ['c_video', 0], 'audio': ['c_video', 1],
            'assembly_plan': ['c_checkpoint', 2], 'buffer_backend': 'Disk-backed'}),
        '91': dict(class_type='CreateVideo', inputs={'images': ['c_finish', 0],
                                                  'audio': ['c_finish', 1], 'fps': metadata['fps']}),
        '92': dict(class_type='SaveVideo', inputs={'video': ['91', 0],
                    'filename_prefix': f"video/H3_Studio/{job['id'][:8]}", 'format': 'auto', 'codec': 'auto'}),
    }
    return graph


class BackendWatch:
    """A stalled sampler is allowed; a persistently unreachable backend is not."""
    def __init__(self, grace=30):
        self.grace = grace
        self.since = None

    def observe(self, healthy, now=None):
        now = time.monotonic() if now is None else now
        if healthy:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        return now - self.since >= self.grace
