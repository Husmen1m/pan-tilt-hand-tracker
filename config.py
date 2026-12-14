"""Pan-tilt el takip ve arama sistemi yapilandirma ayarlari."""

from dataclasses import dataclass
from pathlib import Path


@dataclass
class TrackerConfig:
    """Kamera, seri haberlesme, kontrol ve arama parametreleri."""

    # Kamera ayarlari
    camera_source: int | str = 0  # Kamera indeksi (0, 1, ...) veya IP/RTSP URL
    frame_width: int = 640
    frame_height: int = 480
    flip_horizontal: bool = False  # True ise goruntu yatay aynalanir

    # Seri haberlesme ayarlari (Arduino Uno R3)
    serial_port: str | None = None  # None -> otomatik COM port algilama
    baud_rate: int = 115200
    serial_min_interval_sec: float = 0.03  # Komutlar arasi minimum sure (sn)

    # Baslangic (90, 90 tam karsi) ve yazilimsal servo limitleri (derece)
    start_pan: float = 90.0
    start_tilt: float = 90.0
    pan_min: float = 15.0
    pan_max: float = 165.0
    tilt_min: float = 40.0
    tilt_max: float = 145.0

    # Servo yon kalibrasyonu (montaj yonune gore ters cevrilebilir)
    invert_pan: bool = False
    invert_tilt: bool = False

    # Kapali cevrim (eye-in-hand) PD kontrol parametreleri
    deadzone_x: float = 0.06  # Merkez olu bolge yaricapi (normalize 0..0.5)
    deadzone_y: float = 0.06
    kp_pan: float = 95.0  # Oransal kazanc (derece/sn per birim hata)
    kd_pan: float = 4.0   # Turevsel sonumleme kazanci
    kp_tilt: float = 70.0
    kd_tilt: float = 3.5
    max_track_speed_deg_per_sec: float = 80.0
    target_smoothing_alpha: float = 0.45  # El koordinati EMA yumusatma katsayisi

    # Acilis ve el yokken etrafi arama davranisi
    startup_hold_sec: float = 1.5       # Acilista 90,90 merkezde bekleme suresi (sn)
    hand_lost_timeout_sec: float = 2.0  # El kaybolduktan sonra arama oncesi bekleme (sn)
    search_start_pan: float = 30.0      # Aramanin baslayacagi sabit pan acisi (derece)
    search_start_tilt: float = 80.0     # Aramanin baslayacagi sabit tilt acisi (derece)
    search_pan_min: float = 30.0        # Tarama yatay alt siniri
    search_pan_max: float = 150.0       # Tarama yatay ust siniri
    search_tilt_rows: tuple[float, ...] = (80.0, 105.0, 90.0)  # Dikey tarama satirlari
    search_move_to_start_speed: float = 45.0  # Arama baslangic noktasina gidis hizi (deg/sn)
    search_sweep_speed: float = 24.0          # Tarama hizi (deg/sn - bulaniklasma onler)
    search_corner_pause_sec: float = 0.35     # Kose noktalarinda kisa bekleme (sn)

    # MediaPipe HandLandmarker model ayarlari
    model_path: Path = Path(__file__).resolve().parent / "models" / "hand_landmarker.task"
    model_url: str = (
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/1/hand_landmarker.task"
    )
    min_detection_confidence: float = 0.55
    min_presence_confidence: float = 0.50
    min_tracking_confidence: float = 0.50
