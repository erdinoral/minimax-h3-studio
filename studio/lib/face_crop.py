"""Crop a reference still to the main face so a face swap gets identity, not a scene.

A full-frame still also carries background, wardrobe and props, and H3 Ref2VA
takes those along — the swapped person ends up in the still's scene instead of
the video's.
"""
from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path
from typing import Optional

YUNET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
             "face_detection_yunet/face_detection_yunet_2023mar.onnx")
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
# Head plus hairline; wider crops bring the shirt, props and set back in.
HEAD_SCALE = 1.45


def _model(folder: Path) -> Path:
    path = folder / "face_detection_yunet_2023mar.onnx"
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == YUNET_SHA256:
        return path
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    with urllib.request.urlopen(YUNET_URL, timeout=60) as r:
        tmp.write_bytes(r.read())
    if hashlib.sha256(tmp.read_bytes()).hexdigest() != YUNET_SHA256:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Face detector download failed verification")
    tmp.replace(path)
    return path


def crop_main_face(source: Path, output: Path, model_folder: Path) -> Optional[Path]:
    """Write a square head crop of the largest face; None when no face is found."""
    import cv2
    import numpy as np

    image = cv2.imdecode(np.fromfile(str(source), dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None
    h, w = image.shape[:2]
    detector = cv2.FaceDetectorYN.create(str(_model(model_folder)), "", (w, h), 0.7)
    _, faces = detector.detect(image)
    if faces is None or not len(faces):
        return None
    visible = [face for face in faces if face_is_visible(face)]
    if not visible:
        return None
    x, y, fw, fh = max(visible, key=lambda f: f[2] * f[3])[:4]
    side = min(max(fw, fh) * HEAD_SCALE, w, h)
    cx, cy = x + fw / 2, y + fh / 2 - fh * 0.12
    left = int(min(max(cx - side / 2, 0), w - side))
    top = int(min(max(cy - side / 2, 0), h - side))
    crop = image[top:top + int(side), left:left + int(side)]
    output.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".png", crop)
    if not ok:
        return None
    encoded.tofile(str(output))
    return output


def assign_places(points: list[dict]) -> list[dict]:
    """Give each detected person a unique place phrase the FaceSwap prompt can name."""
    def bucket(nx: float) -> str:
        if nx < 0.38:
            return "left"
        if nx > 0.62:
            return "right"
        return "center"

    place = {"left": "on the left", "center": "in the center", "right": "on the right"}
    groups: dict[str, list[dict]] = {"left": [], "center": [], "right": []}
    for point in points:
        groups[bucket(float(point["nx"]))].append(point)
    labels: dict[str, tuple[str, str]] = {}
    for key, group in groups.items():
        if not group:
            continue
        if len(group) == 1:
            labels[group[0]["id"]] = (f"person {place[key]}", key)
            continue
        spread = max(p["ny"] for p in group) - min(p["ny"] for p in group)
        if spread >= 0.10:
            ordered = sorted(group, key=lambda p: p["ny"])
            for index, point in enumerate(ordered):
                word = "higher" if index == 0 else "lower" if index == len(ordered) - 1 else "middle"
                code = f"{word}-{key}"
                labels[point["id"]] = (f"{word} person {place[key]}", code)
        else:
            ordered = sorted(group, key=lambda p: -p["area"])
            for index, point in enumerate(ordered):
                word = "larger" if index == 0 else "smaller" if index == len(ordered) - 1 else "middle"
                code = f"{word}-{key}"
                labels[point["id"]] = (f"{word} person {place[key]}", code)
    ranked = []
    for point in points:
        label, code = labels[point["id"]]
        ranked.append({**point, "label": label, "code": code})
    return ranked


def face_is_visible(face) -> bool:
    """True when YuNet landmarks describe a visible face, not a back of the head."""
    if face is None or len(face) < 15:
        return False
    x, y, fw, fh = [float(v) for v in face[:4]]
    if fw < 24 or fh < 24 or float(face[14]) < 0.6:
        return False
    right_eye = (float(face[4]), float(face[5]))
    left_eye = (float(face[6]), float(face[7]))
    nose = (float(face[8]), float(face[9]))
    right_mouth = (float(face[10]), float(face[11]))
    left_mouth = (float(face[12]), float(face[13]))
    points = (right_eye, left_eye, nose, right_mouth, left_mouth)

    def inside(point: tuple[float, float], pad: float = 0.18) -> bool:
        px, py = point
        return (x - fw * pad) <= px <= (x + fw * (1 + pad)) and (y - fh * pad) <= py <= (y + fh * (1 + pad))

    if not all(inside(point) for point in points):
        return False
    eye_span = abs(left_eye[0] - right_eye[0])
    if eye_span < fw * 0.12:
        return False
    eye_y = (right_eye[1] + left_eye[1]) / 2
    mouth_y = (right_mouth[1] + left_mouth[1]) / 2
    if not (eye_y < nose[1] < mouth_y + fh * 0.08):
        return False
    if eye_y > y + fh * 0.62:
        return False
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    if (max(xs) - min(xs)) < fw * 0.18 or (max(ys) - min(ys)) < fh * 0.18:
        return False
    return True


def scan_video_faces(video: Path, model_folder: Path, preview_dir: Path, samples: int = 16) -> list[dict]:
    """Sample a reference video and return one preview per distinct visible face."""
    import cv2

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        return []
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if total < 1:
            return []
        count = max(1, min(int(samples), total))
        indexes = sorted({int(round(i * (total - 1) / max(count - 1, 1))) for i in range(count)})
        ok, frame = cap.read()
        if not ok or frame is None:
            return []
        height, width = frame.shape[:2]
        detector = cv2.FaceDetectorYN.create(str(_model(model_folder)), "", (width, height), 0.6, 0.3, 8)
        tracks: list[dict] = []
        for index in indexes:
            cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            height, width = frame.shape[:2]
            detector.setInputSize((width, height))
            _, faces = detector.detect(frame)
            if faces is None:
                continue
            for face in faces:
                if not face_is_visible(face):
                    continue
                x, y, fw, fh = [float(v) for v in face[:4]]
                crop = _head_crop(frame, x, y, fw, fh)
                if crop is None:
                    continue
                det = {
                    "frame": index,
                    "nx": (x + fw / 2) / width,
                    "ny": (y + fh / 2) / height,
                    "area": fw * fh,
                    "crop": crop,
                    **_face_signature(crop),
                }
                best_at, best_score = -1, 0.45
                for at, track in enumerate(tracks):
                    if _shares_frame(track["hits"], det):
                        continue
                    # Compare with the track's clearest crop. Matching any weaker
                    # sample chains two different people into one lock.
                    representative = max(track["hits"], key=lambda item: item["area"])
                    if not _appearance_close(representative, det):
                        continue
                    if _identity_score(representative, det) < 0.50:
                        continue
                    score = _track_score(representative, det)
                    if score > best_score:
                        best_at, best_score = at, score
                if best_at < 0:
                    tracks.append({"hits": [det]})
                else:
                    tracks[best_at]["hits"].append(det)
        tracks = merge_same_person(tracks)
        preview_dir.mkdir(parents=True, exist_ok=True)
        points = []
        crops = []
        for number, track in enumerate(tracks, start=1):
            hit = max(track["hits"], key=lambda item: item["area"])
            points.append({
                "id": f"f{number}",
                "nx": sum(item["nx"] for item in track["hits"]) / len(track["hits"]),
                "ny": sum(item["ny"] for item in track["hits"]) / len(track["hits"]),
                "area": hit["area"],
                "samples": len(track["hits"]),
            })
            crops.append(hit["crop"])
        found = []
        for point, crop in zip(assign_places(points), crops):
            name = f"{point['id']}.jpg"
            ok, encoded = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if not ok:
                continue
            (preview_dir / name).write_bytes(encoded.tobytes())
            found.append({
                "id": point["id"],
                "label": point["label"],
                "code": point["code"],
                "file": name,
                "samples": point["samples"],
            })
        return found
    finally:
        cap.release()


def _head_crop(image, x: float, y: float, fw: float, fh: float):
    import cv2

    height, width = image.shape[:2]
    side = min(max(fw, fh) * HEAD_SCALE, width, height)
    cx, cy = x + fw / 2, y + fh / 2 - fh * 0.12
    left = int(min(max(cx - side / 2, 0), width - side))
    top = int(min(max(cy - side / 2, 0), height - side))
    crop = image[top:top + int(side), left:left + int(side)]
    if crop.size == 0:
        return None
    return cv2.resize(crop, (160, 160), interpolation=cv2.INTER_AREA)


def _face_hist(crop):
    import cv2

    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _face_signature(crop) -> dict:
    """Identity from the inner face, so a closer shot is not a new person."""
    import cv2
    import numpy as np

    inner = crop[24:136, 36:124]
    gray = cv2.resize(cv2.cvtColor(inner, cv2.COLOR_BGR2GRAY), (24, 24), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
    return {
        "hist": _face_hist(inner),
        "gray": gray.astype(np.float32),
        "hair": float(gray[:8, :].mean()),
        "skin": hsv.reshape(-1, 3).mean(axis=0).astype(np.float32),
    }


def _identity_score(previous: dict, current: dict) -> float:
    import cv2

    if abs(float(previous["hair"]) - float(current["hair"])) > 62:
        return -1.0
    hist = float(cv2.compareHist(previous["hist"], current["hist"], cv2.HISTCMP_CORREL))
    first = previous["gray"]
    second = current["gray"]
    first = (first - first.mean()) / (float(first.std()) + 1e-3)
    second = (second - second.mean()) / (float(second.std()) + 1e-3)
    shape = float((first * second).mean())
    return 0.6 * hist + 0.4 * shape


def _appearance_close(previous: dict, current: dict) -> bool:
    """Keep two people apart when inner-face scores look alike but skin does not."""
    left = previous.get("skin")
    right = current.get("skin")
    if left is None or right is None:
        return True
    hue_gap = abs(float(left[0]) - float(right[0]))
    hue_gap = min(hue_gap, 180.0 - hue_gap)
    sat_gap = abs(float(left[1]) - float(right[1]))
    return not (hue_gap > 28 and sat_gap > 18)


def _shares_frame(hits: list[dict], det: dict) -> bool:
    return any(hit["frame"] == det["frame"] for hit in hits)


def _track_score(previous: dict, current: dict) -> float:
    score = _identity_score(previous, current)
    dx = abs(previous["nx"] - current["nx"])
    dy = abs(previous["ny"] - current["ny"])
    # A close-up of the same person can jump in size and position between samples.
    if score >= 0.62:
        return score
    if dx > 0.34 or dy > 0.40 or score < 0.20:
        return -1
    return score - dx * 0.2


def merge_same_person(tracks: list[dict]) -> list[dict]:
    """Collapse a far shot and a close shot of one person. People in the same frame stay apart."""
    if len(tracks) < 2:
        return tracks
    parent = list(range(len(tracks)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    reps = [max(track["hits"], key=lambda hit: hit["area"]) for track in tracks]
    for left in range(len(tracks)):
        for right in range(left + 1, len(tracks)):
            if _distinct_in_one_frame(tracks[left]["hits"], tracks[right]["hits"]):
                continue
            if not _appearance_close(reps[left], reps[right]):
                continue
            if _identity_score(reps[left], reps[right]) >= 0.62:
                parent[find(right)] = find(left)
    grouped: dict[int, dict] = {}
    for index, track in enumerate(tracks):
        root = find(index)
        grouped.setdefault(root, {"hits": []})["hits"].extend(track["hits"])
    return list(grouped.values())


def _distinct_in_one_frame(left: list[dict], right: list[dict]) -> bool:
    by_frame: dict[int, list[dict]] = {}
    for hit in left:
        by_frame.setdefault(hit["frame"], []).append(hit)
    for hit in right:
        for other in by_frame.get(hit["frame"], []):
            if abs(other["nx"] - hit["nx"]) > 0.08 or abs(other["ny"] - hit["ny"]) > 0.08:
                return True
    return False
