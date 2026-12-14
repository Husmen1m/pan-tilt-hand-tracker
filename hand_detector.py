"""MediaPipe 1.0+ Tasks API (HandLandmarker) tabanli el algilayici."""

from dataclasses import dataclass
from pathlib import Path
import time
import urllib.error
import urllib.request

import cv2
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision
import numpy as np

from config import TrackerConfig


PALM_LANDMARK_INDICES = (0, 5, 9, 13, 17)
FALLBACK_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)
MIN_VALID_MODEL_BYTES = 100_000


@dataclass
class HandDetection:
    """Tespit edilen elin avuc merkezi, eklem noktalari ve sinir kutusu."""

    center_x: float
    center_y: float
    landmarks: list
    bbox: tuple[float, float, float, float]


def ensure_model(model_path: Path, model_url: str) -> Path:
    """hand_landmarker.task model dosyasinin varligini dogrular veya indirir."""
    if model_path.exists() and model_path.stat().st_size > MIN_VALID_MODEL_BYTES:
        return model_path

    model_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = model_path.with_suffix(".task.tmp")
    urls_to_try = [model_url]
    if FALLBACK_MODEL_URL not in urls_to_try:
        urls_to_try.append(FALLBACK_MODEL_URL)

    last_error: Exception | None = None
    for url in urls_to_try:
        try:
            print(f"[MODEL] Indiriliyor: {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            if len(data) <= MIN_VALID_MODEL_BYTES:
                raise ValueError(f"Indirilen model dosyasi cok kucuk ({len(data)} bayt).")
            tmp_path.write_bytes(data)
            tmp_path.replace(model_path)
            print(f"[MODEL] Kaydedildi: {model_path} ({len(data) // 1024} KB)")
            return model_path
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            last_error = exc
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    raise RuntimeError(f"HandLandmarker modeli indirilemedi: {last_error}")


class HandDetector:
    """MediaPipe Tasks HandLandmarker ile video akisindan el merkezi tespit eder."""

    def __init__(self, config: TrackerConfig) -> None:
        self.config = config
        model_file = ensure_model(config.model_path, config.model_url)

        # Windows'ta bosluklu/Turkce dosya yolu sorunlarini onlemek icin byte buffer kullanilir
        model_bytes = model_file.read_bytes()
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model_bytes),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=config.min_detection_confidence,
            min_hand_presence_confidence=config.min_presence_confidence,
            min_tracking_confidence=config.min_tracking_confidence,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._last_timestamp_ms = 0

    def detect(self, bgr_frame: np.ndarray) -> HandDetection | None:
        """BGR karede ilk tespit edilen elin avuc merkezini ve eklemlerini dondurur."""
        if bgr_frame is None or bgr_frame.size == 0:
            return None

        rgb = np.ascontiguousarray(cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB))
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        now_ms = int(time.monotonic() * 1000)
        ts = now_ms if now_ms > self._last_timestamp_ms else self._last_timestamp_ms + 1
        self._last_timestamp_ms = ts

        result = self._landmarker.detect_for_video(mp_image, ts)
        if not result.hand_landmarks:
            return None

        landmarks = result.hand_landmarks[0]
        cx = sum(landmarks[idx].x for idx in PALM_LANDMARK_INDICES) / len(PALM_LANDMARK_INDICES)
        cy = sum(landmarks[idx].y for idx in PALM_LANDMARK_INDICES) / len(PALM_LANDMARK_INDICES)
        cx = max(0.0, min(1.0, cx))
        cy = max(0.0, min(1.0, cy))

        xs = [lm.x for lm in landmarks]
        ys = [lm.y for lm in landmarks]
        bbox = (
            max(0.0, min(xs)),
            max(0.0, min(ys)),
            min(1.0, max(xs)),
            min(1.0, max(ys)),
        )

        return HandDetection(
            center_x=cx,
            center_y=cy,
            landmarks=landmarks,
            bbox=bbox,
        )

    @staticmethod
    def draw_hand(frame: np.ndarray, detection: HandDetection) -> None:
        """Tespit edilen el iskeletini, sinir kutusunu ve hedef noktasini cizer."""
        h, w = frame.shape[:2]

        x1 = int(detection.bbox[0] * w)
        y1 = int(detection.bbox[1] * h)
        x2 = int(detection.bbox[2] * w)
        y2 = int(detection.bbox[3] * h)
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 255), 1)

        for conn in vision.HandLandmarksConnections.HAND_CONNECTIONS:
            start_lm = detection.landmarks[conn.start]
            end_lm = detection.landmarks[conn.end]
            p1 = (int(start_lm.x * w), int(start_lm.y * h))
            p2 = (int(end_lm.x * w), int(end_lm.y * h))
            cv2.line(frame, p1, p2, (0, 220, 140), 2)

        for lm in detection.landmarks:
            px = int(lm.x * w)
            py = int(lm.y * h)
            cv2.circle(frame, (px, py), 3, (255, 255, 255), -1)

        cx = int(detection.center_x * w)
        cy = int(detection.center_y * h)
        cv2.circle(frame, (cx, cy), 8, (0, 140, 255), -1)
        cv2.circle(frame, (cx, cy), 12, (0, 255, 255), 2)

    def close(self) -> None:
        """HandLandmarker kaynaklarini serbest birakir."""
        if getattr(self, "_landmarker", None) is not None:
            self._landmarker.close()
            self._landmarker = None
