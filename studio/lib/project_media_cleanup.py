"""Conservative collection of unshared project inputs, never final videos/models."""
import json
import re
import time
from pathlib import Path
from urllib.parse import unquote

FOLDERS = ('ref_audio', 'ref_videos', 'music_stems', 'music_lyrics', 'music_projects/files', 'refs')


def tokens(value):
    result = set()
    def walk(item):
        if isinstance(item, str):
            result.update(re.split(r'[^a-z0-9_.-]+', unquote(item).lower()))
            result.update(re.findall(r'[0-9a-f]{8}-[0-9a-f-]{27}', item.lower()))
        elif isinstance(item, dict):
            for key, val in item.items():
                walk(key)
                walk(val)
        elif isinstance(item, list):
            for val in item:
                walk(val)
    walk(value)
    return result


def collect(data_dir, *, removed=None, sweep=False, dry_run=False, min_age=3600, folders=FOLDERS):
    """On delete, consider only inputs named by the deleted record.

    A sweep is explicit maintenance only. Current records, history and library
    always win over deletion. Malformed records abort collection conservatively.
    """
    data = Path(data_dir).resolve()
    protected = set()
    errors = []
    # Include archived request/metadata references too. Cache-owned records do
    # not make their own generated payloads permanent.
    cache_roots = [data / name for name in ('music_stems', 'music_lyrics', 'ref_audio', 'ref_videos')]
    for path in data.rglob('*.json'):
        if any(root in path.parents for root in cache_roots):
            continue
        try:
            protected.update(tokens(json.loads(path.read_text(encoding='utf-8-sig'))))
        except (ValueError, OSError):
            if path.parent == data or any(part in ('films', 'music_projects', 'face_locks') for part in path.relative_to(data).parts):
                errors.append(str(path))
    if errors:
        return {'files': 0, 'bytes': 0, 'errors': errors, 'retained': 'unreadable records'}
    candidates = tokens(removed) if removed is not None else set()
    result = {'files': 0, 'bytes': 0, 'errors': [], 'paths': []}
    for name in folders:
        if name not in FOLDERS:
            raise ValueError('Unsupported media folder')
        root = data / name
        if not root.is_dir() or root.is_symlink():
            continue
        grouped = name in ('music_stems', 'music_lyrics')
        for item in root.iterdir():
            if item.is_symlink() or not item.resolve().is_relative_to(data):
                continue
            keys = {item.name.lower()}
            keys.update(re.findall(r'[0-9a-f]{8}-[0-9a-f-]{27}', item.name.lower()))
            if keys & protected or (not sweep and not keys & candidates):
                continue
            if time.time() - item.stat().st_mtime < min_age:
                continue
            if grouped:
                if not item.is_dir() or not re.fullmatch('[0-9a-f]{24}', item.name):
                    continue
                try:
                    status = json.loads((item / 'status.json').read_text())
                    if status.get('status') in ('running', 'queued'):
                        continue
                except (ValueError, OSError):
                    continue
                files = [p for p in item.rglob('*') if p.is_file()]
            else:
                if not item.is_file():
                    continue
                files = [item]
            # Reject symlink/reparse escapes anywhere in a cache group.
            if any(p.is_symlink() or not p.resolve().is_relative_to(root.resolve()) for p in files):
                continue
            for path in files:
                try:
                    size = path.stat().st_size
                    if not dry_run:
                        path.unlink()
                    result['files'] += 1
                    result['bytes'] += size
                    result['paths'].append(str(path))
                except OSError as exc:
                    result['errors'].append(str(exc))
            if grouped and not dry_run:
                for folder in sorted((p for p in item.rglob('*') if p.is_dir()), reverse=True):
                    try: folder.rmdir()
                    except OSError: pass
                try: item.rmdir()
                except OSError: pass
    return result
