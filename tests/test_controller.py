"""Pan-tilt kontrolcu, seri kopru ve MediaPipe HandDetector dogrulama testleri."""

import unittest

import numpy as np

from config import TrackerConfig
from controller import PanTiltController, TrackerMode
from hand_detector import HandDetector
from serial_bridge import ArduinoSerialBridge, format_command


class TestPanTiltController(unittest.TestCase):
    def setUp(self) -> None:
        self.config = TrackerConfig(
            startup_hold_sec=1.0,
            hand_lost_timeout_sec=1.5,
            search_start_pan=30.0,
            search_start_tilt=80.0,
            search_pan_min=30.0,
            search_pan_max=150.0,
            search_tilt_rows=(80.0, 105.0, 90.0),
            search_move_to_start_speed=60.0,
            search_sweep_speed=40.0,
            search_corner_pause_sec=0.2,
        )
        self.ctrl = PanTiltController(self.config)

    def _finish_startup(self, hand_pos=None) -> None:
        # 1.0 sn boyunca 0.1 sn adimlarla acilis beklemesini tamamla
        for _ in range(9):
            out = self.ctrl.update(hand_pos, 0.1)
            self.assertEqual(out.mode, TrackerMode.STARTUP)
            self.assertAlmostEqual(out.pan, 90.0)
            self.assertAlmostEqual(out.tilt, 90.0)
        # Son adimda startup suresi dolar
        self.ctrl.update(hand_pos, 0.12)

    def test_startup_holds_90_90(self) -> None:
        self.assertEqual(self.ctrl.mode, TrackerMode.STARTUP)
        self.assertAlmostEqual(self.ctrl.pan, 90.0)
        self.assertAlmostEqual(self.ctrl.tilt, 90.0)

        out = self.ctrl.update((0.9, 0.1), 0.1)
        self.assertEqual(out.mode, TrackerMode.STARTUP)
        self.assertAlmostEqual(out.pan, 90.0)
        self.assertAlmostEqual(out.tilt, 90.0)

    def test_tracking_direction_invert_deadzone_and_clamps(self) -> None:
        self._finish_startup(hand_pos=(0.5, 0.5))
        self.assertEqual(self.ctrl.mode, TrackerMode.TRACKING)

        # Deadzone icindeyken acilar sabit kalmali
        p0, t0 = self.ctrl.pan, self.ctrl.tilt
        out_dz = self.ctrl.update((0.52, 0.48), 0.05)
        self.assertTrue(out_dz.in_deadzone)
        self.assertAlmostEqual(out_dz.pan, p0)
        self.assertAlmostEqual(out_dz.tilt, t0)

        # El saga ve asagi giderken (invert=False): pan azalir, tilt artar
        out_move = self.ctrl.update((0.85, 0.85), 0.05)
        self.assertFalse(out_move.in_deadzone)
        self.assertLess(out_move.pan, p0)
        self.assertGreater(out_move.tilt, t0)

        # Ters cevirme aktifken yon degismeli
        self.ctrl.home()
        self.ctrl.toggle_invert_pan()
        self.ctrl.toggle_invert_tilt()
        self._finish_startup(hand_pos=(0.5, 0.5))
        out_inv = self.ctrl.update((0.85, 0.85), 0.05)
        self.assertGreater(out_inv.pan, 90.0)
        self.assertLess(out_inv.tilt, 90.0)

        # Uzun sure uc noktada tutuldugunda yazilimsal sinirlar asilmamali
        for _ in range(100):
            out_clamp = self.ctrl.update((0.99, 0.01), 0.05)
        self.assertLessEqual(out_clamp.pan, self.config.pan_max)
        self.assertGreaterEqual(out_clamp.pan, self.config.pan_min)
        self.assertLessEqual(out_clamp.tilt, self.config.tilt_max)
        self.assertGreaterEqual(out_clamp.tilt, self.config.tilt_min)

    def test_hand_lost_triggers_hold_move_to_start_and_raster_search_loop(self) -> None:
        # Once eli yakala
        self._finish_startup(hand_pos=(0.5, 0.5))
        self.assertEqual(self.ctrl.mode, TrackerMode.TRACKING)

        # El kayboldugunda once HOLD moduna gecer ve hand_lost_timeout_sec boyunca bekler
        out = self.ctrl.update(None, 0.1)
        self.assertEqual(out.mode, TrackerMode.HOLD)

        for _ in range(13):
            out = self.ctrl.update(None, 0.1)
            self.assertEqual(out.mode, TrackerMode.HOLD)

        # Timeout doldugunda MOVING_TO_SEARCH_START baslamali
        out = self.ctrl.update(None, 0.15)
        self.assertEqual(out.mode, TrackerMode.MOVING_TO_SEARCH_START)

        # Arama baslangic noktasina (30, 80) ulasana kadar ilerle
        reached_searching = False
        for _ in range(100):
            out = self.ctrl.update(None, 0.05)
            if out.mode == TrackerMode.SEARCHING:
                reached_searching = True
                break
        self.assertTrue(reached_searching)
        self.assertAlmostEqual(out.pan, self.config.search_start_pan, delta=0.5)
        self.assertAlmostEqual(out.tilt, self.config.search_start_tilt, delta=0.5)

        # Tarama sirasinda birden fazla pan ve tilt degeri gezilmeli ve dongu basa donmeli
        visited_tilts = set()
        seen_restart_move = False
        for _ in range(400):
            out = self.ctrl.update(None, 0.05)
            visited_tilts.add(round(out.tilt))
            if out.mode == TrackerMode.MOVING_TO_SEARCH_START:
                seen_restart_move = True
                break

        self.assertIn(80, visited_tilts)
        self.assertIn(105, visited_tilts)
        self.assertIn(90, visited_tilts)
        self.assertTrue(seen_restart_move)

    def test_hand_reacquisition_interrupts_hold_move_and_search(self) -> None:
        # 1) HOLD sirasinda el gorulurse aninda TRACKING
        self._finish_startup(hand_pos=(0.5, 0.5))
        out = self.ctrl.update(None, 0.1)
        self.assertEqual(out.mode, TrackerMode.HOLD)
        out = self.ctrl.update((0.4, 0.5), 0.05)
        self.assertEqual(out.mode, TrackerMode.TRACKING)

        # 2) MOVING_TO_SEARCH_START sirasinda el gorulurse aninda TRACKING
        self.ctrl.start_search()
        out = self.ctrl.update(None, 0.05)
        self.assertEqual(out.mode, TrackerMode.MOVING_TO_SEARCH_START)
        out = self.ctrl.update((0.6, 0.5), 0.05)
        self.assertEqual(out.mode, TrackerMode.TRACKING)

        # 3) SEARCHING sirasinda el gorulurse aninda TRACKING
        self.ctrl.start_search()
        for _ in range(100):
            out = self.ctrl.update(None, 0.05)
            if out.mode == TrackerMode.SEARCHING:
                break
        self.assertEqual(out.mode, TrackerMode.SEARCHING)
        out = self.ctrl.update((0.3, 0.6), 0.05)
        self.assertEqual(out.mode, TrackerMode.TRACKING)


class TestSerialBridgeAndHandDetector(unittest.TestCase):
    def test_serial_formatting_dedup_and_simulate(self) -> None:
        self.assertEqual(format_command(90.4, 89.6), "P90,T90\n")
        self.assertEqual(format_command(125.0, 42.0), "P125,T42\n")

        bridge = ArduinoSerialBridge(min_interval_sec=0.0, simulate=True)
        self.assertTrue(bridge.connect())
        self.assertEqual(bridge.active_port, "SIM")

        self.assertTrue(bridge.send_angles(90, 90))
        self.assertFalse(bridge.send_angles(90, 90))  # Degismedigi icin gonderilmez
        self.assertTrue(bridge.send_angles(91, 90))
        self.assertTrue(bridge.send_home())
        bridge.close(home_on_exit=True)

    def test_mediapipe_hand_detector_runs_on_synthetic_frame(self) -> None:
        config = TrackerConfig()
        detector = HandDetector(config)
        try:
            synthetic_bgr = np.zeros((480, 640, 3), dtype=np.uint8)
            result = detector.detect(synthetic_bgr)
            self.assertIsNone(result)
        finally:
            detector.close()


if __name__ == "__main__":
    unittest.main()
