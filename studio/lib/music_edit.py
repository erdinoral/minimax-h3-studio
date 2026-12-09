"""CPU-only export of selected music-video takes with one uninterrupted song."""
from __future__ import annotations

import asyncio
import json
import math
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import FileResponse


def run(args, **kwargs):
    result = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', **kwargs)
    if result.returncode:
        raise RuntimeError(result.stderr[-1600:])
    return result.stdout


def probe(path):
    return json.loads(run([shutil.which('ffprobe') or 'ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(path)]))


def finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('Invalid timeline time')
    return number


_JOB_ID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def finished_clip(data_dir, jobs, job_id):
    """A finished take may have left the live queue and remain only in the gallery."""
    job_id = str(job_id or '')
    job = next((item for item in jobs if item.get('id') == job_id), None)
    if job and job.get('status') != 'done':
        raise ValueError('A selected take is not ready or was deleted')
    candidates = []
    if job and job.get('local_path'):
        candidates.append(Path(job['local_path']))
    if _JOB_ID.fullmatch(job_id):
        candidates.extend((data_dir / 'clips' / f'{job_id}.mp4', data_dir / 'gallery' / f'{job_id}.mp4'))
    allowed = [(data_dir / 'clips').resolve(), (data_dir / 'gallery').resolve()]
    for candidate in candidates:
        path = candidate.resolve()
        if any(path.is_relative_to(folder) for folder in allowed) and path.is_file():
            return path
    raise ValueError('A selected take is not ready or was deleted')


def export_sequence(data_dir, jobs, song_file, clips, key):
    data_dir = Path(data_dir)
    if not re.fullmatch(r'[0-9a-f]{64}\.(mp3|wav|flac|ogg|m4a|aac)', str(song_file)):
        raise ValueError('Invalid song file')
    song = data_dir / 'music_projects' / 'files' / song_file
    if not song.is_file():
        raise ValueError('The saved song file is missing')
    if not isinstance(clips, list) or not 1 <= len(clips) <= 200:
        raise ValueError('Choose between 1 and 200 scenes')
    at = 0.0
    plan = []
    for clip in clips:
        start, duration, trim = (finite(clip.get(k, 0)) for k in ('start', 'duration', 'trim_in'))
        if abs(start - at) > .05 or duration <= 0 or trim < 0:
            raise ValueError('The sequence has a gap, overlap or invalid trim')
        path = finished_clip(data_dir, jobs, clip.get('job_id'))
        info = probe(path)
        if duration + trim > float(info['format']['duration']) + .12:
            raise ValueError('Trim exceeds the available video duration')
        plan.append((path, trim, duration, info))
        at += duration
    if at > 3600:
        raise ValueError('The sequence is longer than the one-hour export limit')
    first = next(s for s in plan[0][3]['streams'] if s['codec_type'] == 'video')
    width, height = int(first['width']) // 2 * 2, int(first['height']) // 2 * 2
    rate = first.get('avg_frame_rate', '24/1').split('/')
    fps = min(60, max(1, round(float(rate[0]) / (float(rate[1]) or 1))))
    destination = data_dir / 'music_exports'
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f'{key}.mp4'
    ffmpeg = shutil.which('ffmpeg') or 'ffmpeg'
    with tempfile.TemporaryDirectory(prefix='music-edit-', dir=destination) as temp:
        folder = Path(temp)
        for i, (path, trim, duration, _) in enumerate(plan):
            # tpad covers at most a fractional-frame rounding difference; large shortfalls were rejected above.
            run([ffmpeg, '-v', 'error', '-y', '-ss', str(trim), '-i', str(path), '-an', '-t', str(duration),
                 '-vf', f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},tpad=stop_mode=clone:stop_duration=0.15',
                 '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', str(folder / f'clip-{i}.mp4')])
        (folder / 'sequence.txt').write_text(''.join(f"file 'clip-{i}.mp4'\n" for i in range(len(plan))), encoding='utf-8')
        # The picture can run past the song. Silence fills the tail so every scene stays in the file.
        run([ffmpeg, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', 'sequence.txt', '-i', str(song.resolve()),
             '-filter_complex', f'[1:a]apad,atrim=0:{at:.3f},asetpts=PTS-STARTPTS[a]',
             '-map', '0:v:0', '-map', '[a]', '-t', f'{at:.3f}', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
             '-movflags', '+faststart', str(output.resolve())], cwd=folder)
    return output, at


def create_router(data_dir, jobs):
    router = APIRouter(prefix='/api/music-edit')

    @router.post('/export')
    async def export(body: dict = Body(...)):
        key = uuid.uuid4().hex
        try:
            path, duration = await asyncio.to_thread(export_sequence, data_dir, list(jobs()), body.get('song_file'), body.get('clips'), key)
        except (ValueError, TypeError, KeyError, StopIteration) as exc:
            raise HTTPException(400, str(exc)) from exc
        except (RuntimeError, OSError) as exc:
            raise HTTPException(500, f'Music video export failed: {exc}') from exc
        return {'id': key, 'url': f'/api/music-edit/exports/{key}', 'duration': duration}

    @router.get('/exports/{key}')
    async def download(key: str):
        if not re.fullmatch(r'[0-9a-f]{32}', key):
            raise HTTPException(400, 'Invalid export')
        path = Path(data_dir) / 'music_exports' / f'{key}.mp4'
        if not path.is_file():
            raise HTTPException(404, 'Export not found')
        return FileResponse(path, media_type='video/mp4', filename=f'H3-Music-Video-{key[:8]}.mp4')

    return router
