"""Arduino Uno R3 + SG90 pan-tilt kamera el takip ve otonom arama uygulamasi."""

import argparse
import sys
import time

import cv2

from config import TrackerConfig
from controller import ControlOutput, PanTiltController, TrackerMode
from hand_detector import HandDetection, HandDetector
from serial_bridge import ArduinoSerialBridge


WINDOW_TITLE = "Pan-Tilt El Takip (Arduino Uno)"


def parse_camera_source(value: str) -> int | str:
    """Sayisal kamera indeksini int'e, URL veya cihaz yolunu str'ye cevirir."""
    stripped = value.strip()
    if stripped.isdigit():
        return int(stripped)
    return stripped


def open_camera(source: int | str, width: int, height: int) -> cv2.VideoCapture:
    """Windows'ta DirectShow oncelikli olmak uzere kamera akisini acar."""
    if sys.platform == "win32" and isinstance(source, int):
        cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            return cap
        cap.release()

    cap = cv2.VideoCapture(source)
    if cap.isOpened():
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    return cap


def get_mode_color(output: ControlOutput) -> tuple[int, int, int]:
    """Duruma gore BGR HUD rengi dondurur."""
    if output.mode == TrackerMode.STARTUP:
        return (230, 230, 230)
    if output.mode == TrackerMode.TRACKING:
        return (0, 225, 0) if output.in_deadzone else (0, 175, 255)
    if output.mode == TrackerMode.HOLD:
        return (0, 225, 225)
    return (255, 215, 0)


def draw_hud(
    frame,
    config: TrackerConfig,
    output: ControlOutput,
    detection: HandDetection | None,
    fps: float,
    port_label: str,
) -> None:
    """Goruntu uzerine ASCII-uyumlu durum ve kalibrasyon bilgilerini cizer."""
    h, w = frame.shape[:2]
    color = get_mode_color(output)

    # Merkez nisangahi ve olu bolge kutusu
    cx, cy = w // 2, h // 2
    dz_x = int(config.deadzone_x * w)
    dz_y = int(config.deadzone_y * h)
    cv2.rectangle(frame, (cx - dz_x, cy - dz_y), (cx + dz_x, cy + dz_y), color, 1)
    cv2.line(frame, (cx - 12, cy), (cx + 12, cy), color, 1)
    cv2.line(frame, (cx, cy - 12), (cx, cy + 12), color, 1)

    if detection is not None:
        hx = int(detection.center_x * w)
        hy = int(detection.center_y * h)
        cv2.line(frame, (cx, cy), (hx, hy), color, 2)

    # Ust bilgi seridi
    cv2.rectangle(frame, (0, 0), (w, 56), (20, 20, 20), -1)
    status_line = (
        f"MODE: {output.mode.value} | PAN: {output.pan:5.1f} deg | "
        f"TILT: {output.tilt:5.1f} deg | FPS: {fps:4.1f} | PORT: {port_label}"
    )
    cv2.putText(
        frame,
        status_line,
        (10, 22),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        color,
        1,
        cv2.LINE_AA,
    )

    flags_line = (
        f"INV_X[X]: {'ON' if config.invert_pan else 'OFF'} | "
        f"INV_Y[Y]: {'ON' if config.invert_tilt else 'OFF'} | "
        f"FLIP[F]: {'ON' if config.flip_horizontal else 'OFF'} | "
        f"SEARCH_START: ({config.search_start_pan:.0f}, {config.search_start_tilt:.0f})"
    )
    cv2.putText(
        frame,
        flags_line,
        (10, 44),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        (205, 205, 205),
        1,
        cv2.LINE_AA,
    )

    # Alt kisayol seridi
    cv2.rectangle(frame, (0, h - 28), (w, h), (20, 20, 20), -1)
    help_line = (
        "[Q] Cikis  [H] 90,90 Merkez  [R] Aramayi Baslat  "
        "[X] Yatay Ters  [Y] Dikey Ters  [F] Ayna"
    )
    cv2.putText(
        frame,
        help_line,
        (10, h - 9),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (220, 220, 220),
        1,
        cv2.LINE_AA,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Arduino Uno R3 + SG90 pan-tilt kamera ile el takip ve arama sistemi"
    )
    parser.add_argument(
        "--port",
        type=str,
        default=None,
        help="Arduino COM portu (orn. COM5). Bos birakilirsa otomatik aranir.",
    )
    parser.add_argument(
        "--camera",
        type=str,
        default="0",
        help="Kamera indeksi (0, 1...) veya IP kamera URL adresi (varsayilan: 0).",
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Arduino baglantisi olmadan kamerayi ve takip/arama mantigini test eder.",
    )
    parser.add_argument(
        "--flip",
        action="store_true",
        help="Kamera goruntusunu yatay olarak aynalar.",
    )
    parser.add_argument(
        "--invert-pan",
        action="store_true",
        help="Yatay (pan) servo donus yonunu ters cevirir.",
    )
    parser.add_argument(
        "--invert-tilt",
        action="store_true",
        help="Dikey (tilt) servo donus yonunu ters cevirir.",
    )
    parser.add_argument(
        "--start-pan",
        type=float,
        default=None,
        help="Aramanin baslayacagi yatay pan acisi (varsayilan: 30).",
    )
    parser.add_argument(
        "--start-tilt",
        type=float,
        default=None,
        help="Aramanin baslayacagi dikey tilt acisi (varsayilan: 80).",
    )
    parser.add_argument(
        "--no-home-exit",
        action="store_true",
        help="Cikista servolari 90,90 merkez konumuna geri dondurme.",
    )
    return parser


def main() -> int:
    args = build_arg_parser().parse_args()

    config = TrackerConfig()
    config.serial_port = args.port
    config.camera_source = parse_camera_source(args.camera)
    config.flip_horizontal = args.flip
    config.invert_pan = args.invert_pan
    config.invert_tilt = args.invert_tilt
    if args.start_pan is not None:
        config.search_start_pan = args.start_pan
    if args.start_tilt is not None:
        config.search_start_tilt = args.start_tilt

    bridge = ArduinoSerialBridge.from_config(config, simulate=args.simulate)
    if not bridge.connect():
        return 1

    detector: HandDetector | None = None
    cap: cv2.VideoCapture | None = None

    try:
        # Acilista 90,90 tam karsi konuma komut gonder
        bridge.send_home()

        cap = open_camera(config.camera_source, config.frame_width, config.frame_height)
        if not cap.isOpened():
            print(
                f"[HATA] Kamera acilamadi (kaynak: {config.camera_source}). "
                "Baska bir indeks deneyin: '--camera 1'"
            )
            return 1

        detector = HandDetector(config)
        controller = PanTiltController(config)

        prev_time = time.monotonic()
        fps = 0.0
        consecutive_read_failures = 0

        print("[SISTEM] Baslatildi. Acilis konumu: 90, 90 (tam karsi).")
        print("[SISTEM] Cikmak icin pencere uzerinde 'Q' veya 'ESC' tusuna basin.")

        while True:
            ok, frame = cap.read()
            if not ok:
                consecutive_read_failures += 1
                if consecutive_read_failures >= 10:
                    print("[HATA] Kameradan ardisik kare alinamadi, cikiliyor.")
                    break
                time.sleep(0.02)
                continue
            consecutive_read_failures = 0

            if config.flip_horizontal:
                frame = cv2.flip(frame, 1)

            now = time.monotonic()
            dt = max(0.001, now - prev_time)
            prev_time = now
            inst_fps = 1.0 / dt
            fps = inst_fps if fps == 0.0 else (0.9 * fps + 0.1 * inst_fps)

            detection = detector.detect(frame)
            hand_pos = (
                (detection.center_x, detection.center_y) if detection is not None else None
            )

            output = controller.update(hand_pos, dt)
            bridge.send_angles(output.pan, output.tilt)

            if detection is not None:
                detector.draw_hand(frame, detection)

            draw_hud(
                frame,
                config=config,
                output=output,
                detection=detection,
                fps=fps,
                port_label=bridge.active_port or "-",
            )

            cv2.imshow(WINDOW_TITLE, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), ord("Q"), 27):
                break
            if key in (ord("h"), ord("H")):
                controller.home()
                bridge.send_home()
            elif key in (ord("r"), ord("R")):
                controller.start_search()
            elif key in (ord("x"), ord("X")):
                state = controller.toggle_invert_pan()
                print(f"[KALIBRASYON] Yatay yon ters (invert_pan): {state}")
            elif key in (ord("y"), ord("Y")):
                state = controller.toggle_invert_tilt()
                print(f"[KALIBRASYON] Dikey yon ters (invert_tilt): {state}")
            elif key in (ord("f"), ord("F")):
                config.flip_horizontal = not config.flip_horizontal
                print(f"[KALIBRASYON] Yatay ayna (flip): {config.flip_horizontal}")

    finally:
        if detector is not None:
            detector.close()
        if cap is not None:
            cap.release()
        cv2.destroyAllWindows()
        bridge.close(home_on_exit=not args.no_home_exit)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
